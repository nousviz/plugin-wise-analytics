"""CSV exports against a real Postgres. See tests/README.md.

Needs the same throwaway database as test_home_sql.py (`wisehome`: the two
migrations, tests/seed.sql, tests/seed_home.sql; invented data). Rows this
test adds are rolled back.

    python tests/test_export.py
"""
import csv, io, json, os, sys
from datetime import date
from decimal import Decimal
import psycopg2
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import wise_analytics_home as H
import wise_analytics_export as X
import wise_analytics_privacy as PV

conn = psycopg2.connect(
    host=os.environ.get("PGHOST", "127.0.0.1"), port=int(os.environ.get("PGPORT", "55433")),
    user=os.environ.get("PGUSER", "postgres"), password=os.environ.get("PGPASSWORD", "test"),
    dbname=os.environ.get("PGDATABASE", "wisehome"),
)
fails = []
SALT = "0123456789abcdef"

def check(label, cond, extra=""):
    if not cond: fails.append(f"{label}   {extra}")

def run(sql, params):
    cur = conn.cursor()
    cur.execute(sql, params)
    return [d[0] for d in cur.description], cur.fetchall()

def export(what, **kw):
    """The file exactly as the route builds it, read back the way a spreadsheet would."""
    max_rows = kw.pop("max_rows", X.MAX_ROWS)
    kw.setdefault("days", 0)
    header, rows = run(*X.build(what, reporting="USD", max_rows=max_rows, **kw))
    text = X.csv_text(header, rows[:max_rows])
    parsed = list(csv.reader(io.StringIO(text.lstrip(X.BOM))))
    return text, parsed[0], [dict(zip(parsed[0], r)) for r in parsed[1:]], len(rows) > max_rows

def listed(**kw):
    kw.setdefault("days", 0)
    totals_sql, _, params = H.build_transactions_query(reporting="USD", **kw)
    _, rows = run(totals_sql, params)
    return int(rows[0][0]), Decimal(rows[0][1])

def dec(v): return Decimal(v) if v != "" else Decimal(0)
def near(a, b): return abs(Decimal(a) - Decimal(str(b))) < Decimal("0.005")

# --- The transaction file holds exactly the rows the list counts, for every filter
cases = [dict(), dict(days=30), dict(days=90), dict(kind="in"), dict(kind="out"), dict(kind="fx"), dict(currency="EUR"), dict(currency="CAD"),
         dict(flags="file"), dict(flags="note"), dict(flags="nofile"), dict(flags="nonote"), dict(flags="nofile,nonote"),
         dict(q="juniper"), dict(q="705"), dict(q="zzzz-nothing"), dict(who="Juniper Analytics Inc"), dict(kind="out", currency="EUR", q="e")]
for salt in (None, SALT):
    for kw in cases:
        if salt and (kw.get("q") == "juniper" or kw.get("who")):
            continue          # a real name finds nothing in privacy mode; covered below
        total, net = listed(privacy_salt=salt, **kw)
        _, header, rows, cut = export("transactions", privacy_salt=salt, **kw)
        tag = f"{'privacy ' if salt else ''}{kw}"
        check(f"{tag}: as many rows as the list counts", len(rows) == total and not cut, (len(rows), total))
        check(f"{tag}: the net column adds up to the list's net",
              near(sum((dec(r["Net in reporting currency"]) for r in rows), Decimal(0)), net),
              (sum((dec(r["Net in reporting currency"]) for r in rows), Decimal(0)), net))

text, header, rows, _ = export("transactions")
check("header", header == ["Date", "Time (UTC)", "Direction", "Type", "Name", "Reference", "Note", "Currency", "Amount", "Fee", "Total",
                           "Converted to", "Converted amount", "Rate", "Balance after", "Files attached", "Reporting currency",
                           "Net in reporting currency", "Wise number", "Link"], header)
check("starts with a byte-order mark, lines end in CRLF", text.startswith(X.BOM + "Date,") and text.count("\r\n") == len(rows) + 1 and "\n" not in text.replace("\r\n", ""))
by = {r["Wise number"]: r for r in rows}
check("no fee line is a row; a conversion is one row", not [n for n in by if n.startswith("FEE-")] and len(by) == len(rows) and "BALANCE-601" in by, sorted(by))
p = by["TRANSFER-501"]
check("a payment: negative, its fee beside it, the total both together",
      p["Direction"] == "Money out" and p["Amount"] == "-640.00" and p["Fee"] == "8.20" and p["Total"] == "-648.20" and p["Currency"] == "EUR", p)
