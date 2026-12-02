"""The semantic layer stays complete, and the insight cards run. See tests/README.md.

Part 1 needs only PyYAML: every column the migrations create is described in
semantics.yaml, every declared table has a datasets: entry, the insight cards
are safe on an empty install and never select a name, and there are enough
eval questions.

Part 2 runs each insight's SQL, exactly as written, on Postgres: against the
Home seed (database `wisehome`, the same one test_home_sql.py uses) and
against no data at all. Skipped with a message when that database is not
reachable.
"""
import os, re, sys
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fails = []

def check(label, cond, extra=""):
    if not cond: fails.append(f"{label}   {extra}")

def load(name):
    with open(os.path.join(ROOT, name)) as fh:
        return yaml.safe_load(fh) or {}

manifest, sem = load("plugin.yaml"), load("semantics.yaml")
insights, evals = load("insights.yaml"), load("evals/questions.yaml")

# --- Columns the migrations create
created = {}
mig = os.path.join(ROOT, "storage", "migrations")
for name in sorted(os.listdir(mig)):
    if not name.endswith(".sql") or name.endswith("_down.sql"):
        continue
    sql = re.sub(r"--[^\n]*", "", open(os.path.join(mig, name)).read())
    for m in re.finditer(r"CREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?\s+(\w+)\s*\((.*?)\)\s*;", sql, re.S | re.I):
        cols, depth = created.setdefault(m.group(1), []), 0
        for line in m.group(2).split("\n"):
            words = line.strip().split()
            if depth == 0 and words and re.match(r"^\w+$", words[0]) and words[0].upper() not in ("PRIMARY", "UNIQUE", "CONSTRAINT", "FOREIGN", "CHECK"):
                cols.append(words[0])
            depth += line.count("(") - line.count(")")
    for m in re.finditer(r"ALTER\s+TABLE\s+(\w+)\s+ADD\s+COLUMN(?:\s+IF\s+NOT\s+EXISTS)?\s+(\w+)", sql, re.I):
        created.setdefault(m.group(1), []).append(m.group(2))

declared = manifest["databases"]["postgres"]["tables"]
check("the migrations create exactly the declared tables", sorted(created) == sorted(declared), sorted(created))
check("105 columns found", sum(len(c) for c in created.values()) == 105, sum(len(c) for c in created.values()))

shared, tables = sem.get("columns") or {}, sem.get("tables") or {}
def text(v): return " ".join(str(v or "").split())
missing = [f"{t}.{c}" for t, cs in created.items() for c in cs
           if not text(((tables.get(t) or {}).get("columns") or {}).get(c)) and not text(shared.get(c))]
check("every created column is described", not missing, missing)
stale = [f"{t}.{c}" for t, body in tables.items() for c in (body.get("columns") or {}) if c not in created.get(t, [])]
check("no description for a column that does not exist", not stale, stale)
check("no shared description that no table uses",
      all(any(c in cs for cs in created.values()) for c in shared), list(shared))

# --- Tables
ds = {d["name"]: d for d in manifest.get("datasets") or []}
check("every declared table has a datasets: entry, and no extras", sorted(ds) == sorted(declared), sorted(ds))
check("each has a label, a type and a description",
      all(d.get("label") and d.get("semantic_type") in ("fact", "dimension", "internal") and text(d.get("description")) for d in ds.values()))
facts = [d for d in ds.values() if d["semantic_type"] == "fact"]
check("fact tables carry a second paragraph of notes", facts and all("\n\n" in d["description"].strip() for d in facts),
      [d["name"] for d in facts if "\n\n" not in d["description"].strip()])

# --- Metrics, context, user context
mets = sem.get("metrics") or {}
check("every metric has a label, a definition, a source and a formula",
      mets and all(m.get("label") and text(m.get("definition")) and m.get("source") and m.get("formula") for m in mets.values()),
      [k for k, m in mets.items() if not (m.get("label") and m.get("definition") and m.get("source") and m.get("formula"))])
for section in ("entities", "rules", "glossary", "sensitive", "not_in_this_data"):
    check(f"context section: {section}", bool(sem.get(section)))
uc = sem.get("user_context") or []
check("user context: three fields, each says where it is added and how it is read",
      [u.get("id") for u in uc] == ["payment_note", "attached_invoice", "contact_tag"]
      and all(u.get(k) for u in uc for k in ("label", "applies_to", "added_in", "read_from", "counts_when", "example")))

