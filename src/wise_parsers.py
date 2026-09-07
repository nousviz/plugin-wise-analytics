"""
src/wise_parsers.py — pure functions that normalise Wise's response shapes.

Kept separate from the client and the sync so they can be exercised without
a database, a network or the NousViz runtime. Everything here is a pure
function of its arguments.

Two Wise quirks drive this module:

  1. The activity feed returns amounts as DISPLAY STRINGS, not numbers:
     `"primaryAmount": "150 JPY"`, `"secondaryAmount": "1.50 SGD"`.
     Locale-formatted thousands separators appear in some accounts, and
     outgoing amounts are prefixed with a minus sign. Writing these into a
     NUMERIC column without parsing silently loses the whole feed.

  2. Activity `title` and `description` contain HTML:
     `"title": "<strong>Test Payment</strong>"`. That has to be stripped
     server-side — a widget rendering it raw is an XSS sink, and the tags
     pollute search and sort.

Slug-prefixed per G-1.
"""

from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any


# "150 JPY", "-1,234.56 EUR", "1 234,56 EUR", "+0.50 GBP"
_AMOUNT_RE = re.compile(
    r"^\s*(?P<sign>[-+])?\s*(?P<number>[0-9][0-9\s.,'  ]*)\s*(?P<currency>[A-Z]{3})\s*$"
)
_TAG_RE = re.compile(r"<[^>]+>")


def strip_html(value: Any) -> str | None:
    """Remove tags and unescape entities from a Wise display string.

    `"<strong>Test Payment</strong>"` → `"Test Payment"`.
    Returns None for None so a missing field stays NULL rather than "".
    """
    if value is None:
        return None
    text = _TAG_RE.sub("", str(value))
    text = html.unescape(text)
    return " ".join(text.split()) or None


def parse_amount(value: Any) -> tuple[Decimal | None, str | None]:
    """Split a Wise display amount into (value, currency).

    >>> parse_amount("150 JPY")
    (Decimal('150'), 'JPY')
    >>> parse_amount("-1,234.56 EUR")
    (Decimal('-1234.56'), 'EUR')

    Returns (None, None) rather than raising when the string doesn't match.
    A parse failure must not abort a sync over one odd row — the caller
    keeps the original string in `*_raw` so the row is still auditable.
    """
    if value is None:
        return None, None
    match = _AMOUNT_RE.match(str(value))
    if not match:
        return None, None

    number = match.group("number")
    currency = match.group("currency")

    normalised = _normalise_number(number)
    if normalised is None:
        return None, currency

    if match.group("sign") == "-":
        normalised = -normalised
    return normalised, currency


def _normalise_number(raw: str) -> Decimal | None:
    """Turn a locale-formatted number string into a Decimal.

    Handles `1,234.56` (en), `1.234,56` (de), `1 234,56` (fr, incl. NBSP
    and narrow NBSP) and `1'234.56` (ch). The rule: whichever of `.` or `,`
    appears LAST is the decimal separator; everything else is a grouping
    separator.
    """
    cleaned = raw.strip().replace(" ", "").replace(" ", "")
    cleaned = cleaned.replace(" ", "").replace("'", "")
    if not cleaned:
        return None

    last_dot = cleaned.rfind(".")
    last_comma = cleaned.rfind(",")

    if last_dot == -1 and last_comma == -1:
        candidate = cleaned
    elif last_comma > last_dot:
        candidate = cleaned.replace(".", "").replace(",", ".")
    else:
        candidate = cleaned.replace(",", "")

    try:
        return Decimal(candidate)
    except InvalidOperation:
        return None


def direction_for(amount: Decimal | None, activity_type: str | None = None) -> str:
    """Classify an activity as money IN, OUT or NEUTRAL.

    Wise signs the primary amount: outgoing is negative. A zero or
    unparseable amount is NEUTRAL rather than a guess — a balance-to-balance
    conversion nets to zero and genuinely is neither.
    """
    if amount is None:
        return "NEUTRAL"
    if amount > 0:
        return "IN"
    if amount < 0:
        return "OUT"
    return "NEUTRAL"


def parse_timestamp(value: Any) -> datetime | None:
    """Parse Wise's ISO 8601 timestamps into aware UTC datetimes.

    Wise is inconsistent: `/profiles` returns `"2023-01-15T10:30:00"` (no
    zone), the activity feed returns `"2023-01-01T00:00:00.000Z"`. A naive
    value is treated as UTC, which is what Wise documents.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)

    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def iso_utc(value: datetime) -> str:
    """Format a datetime the way Wise's `since`/`until` filters expect."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return (
        value.astimezone(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def money(node: Any) -> tuple[Decimal | None, str | None]:
    """Read a Wise `{"value": 1.23, "currency": "EUR"}` object.

    Wise uses this shape for structured money (balances, statements,
    transfers) and the display-string shape for activities. Both appear in
    the same sync, hence two parsers.
    """
    if not isinstance(node, dict):
        return None, None
    raw_value = node.get("value")
    currency = node.get("currency")
    if raw_value is None:
        return None, currency
    try:
        return Decimal(str(raw_value)), currency
    except (InvalidOperation, TypeError, ValueError):
        return None, currency


def profile_country(profile: dict[str, Any]) -> str | None:
    """Pull the registration country out of a profile object.

    Drives the SCA-exemption decision. Wise puts it on the main address as
    `countryIso2Code`; business profiles have sometimes carried it at the
    top level instead, so both are checked.
    """
    address = profile.get("address")
    if isinstance(address, dict):
        code = address.get("countryIso2Code") or address.get("country")
        if code:
            return str(code).upper()[:2]
    code = profile.get("countryIso2Code") or profile.get("country")
    return str(code).upper()[:2] if code else None


def profile_display_name(profile: dict[str, Any]) -> str | None:
    """Best available human name for a profile, personal or business."""
    for key in ("name", "fullName", "businessName"):
        value = profile.get(key)
        if value:
            return str(value)
    first = profile.get("firstName")
    last = profile.get("lastName")
    if first or last:
        return " ".join(part for part in (first, last) if part)
    return None