check("a payment: who, reference, what arrived, the file count, the link",
      p["Name"] == "Northlight Studio OÜ" and p["Reference"] == "INV-4417" and p["Converted to"] == "USD" and p["Converted amount"] == "705.00"
      and p["Files attached"] == "1" and p["Link"].startswith("https://wise.com/"), p)
check("a payment: net at the latest rate", near(p["Net in reporting currency"], -648.20 * 1.10) and p["Reporting currency"] == "USD", p["Net in reporting currency"])
d = by["TRANSFER-503"]
check("money received: positive, fee kept apart", d["Direction"] == "Money in" and d["Amount"] == "700.00" and d["Fee"] == "0.64" and d["Total"] == "700.00", d)
c = by["BALANCE-601"]
check("a conversion: leaves its currency, counts as nothing in the net", c["Direction"] == "Conversion" and Decimal(c["Amount"]) < 0
      and c["Converted to"] != "" and dec(c["Net in reporting currency"]) == 0, c)
check("dates are ISO days, newest first", all(len(r["Date"]) == 10 for r in rows) and [r["Date"] + r["Time (UTC)"] for r in rows] == sorted((r["Date"] + r["Time (UTC)"] for r in rows), reverse=True))
check("a balance with no rate has no net, not a zero", [r["Net in reporting currency"] for r in rows if r["Currency"] == "GBP"] in ([], [""] * len([r for r in rows if r["Currency"] == "GBP"])))

# --- Every balance line: the file a reconciliation needs
_, header, lines, _ = export("lines")
check("lines header", header == ["Date", "Time (UTC)", "Currency", "Direction", "Type", "Name", "Reference", "Note", "Amount", "Balance after", "Rate", "Wise number"], header)
_, direct = run("""SELECT currency, SUM(CASE WHEN line_type = 'CREDIT' THEN abs(amount_value) ELSE -abs(amount_value) END), COUNT(*)
                     FROM wise_statement_lines WHERE amount_value IS NOT NULL GROUP BY currency""", {})
for currency, total, count in direct:
    mine = [r for r in lines if r["Currency"] == currency]
    check(f"lines {currency}: every statement line is a row", len(mine) == count, (len(mine), count))
    check(f"lines {currency}: the amounts add up to the statement's", sum((Decimal(r["Amount"]) for r in mine), Decimal(0)) == total,
          (sum((Decimal(r["Amount"]) for r in mine), Decimal(0)), total))
fees = [r for r in lines if r["Type"] == "Fee"]
check("lines: a fee is a row of its own, named for nobody", fees and all(r["Name"] == "Wise" and r["Reference"] == "" and r["Note"] == "" and Decimal(r["Amount"]) < 0 for r in fees), fees[:1])
conv = [r for r in lines if r["Wise number"] == "BALANCE-601"]
check("lines: a conversion is two rows, out of one currency and into another",
      len(conv) == 2 and {r["Direction"] for r in conv} == {"In", "Out"} and len({r["Currency"] for r in conv}) == 2, conv)
check("lines: grouped by currency", [r["Currency"] for r in lines] == sorted(r["Currency"] for r in lines))
check("lines: one currency", {r["Currency"] for r in export("lines", currency="eur")[2]} == {"EUR"})
check("lines: the period applies", 0 < len(export("lines", days=30)[2]) < len(lines), (len(export("lines", days=30)[2]), len(lines)))

# --- Privacy mode: the same rows, nothing real in them
REAL = ["Northlight", "Studio", "Kestrel", "Juniper", "Marlowe", "Tala", "Reyes", "Halden", "Amazon", "Acme",
        "INV-4417", "KM-1142", "HOST-1", "Payout", "Contract", "HT-0001", "AWS-MAR", "INV-2291",
        "sponsorship", "50%_off", "Sent money", "Received money", "Card payment", "Incoming payment",
        "TRANSFER-5", "BALANCE-6", "REF-77", "wise.com", "javascript", "Wise charges"]