# --- Insight cards
qs = insights.get("queries") or []
ids = [q.get("id") for q in qs]
check("insight ids are unique", len(ids) == len(set(ids)) and all(ids), ids)
check("every card has a label, a description, a severity, SQL and fallback_empty",
      qs and all(q.get("label") and text(q.get("description")) and q.get("severity") in ("info", "warning", "critical")
                 and q.get("sql") and q.get("fallback_empty") is True for q in qs))
check("no percent sign in any insight SQL", not [q["id"] for q in qs if "%" in q["sql"]], [q["id"] for q in qs if "%" in q["sql"]])
# The Insights page is outside privacy mode: a card may count and add up, never name.
NAMING = ("full_name", "business_name", "email", "recipient_name", "title", "description", "merchant_name",
          "payment_reference", "reference,", "search_text", "{attachment,note}' AS", "details")
def selects_a_name(sql):
    low = sql.lower()
    return [w for w in NAMING if w.lower() in low and w != "{attachment,note}' AS"] + \
           (["note"] if re.search(r"attachment,note\}'\s*(as|,)", low) else [])
named = {q["id"]: selects_a_name(q["sql"]) for q in qs if selects_a_name(q["sql"])}
check("no insight reads a name, a reference or a description", not named, named)
check("only statements that read", all(re.match(r"\s*(with|select)\b", q["sql"], re.I) and not re.search(r"\b(insert|update|delete|drop|alter|truncate|grant)\b", q["sql"], re.I) for q in qs))

# --- Eval questions
ev = evals.get("questions") or []
check("eight or more eval questions, each with key points", len(ev) >= 8 and all(e.get("question") and len(e.get("key_points") or []) >= 2 for e in ev), len(ev))

# --- Part 2: the insight SQL on Postgres
ran = False
try:
    import psycopg2
    conn = psycopg2.connect(
        host=os.environ.get("PGHOST", "127.0.0.1"), port=int(os.environ.get("PGPORT", "55433")),
        user=os.environ.get("PGUSER", "postgres"), password=os.environ.get("PGPASSWORD", "test"),
        dbname=os.environ.get("PGDATABASE", "wisehome"), connect_timeout=3)
except Exception as exc:  # no database: part 1 still counts
    print(f"insight SQL not run (no Postgres: {str(exc).splitlines()[0]})")
    conn = None

def run(sql):
    cur = conn.cursor()
    cur.execute(sql, {})          # a dict of no parameters: proves a stray % would have failed
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]

