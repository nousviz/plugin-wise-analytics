"""Parser tests. No database, no network, no NousViz runtime.

Covers the two Wise response quirks most likely to corrupt data silently:
display-string amounts and HTML in activity text. See tests/README.md.
"""

import os
import sys
from decimal import Decimal

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import wise_analytics_parsers as P  # noqa: E402

fails: list[str] = []


def eq(label, got, want):
    if got != want:
        fails.append(f"{label}: got {got!r} want {want!r}")


def check(label, cond, extra=""):
    if not cond:
        fails.append(f"{label}  {extra}")


# ── Amount parsing — the display-string quirk ───────────────────────────────
eq("plain", P.parse_amount("150 JPY"), (Decimal("150"), "JPY"))
eq("en thousands", P.parse_amount("1,234.56 EUR"), (Decimal("1234.56"), "EUR"))
eq("negative", P.parse_amount("-1,234.56 EUR"), (Decimal("-1234.56"), "EUR"))
eq("de format", P.parse_amount("1.234,56 EUR"), (Decimal("1234.56"), "EUR"))
eq("fr space", P.parse_amount("1 234,56 EUR"), (Decimal("1234.56"), "EUR"))
eq("ch apostrophe", P.parse_amount("1'234.56 CHF"), (Decimal("1234.56"), "CHF"))
eq("plus sign", P.parse_amount("+0.50 GBP"), (Decimal("0.50"), "GBP"))
eq("decimals", P.parse_amount("1.50 SGD"), (Decimal("1.50"), "SGD"))
eq("none", P.parse_amount(None), (None, None))
eq("garbage", P.parse_amount("n/a"), (None, None))

# ── HTML stripping ──────────────────────────────────────────────────────────
eq("strong", P.strip_html("<strong>Test Payment</strong>"), "Test Payment")
eq("nested", P.strip_html("<p>A <b>B</b> C</p>"), "A B C")
eq("empty", P.strip_html(""), None)
eq("none html", P.strip_html(None), None)

# ── Direction ───────────────────────────────────────────────────────────────
eq("dir in", P.direction_for(Decimal("5")), "IN")
eq("dir out", P.direction_for(Decimal("-5")), "OUT")
eq("dir zero", P.direction_for(Decimal("0")), "NEUTRAL")
eq("dir none", P.direction_for(None), "NEUTRAL")

# ── Timestamps — Wise is inconsistent between endpoints ─────────────────────
eq("tz Z", P.parse_timestamp("2023-01-01T00:00:00.000Z").isoformat(), "2023-01-01T00:00:00+00:00")
eq("naive treated as UTC", P.parse_timestamp("2023-01-15T10:30:00").isoformat(), "2023-01-15T10:30:00+00:00")
eq("bad date", P.parse_timestamp("not a date"), None)
eq("iso_utc", P.iso_utc(P.parse_timestamp("2023-01-01T00:00:00.000Z")), "2023-01-01T00:00:00.000Z")

# ── Structured money objects ────────────────────────────────────────────────
eq("money", P.money({"value": 1.23, "currency": "EUR"}), (Decimal("1.23"), "EUR"))
eq("money none", P.money(None), (None, None))

# ── Profile helpers ─────────────────────────────────────────────────────────
eq("country from address", P.profile_country({"address": {"countryIso2Code": "CA"}}), "CA")
eq("country top level upper", P.profile_country({"countryIso2Code": "gb"}), "GB")
eq("name from parts", P.profile_display_name({"firstName": "Sarah", "lastName": "Jenkins"}), "Sarah Jenkins")

# ── Search-text builders ────────────────────────────────────────────────────
act = {
    "id": "a1", "type": "TRANSFER", "status": "COMPLETED",
    "title": "<strong>Amazon Web Services</strong>", "description": "Monthly hosting",
    "primaryAmount": "-1,204.55 USD", "secondaryAmount": None,
    "createdOn": "2026-03-14T10:00:00.000Z",
    "resource": {"type": "TRANSFER", "id": 9001},
}
parsed = {
    "title": P.strip_html(act["title"]), "description": "Monthly hosting", "direction": "OUT",
    "primary_currency": "USD", "secondary_currency": None, "resource_type": "TRANSFER",
    "resource_id": "9001", "created_on": P.parse_timestamp(act["createdOn"]),
}
blob = P.activity_search_text(act, parsed)
check("blob has no HTML", "<strong>" not in blob, blob)
check("blob has title", "Amazon Web Services" in blob)
check("blob has raw amount", "-1,204.55 USD" in blob)
check("blob has ISO date", "2026-03-14" in blob, blob)
check("blob has long date", "14 March 2026" in blob, blob)
check("blob has month-year", "March 2026" in blob, blob)
check("blob has resource id", "9001" in blob)

dup = P.activity_search_text(
    dict(act, primaryAmount="10 USD", secondaryAmount="10 USD"),
    dict(parsed, primary_currency="USD", secondary_currency="USD"),
)
check("repeated tokens de-duplicated", dup.count("USD") <= 2, dup)

tr = {
    "id": 9001, "status": "outgoing_payment_sent", "sourceCurrency": "USD",
    "sourceValue": 1204.55, "targetCurrency": "USD", "targetValue": 1204.55,
    "fee": 4.15, "rate": 1.0, "details": {"reference": "AWS-MAR-2026"},
    "created": "2026-03-14T10:00:00.000Z",
}
tb = P.transfer_search_text(tr, {"recipient_name": "Amazon Web Services EMEA",
                                 "created_on": P.parse_timestamp(tr["created"])})
check("transfer blob has reference", "AWS-MAR-2026" in tb, tb)
check("transfer blob has recipient", "Amazon Web Services EMEA" in tb)
check("transfer blob has fee", "4.15" in tb)

ln = {
    "referenceNumber": "REF-777", "type": "DEBIT", "date": "2026-03-14T10:00:00.000Z",
    "details": {"description": "Card payment to <b>AWS</b>",
                "paymentReference": "AWS-MAR-2026", "type": "CARD"},
    "amount": {"value": -1204.55, "currency": "USD"},
}
sb = P.statement_search_text(ln, {
    "description": P.strip_html(ln["details"]["description"]),
    "merchant_name": "Amazon Web Services", "payment_reference": "AWS-MAR-2026",
    "detail_type": "CARD", "currency": "USD",
    "amount_value": Decimal("-1204.55"), "fee_value": Decimal("4.15"),
    "line_date": P.parse_timestamp(ln["date"]),
})
check("statement blob has no HTML", "<b>" not in sb, sb)
check("statement blob has merchant", "Amazon Web Services" in sb)
check("statement blob has refnum", "REF-777" in sb)
check("empty blob is empty string", P._search_blob(None, "", "   ") == "")

print("FAILURES:" if fails else "All parser assertions passed.")
for f in fails:
    print("  -", f)
sys.exit(1 if fails else 0)