for what, plain in (("transactions", rows), ("lines", lines)):
    ptext, _, prows, _ = export(what, privacy_salt=SALT)
    leaked = [r for r in REAL if r in ptext]
    check(f"privacy {what}: nothing real anywhere in the file", not leaked, leaked)
    check(f"privacy {what}: the same number of rows", len(prows) == len(plain), (len(prows), len(plain)))
    check(f"privacy {what}: the same amounts", sorted(r["Amount"] for r in prows) == sorted(r["Amount"] for r in plain))
    check(f"privacy {what}: references and notes read Hidden", {r["Reference"] for r in prows} <= {"", "Hidden"} and {r["Note"] for r in prows} <= {"", "Hidden"},
          ({r["Reference"] for r in prows}, {r["Note"] for r in prows}))
    check(f"privacy {what}: Wise numbers have their digits blanked", all(not any(ch.isdigit() for ch in r["Wise number"]) for r in prows), [r["Wise number"] for r in prows][:3])
_, _, prows, _ = export("transactions", privacy_salt=SALT)
check("privacy: a name is the same contact as on the page", PV.alias("Northlight Studio OÜ", SALT) in {r["Name"] for r in prows}, sorted({r["Name"] for r in prows}))
check("privacy: no link", {r["Link"] for r in prows} == {""})
check("privacy: searching a real name exports nothing", export("transactions", privacy_salt=SALT, q="juniper")[2] == [])
check("privacy: filtering by the contact exports its rows", len(export("transactions", privacy_salt=SALT, who=PV.alias("Juniper Analytics Inc", SALT))[2]) == listed(who="Juniper Analytics Inc")[0])

# --- Text somebody else typed
cur = conn.cursor()
cur.execute("""
    INSERT INTO wise_statement_lines (id, reference_number, balance_id, profile_id, currency, line_type, line_date, amount_value, fee_value,
                                      detail_type, description, payment_reference, raw_data)
    VALUES (99101, 'TRANSFER-9101', 990001, 7, 'CHF', 'DEBIT', now() - interval '1 hour', -12.345678, 0, 'TRANSFER', 'Example', '+41 000',
            '{"details":{"recipient":{"name":"=HYPERLINK(\\"http://example.com\\",\\"x\\")"}},"attachment":{"note":"@note\\nsecond, \\"line\\"","items":[]}}'),
           (99102, 'TRANSFER-9102', 990001, 7, 'CHF', 'CREDIT', now() - interval '2 hours', 5, 0, 'DEPOSIT', 'Example', '-ref',
            '{"details":{"senderName":"Example Sender"},"attachment":null}')""")
text, _, rows, _ = export("transactions", currency="CHF")
by = {r["Wise number"]: r for r in rows}
r = by["TRANSFER-9101"]
check("a formula in a name is neutralised", r["Name"].startswith("'=HYPERLINK"), r["Name"])
check("a reference starting with + and a note starting with @ are neutralised", r["Reference"] == "'+41 000" and r["Note"] == "'@note second, \"line\"", (r["Reference"], r["Note"]))
check("the amount stays a number, with the places it has", r["Amount"] == "-12.345678" and by["TRANSFER-9102"]["Amount"] == "5.00", r["Amount"])
check("a reference starting with - is neutralised", by["TRANSFER-9102"]["Reference"] == "'-ref", by["TRANSFER-9102"]["Reference"])
check("a line break inside a note does not break the row", len(rows) == 2)
conn.rollback()

# --- The cap, names, helpers
n = listed()[0]
_, _, rows, cut = export("transactions", max_rows=3)
check("cap: three rows, and the file says it was cut short", len(rows) == 3 and cut)
_, _, rows, cut = export("transactions", max_rows=n)
check("cap: exactly as many rows as there are is not cut short", len(rows) == n and not cut)
check("file names", X.filename("transactions", "eur", 90, date(2026, 3, 14)) == "wise-transactions-EUR-90d-2026-03-14.csv"
      and X.filename("lines", None, 0, date(2026, 3, 14), privacy=True) == "wise-lines-all-currencies-all-2026-03-14-privacy.csv"
      and X.filename("lines", '../x"y', 30, date(2026, 3, 14)) == "wise-lines-XY-30d-2026-03-14.csv")
try:
    X.build("profiles", reporting="USD"); check("an unknown export is refused", False)
except ValueError:
    pass

# --- An empty install: a header row and nothing else
cur = conn.cursor()
cur.execute("DELETE FROM wise_statement_lines")
for what in X.EXPORTS:
    for salt in (None, SALT):
        text, header, rows, cut = export(what, privacy_salt=salt)
        check(f"{what}: empty install gives a header and no rows", header and rows == [] and not cut and text.count("\r\n") == 1)
conn.rollback()

if fails:
    print(f"FAILED {len(fails)} check(s):")
    for f in fails: print("  -", f)
    sys.exit(1)
print("OK — all export checks passed")