if conn is not None:
    ran = True
    by = {q["id"]: q["sql"] for q in qs}
    cur = conn.cursor()

    # A known state on top of the Home seed, undone at the end (nothing is committed).
    cur.execute("""
        INSERT INTO wise_statement_lines (id, reference_number, balance_id, profile_id, currency, line_type, line_date,
                                          amount_value, fee_value, detail_type, description, raw_data)
        SELECT 99000 + g, 'TRANSFER-9' || g, 990001, 7, 'CHF', 'DEBIT', now() - (g || ' days')::interval,
               -100.00 * g, 0, 'TRANSFER', 'Sent money to Example Person',
               CASE WHEN g = 4 THEN '{"attachment":{"note":"Design work for the spring launch","items":[{"id":"x"}]}}'::jsonb
                    ELSE '{"attachment":{"note":" ","items":[]}}'::jsonb END
        FROM generate_series(1, 4) g""")
    # ids are given because the seeds give theirs, which leaves the sequence at 1
    cur.execute("""INSERT INTO wise_statement_lines (id, reference_number, balance_id, profile_id, currency, line_type, line_date, amount_value, fee_value, detail_type)
                   VALUES (99011, 'FEE-TRANSFER-91', 990001, 7, 'CHF', 'DEBIT', now() - interval '1 day', -1.50, 0, 'TRANSFER'),
                          (99012, 'BALANCE-95', 990001, 7, 'CHF', 'DEBIT', now() - interval '3 days', -200.00, 5.00, 'CONVERSION'),
                          (99013, 'FEE-BALANCE-95', 990001, 7, 'CHF', 'DEBIT', now() - interval '3 days', -5.00, 0, 'CONVERSION'),
                          (99014, 'TRANSFER-80', 990001, 7, 'CHF', 'DEBIT', now() - interval '50 days', -100.00, 0, 'TRANSFER')""")
    cur.execute("""INSERT INTO wise_balances (balance_id, profile_id, currency, type, amount_value, total_worth_value, visible)
                   VALUES (990002, 7, 'SEK', 'SAVINGS', 2500, 2500, true), (990003, 7, 'NOK', 'STANDARD', 40, 40, true)""")
    cur.execute("""INSERT INTO wise_statement_lines (id, reference_number, balance_id, profile_id, currency, line_type, line_date, amount_value, detail_type)
                   VALUES (99021, 'TRANSFER-70', 990002, 7, 'SEK', 'CREDIT', now() - interval '45 days', 2500, 'DEPOSIT'),
                          (99022, 'TRANSFER-71', 990003, 7, 'NOK', 'CREDIT', now() - interval '45 days', 40, 'DEPOSIT')""")
    cur.execute("""INSERT INTO wise_sync_state (key, value) VALUES
                   ('sca:901', '{"status":"SCA_REQUIRED"}'), ('sca:902', '{"status":"OK"}')
                   ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value""")
    cur.execute("""INSERT INTO wise_sync_state (key, value) VALUES ('last_sync', jsonb_build_object('finished_at', (now() - interval '3 days')::text))
                   ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value""")

    for qid, sql in by.items():
        try:
            rows = run(sql)
        except Exception as exc:
            check(f"{qid}: runs as written", False, str(exc).splitlines()[0]); conn.rollback(); continue
        texty = [k for r in rows for k, v in r.items() if isinstance(v, str) and len(v) > 20]
        check(f"{qid}: returns no long text", not texty, texty)

    def row(qid, currency):
        return next((r for r in run(by[qid]) if r.get("currency", r.get("converted_from")) == currency), None)

    r = row("payments_without_invoice", "CHF")
    check("no invoice: 4 of the 5 payments, fee line and conversion left out",
          r and r["payments_missing_invoice"] == 4 and float(r["amount"]) == 700.0, r)
    r = row("payments_without_note", "CHF")
    check("no note: a blank note counts as none", r and r["payments_missing_note"] == 4 and float(r["amount"]) == 700.0, r)
    idle = {r["currency"]: r for r in run(by["idle_balance"])}
    check("idle: the balance with money and no movement for 45 days", "SEK" in idle and idle["SEK"]["days_idle"] == 45 and idle["SEK"]["balance_type"] == "SAVINGS", idle.get("SEK"))
    check("idle: a balance holding less than 100 is left out", "NOK" not in idle)
    r = row("costly_conversions", "CHF")
    check("conversion cost: fee from the fee line, not counted twice",
          r and r["conversions"] == 1 and float(r["fees"]) == 5.0 and float(r["fee_per_100"]) == 2.5, r)
    r = row("spending_jump", "CHF")
    check("spending jump: 1,000 in 30 days against a usual 33.33",
          r and float(r["last_30_days"]) == 1000.0 and abs(float(r["usual_30_days"]) - 33.33) < 0.01, r)
    r = run(by["statements_blocked"])
    check("blocked statements: one profile", r == [{"profiles_blocked": 1}], r)
    r = run(by["sync_stopped"])
    check("sync stopped: fires at three days", len(r) == 1 and float(r[0]["days_ago"]) == 3.0, r)
    cur.execute("UPDATE wise_sync_state SET value = jsonb_build_object('finished_at', now()::text) WHERE key = 'last_sync'")
    check("sync stopped: quiet after a fresh sync", run(by["sync_stopped"]) == [])

    # No data at all: every card is quiet, none errors.
    for t in declared:
        cur.execute(f"DELETE FROM {t}")
    for qid, sql in by.items():
        try:
            check(f"{qid}: quiet on an empty install", run(sql) == [])
        except Exception as exc:
            check(f"{qid}: runs on an empty install", False, str(exc).splitlines()[0]); conn.rollback()
    conn.rollback()

if fails:
    print(f"FAILED {len(fails)} check(s):")
    for f in fails: print("  -", f)
    sys.exit(1)
print("semantics: all checks passed" + ("" if ran else " (part 1 only)"))
