"""Privacy-mode maskers (v0.4.0). Needs nothing. See tests/README.md.

The SQL side (the alias as a SQL expression, the masked Home queries, the
dashboard panels) is checked against Postgres in test_home_sql.py.
"""
import json, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import wise_analytics_privacy as PV

fails = []
def check(label, cond, extra=""):
    if not cond: fails.append(f"{label}   {extra}")

SALT = "0123456789abcdef"
a = PV.alias("Northlight Studio OÜ", SALT)
check("alias shape", bool(re.fullmatch(r"Contact [0-9A-F]{4}", a or "")), a)
check("alias is stable", a == PV.alias("Northlight Studio OÜ", SALT))
check("spaces around a name do not change it", a == PV.alias("  Northlight Studio OÜ ", SALT))
check("case is part of the name", a != PV.alias("northlight studio oü", SALT))
check("another name, another contact", a != PV.alias("Kestrel Media Ltd", SALT))
check("another salt, another contact", a != PV.alias("Northlight Studio OÜ", "ffffffffffffffff"))
check("nothing stays nothing", PV.alias(None, SALT) is None and PV.alias("", SALT) == "" and PV.alias("   ", SALT) == "")
check("a number is aliased as text", (PV.alias(12345, SALT) or "").startswith("Contact "))
check("salts are random", PV.new_salt() != PV.new_salt() and len(PV.new_salt()) == 16)

check("hidden", PV.hidden("INV-4417") == "Hidden" and PV.hidden(None) is None and PV.hidden("") == "" and PV.hidden("  ") == "  ")
check("digits blanked, kind kept", PV.blank_digits("TRANSFER-501") == "TRANSFER-•••" and PV.blank_digits(None) is None
      and PV.blank_digits(9001) == "••••")

SECRETS = ["Northlight", "Studio", "Kestrel", "INV-4417", "KM-1142", "sponsorship", "9001", "501", "Tala", "Juniper"]
def clean(label, row, keep):
    text = json.dumps(row, ensure_ascii=False, default=str)
    leaked = [s for s in SECRETS if s in text]
    check(f"{label}: nothing real left", not leaked, leaked)
    for k, v in keep.items():
        check(f"{label}: {k} untouched", row.get(k) == v, row.get(k))

clean("activity", PV.mask_activity({"activity_id": "TU9ORVRBUllfQUNUSVZJVFk6OjUwMQ==501", "title": "Northlight Studio OÜ",
      "description": "Sent to Kestrel", "resource_id": "9001", "primary_amount": -648.2, "primary_currency": "EUR",
      "type": "TRANSFER"}, SALT), {"primary_amount": -648.2, "primary_currency": "EUR", "type": "TRANSFER"})
clean("transfer", PV.mask_transfer({"transfer_id": 9001, "reference": "INV-4417", "recipient_name": "Tala Reyes",
      "source_value": 648.2, "source_currency": "EUR", "fee_value": 8.2}, SALT),
      {"source_value": 648.2, "source_currency": "EUR", "fee_value": 8.2})
clean("statement", PV.mask_statement({"reference_number": "TRANSFER-501", "description": "Sent money to Northlight Studio OÜ",
      "merchant_name": "Juniper Analytics", "payment_reference": "KM-1142", "amount_value": -640.0, "currency": "EUR"}, SALT),
      {"amount_value": -640.0, "currency": "EUR"})
clean("search", PV.mask_search({"source": "transfer", "record_id": "9001", "description": "INV-4417", "counterparty": "Northlight Studio OÜ",
      "reference": "INV-4417", "amount": -648.2, "currency": "EUR", "direction": "OUT"}, SALT),
      {"source": "transfer", "amount": -648.2, "currency": "EUR", "direction": "OUT"})
b = PV.mask_balance({"balance_id": 300001, "profile_id": 7000001, "currency": "EUR", "name": "Tala tax jar",
                     "profile_name": "Northlight Studio OÜ", "amount_value": 5.0}, 2)
clean("balance", b, {"currency": "EUR", "amount_value": 5.0})
check("balance: generic names", b["name"] == "Jar 3" and b["profile_name"] == "Profile", b)
check("balance: Wise's own numbers are gone", b["balance_id"] == 3 and b["profile_id"] is None, b)
st = PV.mask_statement({"balance_id": 300001, "profile_id": 7000001, "reference_number": "TRANSFER-501"}, "s")
check("statement: Wise's own numbers are gone", st["balance_id"] is None and st["profile_id"] is None, st)
b = PV.mask_balance({"balance_id": 1, "currency": "EUR", "name": None, "profile_name": None}, 0)
check("balance: nothing stays nothing", b["name"] is None and b["profile_name"] is None)
same = PV.mask_search({"description": "Tala Reyes", "counterparty": "Tala Reyes"}, SALT)
check("one name, one contact, whichever column", same["description"] == same["counterparty"] == PV.alias("Tala Reyes", SALT))
check("a row without the keys is left alone", PV.mask_transfer({"x": 1}, SALT) == {"x": 1})
k1 = PV.mask_search({"record_id": "TRANSFER-501"}, SALT)["record_id"]; k2 = PV.mask_search({"record_id": "TRANSFER-502"}, SALT)["record_id"]
check("row keys stay unique and stable, and say nothing", k1 != k2 and k1 == PV.opaque("TRANSFER-501", SALT)
      and bool(re.fullmatch(r"id-[0-9a-f]{12}", k1)) and PV.opaque(None, SALT) is None, (k1, k2))
row = {"reference": "INV-4417"}; PV.mask_transfer(row, SALT)
check("the input row is not changed", row == {"reference": "INV-4417"})

if fails:
    print(f"FAIL ({len(fails)}):")
    for f in fails: print("  -", f)
    sys.exit(1)
print("OK — all privacy masker checks passed")
