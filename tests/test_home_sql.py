"""Home-tab queries against a real Postgres. See tests/README.md.

Runs on its own throwaway database (`wisehome`): the two migrations, then
tests/seed.sql, then tests/seed_home.sql. It is a separate database from
test_search_sql.py's because that test counts every row. The two statement
lines from seed.sql (REF-777, REF-778, dated March and April 2026) are part
of the data here and are counted where a check looks at everything.
"""
import datetime as dt
import os, sys, psycopg2
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import wise_analytics_home as H

conn = psycopg2.connect(
    host=os.environ.get("PGHOST", "127.0.0.1"),
    port=int(os.environ.get("PGPORT", "55433")),
    user=os.environ.get("PGUSER", "postgres"),
    password=os.environ.get("PGPASSWORD", "test"),
    dbname=os.environ.get("PGDATABASE", "wisehome"),
)
fails = []
REP = {"rep": "USD"}

def q(sql, params):
    cur = conn.cursor()
    cur.execute(sql, params)
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    conn.rollback()
    return rows

def tx(**kw):
    kw.setdefault("days", 0)
    totals_sql, rows_sql, params = H.build_transactions_query(reporting="USD", **kw)
    return q(totals_sql, params)[0], q(rows_sql, params)

def check(label, cond, extra=""):
    if not cond: fails.append(f"{label}   {extra}")

def near(a, b): return a is not None and abs(float(a) - b) < 0.005

# --- One row per payment: no fee line, one row per conversion
totals, rows = tx(limit=200)
refs = [r["reference_number"] for r in rows]
check("no fee line is a row", not any((x or "").startswith("FEE-") for x in refs), refs)
check("a conversion is one row", refs.count("BALANCE-601") == 1, refs)
check("10 movements in all", totals["total"] == 10 and len(rows) == 10, totals["total"])
check("newest first", [r["line_date"] for r in rows] == sorted((r["line_date"] for r in rows), reverse=True))

by = {r["reference_number"]: r for r in rows}
p = by["TRANSFER-501"]
check("payment: fee line folded in", near(p["amount"], 640.00) and near(p["fee"], 8.20) and near(p["total"], 648.20), p)
check("payment: what the recipient got", p["target_currency"] == "USD" and near(p["target_value"], 705), p)
check("payment: recipient name", p["who"] == "Northlight Studio OÜ", p["who"])
check("payment: file and wise.com link", p["file_count"] == 1 and (p["wise_link"] or "").startswith("https://wise.com/"), p)
check("payment: converted at the LATEST rate", near(p["total_reporting"], 648.20 * 1.10), p["total_reporting"])
check("no fee line: total is the amount", near(by["TRANSFER-504"]["total"], 300) and near(by["TRANSFER-504"]["fee"], 0))
d = by["TRANSFER-503"]
check("deposit: received amount, fee kept apart", d["kind"] == "in" and near(d["total"], 700) and near(d["fee"], 0.64), d)
check("deposit: sender name", d["who"] == "Juniper Analytics Inc", d["who"])
c = by["BALANCE-601"]
check("conversion: debit side with its target", c["kind"] == "fx" and c["currency"] == "EUR"
      and c["target_currency"] == "USD" and near(c["target_value"], 545) and near(c["total"], 502.50), c)
check("note read, blank note is none", by["TRANSFER-502"]["note"] == "Q4 sponsorship 50%_off" and by["TRANSFER-506"]["note"] is None)
check("a link that is not wise.com is dropped", by["TRANSFER-506"]["wise_link"] is None, by["TRANSFER-506"]["wise_link"])
check("same-currency payment has no target", by["TRANSFER-504"]["target_currency"] is None)

# --- Totals equal a direct sum of the rows
net = sum((1 if r["kind"] == "in" else -1 if r["kind"] == "out" else 0) * float(r["total_reporting"] or 0) for r in rows)
check("net equals the rows' sum", near(totals["net"], net), f"{totals['net']} vs {net}")
check("nothing unconverted (all lines are EUR or USD)", totals["unconverted"] == 0, totals["unconverted"])

# --- Filters
t, r = tx(kind="fx");  check("kind fx", t["total"] == 1 and r[0]["reference_number"] == "BALANCE-601", t["total"])
t, r = tx(kind="in");  check("kind in", {x["kind"] for x in r} == {"in"} and t["total"] == 3, t["total"])
t, r = tx(kind="out"); check("kind out", {x["kind"] for x in r} == {"out"} and t["total"] == 6, t["total"])
t, r = tx(kind="nonsense"); check("unknown kind is ignored", t["total"] == 10, t["total"])
t, r = tx(currency="usd")
check("currency matches source or target", {x["reference_number"] for x in r} == {"TRANSFER-501", "BALANCE-601", "TRANSFER-504", "TRANSFER-505", "REF-777"},
      sorted(x["reference_number"] for x in r))
t, r = tx(flags="file");   check("has attachment", [x["reference_number"] for x in r] == ["TRANSFER-501"], [x["reference_number"] for x in r])
t, r = tx(flags="note");   check("has note", [x["reference_number"] for x in r] == ["TRANSFER-502"], [x["reference_number"] for x in r])
t, r = tx(flags="nofile"); check("missing invoice: outgoing only", {x["kind"] for x in r} == {"out"} and "TRANSFER-501" not in {x["reference_number"] for x in r} and t["total"] == 5, t["total"])
t, r = tx(flags="nonote"); check("missing note: outgoing only", {x["kind"] for x in r} == {"out"} and "TRANSFER-502" not in {x["reference_number"] for x in r} and t["total"] == 5, t["total"])
t, r = tx(flags="nofile,nonote"); check("flags combine", t["total"] == 4, t["total"])
t, r = tx(days=30); check("30 days", {x["reference_number"] for x in r} == {"TRANSFER-501", "TRANSFER-506", "TRANSFER-502", "TRANSFER-503", "BALANCE-601"}, sorted(x["reference_number"] for x in r))
t, r = tx(days=365); check("12 months leaves the old payment out", "TRANSFER-507" not in {x["reference_number"] for x in r})
t, r = tx(days=7777); check("unknown period means everything", t["total"] == 10, t["total"])
t, r = tx(who="Juniper Analytics Inc"); check("exact counterparty", t["total"] == 2, t["total"])

