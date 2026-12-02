"""
src/wise_analytics_privacy.py — privacy mode (v0.4.0).

With the mode on, the plugin's pages show who the account deals with as
`Contact 7F3A`, and references and notes as `Hidden`. Amounts, dates and
currencies are left alone. It exists so the plugin can be shown to someone
else; it is not access control (anyone who can open the plugin can switch it
off) and it does not change the stored data.

STATE
-----
One row in the plugin's own table: wise_sync_state, key `privacy`, value
`{"on": bool, "salt": str}`. It is kept there rather than in plugin settings
because four dashboard panels are declarative SQL that NousViz runs itself;
they can only follow the switch if they can read it, and they can read this
table.

THE ALIAS
---------
`Contact ` + the first four hex digits of md5(salt || trimmed name), upper
case. Computed the same way in Python (`alias`) and in SQL (`alias_sql`, and
written out in the dashboard YAML), so one name is one contact on every page.
It is deterministic on purpose: totals per recipient, the "same name" history
and filters keep working, and a contact keeps its label across syncs.

The name is trimmed of spaces and NOT lower-cased: Postgres `lower()` depends
on the database locale for letters such as Ü, and Python's does not, so
lower-casing would make the two sides disagree for exactly the names that
need care.

The salt is random and made the first time the mode is switched on. Without
it, anyone could hash a guessed name and compare; four hex digits are short,
so that would not prove much, but there is no reason to allow it.

Exercised by tests/test_privacy.py and tests/test_home_sql.py.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from typing import Any

STATE_KEY = "privacy"
HIDDEN = "Hidden"
PREFIX = "Contact "
_DIGIT = re.compile(r"[0-9]")


def new_salt() -> str:
    return secrets.token_hex(8)


def alias(name: Any, salt: str) -> str | None:
    """`Contact XXXX` for a name; None stays None, blank stays blank."""
    if name is None:
        return None
    text = str(name).strip(" ")
    if not text:
        return text
    return PREFIX + hashlib.md5((salt + text).encode("utf-8")).hexdigest()[:4].upper()


def alias_sql(column: str) -> str:
    """The same alias as a SQL expression. Binds %(salt)s."""
    return (
        f"CASE WHEN {column} IS NULL OR btrim({column}, ' ') = '' THEN {column} "
        f"ELSE '{PREFIX}' || upper(substr(md5(%(salt)s || btrim({column}, ' ')), 1, 4)) END"
    )


def hidden(value: Any) -> Any:
    """`Hidden` where there was text; nothing where there was nothing."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return value
    return HIDDEN


def blank_digits(value: Any) -> Any:
    """TRANSFER-1234567890 -> TRANSFER-••••••••••: the kind stays readable."""
    if value is None:
        return None
    return _DIGIT.sub("•", str(value))


def opaque(value: Any, salt: str) -> Any:
    """A stand-in for an identifier a page uses as a row key: it must stay
    unique per record and say nothing. Blanking the digits is not enough
    there, since every TRANSFER-… would become the same key."""
    if value is None:
        return None
    return "id-" + hashlib.md5((salt + "#" + str(value)).encode("utf-8")).hexdigest()[:12]


def mask_row(row: dict[str, Any], salt: str, *, names: tuple[str, ...] = (),
             texts: tuple[str, ...] = (), ids: tuple[str, ...] = (),
             keys: tuple[str, ...] = (), drop: tuple[str, ...] = ()) -> dict[str, Any]:
    """A copy of `row` with `names` aliased, `texts` hidden, the digits of
    `ids` blanked, `keys` made opaque and `drop` set to None. Keys the row
    lacks are ignored."""
    out = dict(row)
    for key in names:
        if key in out:
            out[key] = alias(out[key], salt)
    for key in texts:
        if key in out:
            out[key] = hidden(out[key])
    for key in ids:
        if key in out:
            out[key] = blank_digits(out[key])
    for key in keys:
        if key in out:
            out[key] = opaque(out[key], salt)
    for key in drop:
        if key in out:
            out[key] = None
    return out


# What each older route returns that names someone. Home's two routes are
# masked in SQL instead (wise_analytics_home.movements_sql).
def mask_activity(row: dict[str, Any], salt: str) -> dict[str, Any]:
    return mask_row(row, salt, names=("title",), texts=("description",), keys=("activity_id", "resource_id"))


def mask_transfer(row: dict[str, Any], salt: str) -> dict[str, Any]:
    return mask_row(row, salt, names=("recipient_name",), texts=("reference",), keys=("transfer_id",))


def mask_statement(row: dict[str, Any], salt: str) -> dict[str, Any]:
    return mask_row(row, salt, names=("merchant_name",), texts=("description", "payment_reference"),
                    ids=("reference_number",), drop=("balance_id", "profile_id"))


def mask_search(row: dict[str, Any], salt: str) -> dict[str, Any]:
    """A search result. `description` is a title, a reference or a statement
    description depending on the source, so it is aliased as a whole: stable,
    and it says nothing."""
    return mask_row(row, salt, names=("description", "counterparty"), texts=("reference",), keys=("record_id",))


def mask_balance(row: dict[str, Any], index: int) -> dict[str, Any]:
    """Wise's own balance and profile numbers identify the account, so they
    go too: the balance gets its position in the list (pages use it as a
    key), the profile number nothing."""
    out = dict(row)
    if "balance_id" in out:
        out["balance_id"] = index + 1
    if "profile_id" in out:
        out["profile_id"] = None
    if out.get("profile_name"):
        out["profile_name"] = "Profile"
    if out.get("name"):
        out["name"] = f"Jar {index + 1}"
    return out


__all__ = [
    "HIDDEN", "PREFIX", "STATE_KEY", "alias", "alias_sql", "blank_digits", "hidden",
    "mask_activity", "mask_balance", "mask_row", "mask_search", "mask_statement",
    "mask_transfer", "new_salt", "opaque",
]
