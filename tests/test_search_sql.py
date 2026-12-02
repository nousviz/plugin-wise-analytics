"""Search-query tests against a real Postgres. See tests/README.md."""
import os, sys, psycopg2
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from wise_analytics_search import build_search_query

conn = psycopg2.connect(
    host=os.environ.get("PGHOST", "127.0.0.1"),
    port=int(os.environ.get("PGPORT", "55433")),
    user=os.environ.get("PGUSER", "postgres"),
    password=os.environ.get("PGPASSWORD", "test"),
    dbname=os.environ.get("PGDATABASE", "wisetest"),
)
fails = []

def run(**kw):
    limit = kw.pop("limit", 50); offset = kw.pop("offset", 0)
    count_sql, rows_sql, params = build_search_query(limit=limit, offset=offset, **kw)
    cur = conn.cursor()
    cur.execute(count_sql, tuple(params)); total = cur.fetchone()[0]
    cur.execute(rows_sql, tuple(params + [limit, offset]))
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    conn.rollback()
    return total, rows

def check(label, cond, extra=""):
    if not cond: fails.append(f"{label}   {extra}")

# --- Coverage: same payment findable from all three record types
total, rows = run(q="Amazon")
srcs = sorted({r["source"] for r in rows})
check("Amazon spans all 3 sources", srcs == ["activity","statement","transfer"], srcs)

# --- Exact phrase
t_phrase, _ = run(q='"Amazon Web Services"')
t_loose, _  = run(q='Amazon Services')
check("quoted phrase narrower than loose", t_phrase <= t_loose, f"{t_phrase} vs {t_loose}")
check("quoted phrase finds records", t_phrase >= 3, t_phrase)

# --- Exclusion
t_all, _ = run(q="payment")
t_ex, rows_ex = run(q="payment -Amazon")
check("exclusion reduces results", t_ex < t_all, f"{t_ex} vs {t_all}")
check("exclusion removes Amazon", not any("Amazon" in (r["description"] or "") for r in rows_ex))

# --- Partial word (the ILIKE half)
t, rows = run(q="amaz")
check("partial word matches (ILIKE half)", t >= 3, t)

# --- Reference lookup
t, rows = run(q="INV-2291")
check("reference lookup", t >= 2, t)

# --- Date typed as free text
t, rows = run(q="2026-03-14")
check("date as free text", t >= 3, t)
t, rows = run(q="March 2026")
check("month-year as free text", t >= 3, t)

# --- Amount typed as free text
t, rows = run(q="1204.55")
check("amount as free text", t >= 2, t)

# --- Date range filter (inclusive end)
t, rows = run(date_from="2026-03-14", date_to="2026-03-14")
check("single-day range inclusive", t == 3, t)
t, rows = run(date_from="2026-04-01", date_to="2026-04-30")
check("month range", t == 4, t)

# --- Amount range uses absolute value (finds outgoing -1204.55 via positive input)
t, rows = run(amount_min=1000, amount_max=1500)
check("abs amount range finds outgoing", t >= 2, t)
check("abs range rows are the 1204.55 ones", all(abs(float(r["amount"])) >= 1000 for r in rows))

# --- Currency + direction filters
t, rows = run(currency="EUR")
check("currency filter", all(r["currency"] == "EUR" for r in rows) and t == 3, t)
t, rows = run(direction="IN")
check("direction filter", all(r["direction"] == "IN" for r in rows) and t == 2, t)

# --- sources filter
t, rows = run(sources="transfer")
check("sources=transfer", all(r["source"]=="transfer" for r in rows) and t == 2, t)
t, rows = run(sources="activity,statement")
check("sources=two", sorted({r["source"] for r in rows}) == ["activity","statement"], t)

# --- LIKE wildcards treated literally
t, rows = run(q="100%")
check("literal % not a wildcard", t == 1 and "100%" in (rows[0]["description"] or ""), (t, [r["description"] for r in rows]))
t, rows = run(q="50%_off")
check("literal %_ not wildcards", t == 1, t)

# --- Apostrophes / injection-shaped input must be inert
for bad in ["O'Brien", "'; DROP TABLE wise_activities; --", '" OR 1=1 --']:
    try:
        t, _ = run(q=bad)
    except Exception as e:
        check(f"inert input {bad!r}", False, repr(e))
cur = conn.cursor(); cur.execute("SELECT count(*) FROM wise_activities")
check("table survived injection attempts", cur.fetchone()[0] == 4); conn.rollback()

# --- Malformed tsquery input must not raise
for bad in ['"unclosed', 'AND OR', '((', '-', '&&&', ':*', 'a <-> ', '!!!']:
    try:
        run(q=bad)
    except Exception as e:
        check(f"malformed query {bad!r} handled", False, repr(e))

# --- Empty query returns everything, newest first
t, rows = run(q="")
check("empty query returns all", t == 8, t)
dates = [r["occurred_at"] for r in rows if r["occurred_at"]]
check("empty query sorted desc", dates == sorted(dates, reverse=True))

# --- Relevance ordering puts a strong match first
t, rows = run(q="Acme Corp")
check("relevance: top hit mentions Acme", "Acme" in ((rows[0]["description"] or "") + (rows[0]["counterparty"] or "")), rows[0])

# --- Pagination
t1, page1 = run(q="", limit=3, offset=0)
t2, page2 = run(q="", limit=3, offset=3)
check("pagination total stable", t1 == t2 == 8, (t1,t2))
check("pagination pages differ", {r["record_id"] for r in page1}.isdisjoint({r["record_id"] for r in page2}))

# --- No SQL text contains a user value (everything is bound)
_, rows_sql, params = build_search_query(q="Amazon", currency="EUR")
check("no interpolation of query text", "Amazon" not in rows_sql, rows_sql[:120])
check("no interpolation of currency", "'EUR'" not in rows_sql)

print("FAILURES:" if fails else f"All {'search'} assertions passed.")
for f in fails: print("  -", f)
sys.exit(1 if fails else 0)