# --- Search
for term, want in [("northlight", 1), ("INV-4417", 1), ("648.20", 1), ("705.00", 1), ("sponsorship", 1),
                   ("conversion", 1), ("juniper payout", 2), ("juniper november", 1), ("JUNIPER", 2),
                   ("50%_off", 1), ("50%", 1), ("5__off", 0), ("%", 1), ("zzzz", 0),
                   ("'; DROP TABLE wise_statement_lines; --", 0)]:
    t, r = tx(q=term)
    check(f"search {term!r}", t["total"] == want, f"{t['total']} != {want}")
check("table survived", q("SELECT count(*) AS n FROM wise_statement_lines", {})[0]["n"] == 15)
t, r = tx(q="x " * 500); check("an over-long search is cut, not refused", t["total"] == 0)

# --- Paging
_, a = tx(limit=3, offset=0); _, b = tx(limit=3, offset=3)
check("pages do not overlap", not {x["id"] for x in a} & {x["id"] for x in b} and len(a) == 3 and len(b) == 3)

# --- Summary (last 30 days, in USD at 1.10)
s = q(H.summary_sql(), REP)[0]
check("money out 30d includes separately charged fees", near(s["out_30"], (648.20 + 202.00 + 50.00) * 1.10), s["out_30"])
check("money in 30d", near(s["in_30"], 700 * 1.10), s["in_30"])
check("converted 30d", near(s["fx_30"], 502.50 * 1.10), s["fx_30"])
check("fees 30d", near(s["fees_30"], (8.20 + 2.00 + 0.64 + 2.50) * 1.10), s["fees_30"])
check("counts 30d", (s["in_count"], s["out_count"], s["fx_count"], s["out_people"]) == (1, 3, 1, 3), s)
check("paperwork gaps, 12 months, outgoing only", (s["no_file"], s["no_note"], s["out_365"]) == (4, 4, 5), (s["no_file"], s["no_note"], s["out_365"]))
check("conversion cost", near(float(s["fx_fee_90"]) / float(s["fx_amount_90"]) * 100, 0.5), (s["fx_fee_90"], s["fx_amount_90"]))

# --- Monthly flow: conversions are neither in nor out
flow = q(H.flow_sql(), REP)
check("flow has no conversion money", near(sum(float(m["money_out"]) for m in flow),
      (648.20 + 202.00 + 50.00) * 1.10 + 300.00 + 1204.55) or near(sum(float(m["money_out"]) for m in flow), (648.20 + 202.00 + 50.00) * 1.10 + 300.00),
      [(m["month"], float(m["money_out"])) for m in flow])
check("flow months are YYYY-MM and ascending", [m["month"] for m in flow] == sorted(m["month"] for m in flow) and all(len(m["month"]) == 7 for m in flow))

# --- Recipients
pay = q(H.payees_sql(), {**REP, "top": 5})
check("top recipient by converted total", pay[0]["who"] in ("Amazon Web Services", "Northlight Studio OÜ") and all(x["who"] != "Juniper Analytics Inc" for x in pay), [x["who"] for x in pay])
check("old payment is not in 12 months", all(x["who"] != "Halden Translations" for x in pay))

# --- Balances
bal = {b["currency"]: b for b in q(H.balances_sql(), REP) if b["balance_id"] >= 300001}
check("four balances", set(bal) == {"EUR", "USD", "CAD", "GBP"}, sorted(bal))
check("rates: latest wins, same currency is 1, missing is none",
      near(bal["EUR"]["rep_rate"], 1.10) and near(bal["USD"]["rep_rate"], 1) and near(bal["CAD"]["rep_rate"], 0.70) and bal["GBP"]["rep_rate"] is None, {k: v["rep_rate"] for k, v in bal.items()})
check("last movement", bal["EUR"]["last_who"] == "Northlight Studio OÜ" and bal["EUR"]["last_kind"] == "out", bal["EUR"])
check("the arriving half of a conversion is the USD balance's last movement", bal["USD"]["last_kind"] == "fx", bal["USD"])
check("a balance with no lines", bal["CAD"]["line_count"] == 0 and bal["CAD"]["last_date"] is None)

# --- Trend: at one timestamp the payment's running balance wins over its fee line's
trend = [t for t in q(H.trend_sql(), {"days": 90}) if t["balance_id"] == 300001]
check("trend ascending, one point a day", [t["day"] for t in trend] == sorted({t["day"] for t in trend}), [str(t["day"]) for t in trend])
check("payment beats its fee line", near(trend[-1]["running_balance"], 1000.00), trend[-1])
check("one point from before the window", sum(1 for t in trend if t["day"] < dt.date.today() - dt.timedelta(days=90)) == 1, [str(t["day"]) for t in trend])
today = dt.date.today()
check("value_on: last point on or before", near(H.value_on(trend, today), 1000.00) and near(H.value_on(trend, today - dt.timedelta(days=11)), 2038.40), H.value_on(trend, today - dt.timedelta(days=11)))
check("value_on: before the series", H.value_on(trend, dt.date(2000, 1, 1)) is None)

if fails:
    print(f"FAIL ({len(fails)}):")
    for f in fails: print("  -", f)
    sys.exit(1)
print("OK — all home query checks passed")
