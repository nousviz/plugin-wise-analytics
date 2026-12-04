"""
src/wise_analytics_export.py — CSV exports (v0.6.0).

SQL builders and the CSV writer. Nothing here imports the SDK or opens a
connection: `build(...)` returns (sql, params) for the route to run, which is
what lets tests/test_export.py run every export against a plain Postgres.

TWO FILES, BECAUSE THEY ANSWER DIFFERENT QUESTIONS
--------------------------------------------------
transactions    "What did we pay, receive and convert?" The Home tab's list,
                through the same filter the page uses
                (wise_analytics_home.filter_clause), so a file holds exactly
                the rows the screen counts. One row per movement: a payment
                and its fee are one row, a conversion is one row.
lines           "Does each currency add up?" Every line of every balance for
                the period, as Wise's statement has it: a fee is a row of its
                own and a conversion is two rows, one leaving a balance and
                one arriving in another. The amounts of one currency add up
                to the change in that balance, which is what a reconciliation
                needs and what the first file cannot give.

WHAT A ROW LOOKS LIKE
---------------------
Dates are ISO (2026-03-14) in UTC. Amounts are plain decimals with a dot and
are SIGNED: money in is positive, money out is negative. Every row names its
currency, because a file holds several: total per currency, never across.
The transactions file also has "Net in reporting currency", worked out
exactly as the page's net is (a conversion counts as zero), so the column
adds up to the figure under the list.

PRIVACY MODE
------------
Both files are built from the same rows as the page (`ln` and `mv` in
wise_analytics_home). With privacy mode on those rows are already masked, so
a file holds aliases where names were and "Hidden" for references and notes,
and nothing in this module can read a real name. The file's name ends in
`-privacy` so it is not mistaken for the real thing.

SPREADSHEET SAFETY
------------------
A text cell that starts with = + - or @ is run as a formula when the file is
opened in Excel or Google Sheets, and a name, a reference or a note is text
that somebody else typed. `safe_text` writes such a cell with a leading
apostrophe, which spreadsheets show as plain text. Numbers are written by
this module, never taken from text, so a negative amount stays a number.

The header row is preceded by a UTF-8 byte-order mark, which is what makes
Excel read accented names correctly. Lines end in CRLF (RFC 4180).
"""

from __future__ import annotations

import csv
import io
import os
import sys
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Iterable

# src/ on sys.path so the sibling module imports however this file was loaded.
_SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

import wise_analytics_home as H  # noqa: E402

EXPORTS = ("transactions", "lines")
MAX_ROWS = 100_000
BOM = "﻿"
_RISKY = ("=", "+", "-", "@", "\t", "\r")

_DAY = "to_char({0} AT TIME ZONE 'UTC', 'YYYY-MM-DD')"
_TIME = "to_char({0} AT TIME ZONE 'UTC', 'HH24:MI')"
_WORDS = "initcap(replace(lower({0}), '_', ' '))"


def safe_text(value: str) -> str:
    """A text cell that a spreadsheet will not run as a formula."""
    return "'" + value if value.startswith(_RISKY) else value


def amount_text(value: Decimal) -> str:
    """A plain decimal: two places, or more (up to six) when the value has more."""
    places = max(2, -int(value.normalize().as_tuple().exponent))
    return f"{value:.{min(places, 6)}f}"


def cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, Decimal):
        return amount_text(value)
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, date):
        return value.isoformat()
    return safe_text(" ".join(str(value).split()))   # one line per cell


def csv_text(header: list[str], rows: Iterable[Iterable[Any]]) -> str:
    """The whole file as text: BOM, header row, one line per row, CRLF."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(header)
    for row in rows:
        writer.writerow([cell(v) for v in row])
    return BOM + out.getvalue()


def filename(what: str, currency: str | None, days: int, today: date, privacy: bool = False) -> str:
    """wise-transactions-EUR-90d-2026-03-14.csv. Only letters, digits, dots and dashes."""
    span = f"{int(days)}d" if days and int(days) > 0 else "all"
    cur = "".join(ch for ch in (currency or "").upper() if ch.isalnum())[:3] or "all-currencies"
    return f"wise-{what}-{cur}-{span}-{today.isoformat()}{'-privacy' if privacy else ''}.csv"


def _transactions(clause: str, privacy: bool) -> str:
    return H._with(privacy) + f"""
    SELECT {_DAY.format('line_date')}                               AS "Date",
           {_TIME.format('line_date')}                              AS "Time (UTC)",
           CASE kind WHEN 'in' THEN 'Money in' WHEN 'out' THEN 'Money out' ELSE 'Conversion' END AS "Direction",
           {_WORDS.format('detail_type')}                           AS "Type",
           who                                                      AS "Name",
           reference                                                AS "Reference",
           note                                                     AS "Note",
           currency                                                 AS "Currency",
           CASE WHEN kind = 'in' THEN amount ELSE -amount END       AS "Amount",
           fee                                                      AS "Fee",
           CASE WHEN kind = 'in' THEN total ELSE -total END         AS "Total",
           target_currency                                          AS "Converted to",
           target_value                                             AS "Converted amount",
           exchange_rate                                            AS "Rate",
           running_balance                                          AS "Balance after",
           file_count                                               AS "Files attached",
           %(rep)s                                                  AS "Reporting currency",
           {H.NET} * rep_rate                                       AS "Net in reporting currency",
           reference_number                                         AS "Wise number",
           wise_link                                                AS "Link"
      FROM mv
     WHERE {clause}
  ORDER BY line_date DESC NULLS LAST, id DESC
     LIMIT %(max_rows)s
    """


def _lines(days: int, currency: str | None, privacy: bool, params: dict[str, Any]) -> str:
    where = ["true"]
    if days in H.PERIODS and days:
        where.append("line_date >= now() - (%(days)s::int * interval '1 day')")
        params["days"] = days
    if currency:
        where.append("currency = %(cur)s")
        params["cur"] = currency.strip().upper()[:3]
    clause = " AND ".join(f"({w})" for w in where)
    # Fee lines are left out of `ln` (the page folds each into its payment).
    # Here they are rows again, so a currency's amounts add up to its balance.
    # A fee line names nobody; its Wise number has its digits blanked in
    # privacy mode, as every other one has.
    number = "regexp_replace(x.reference_number, '[0-9]', '•', 'g')" if privacy else "x.reference_number"
    return H._with(privacy) + f""",
    every AS (
        SELECT id, line_date, currency, line_type, detail_type, who, reference, note,
               CASE WHEN line_type = 'CREDIT' THEN amount ELSE -amount END AS signed,
               running_balance, exchange_rate, reference_number, false AS is_fee
          FROM ln
        UNION ALL
        SELECT x.id, x.line_date, x.currency, x.line_type, x.detail_type, 'Wise'::text, NULL::text, NULL::text,
               CASE WHEN x.line_type = 'CREDIT' THEN abs(x.amount_value) ELSE -abs(x.amount_value) END,
               x.running_balance_value, NULL::numeric, {number}, true
          FROM wise_statement_lines x
         WHERE x.reference_number LIKE 'FEE-%%' AND x.amount_value IS NOT NULL
    )
    SELECT {_DAY.format('line_date')}                               AS "Date",
           {_TIME.format('line_date')}                              AS "Time (UTC)",
           currency                                                 AS "Currency",
           CASE WHEN line_type = 'CREDIT' THEN 'In' ELSE 'Out' END  AS "Direction",
           CASE WHEN is_fee THEN 'Fee' ELSE {_WORDS.format('detail_type')} END AS "Type",
           who                                                      AS "Name",
           reference                                                AS "Reference",
           note                                                     AS "Note",
           signed                                                   AS "Amount",
           running_balance                                          AS "Balance after",
           exchange_rate                                            AS "Rate",
           reference_number                                         AS "Wise number"
      FROM every
     WHERE {clause}
  ORDER BY currency, line_date DESC NULLS LAST, id DESC
     LIMIT %(max_rows)s
    """


def build(
    what: str,
    *,
    reporting: str,
    q: str = "",
    kind: str | None = None,
    currency: str | None = None,
    flags: str | None = None,
    days: int = 90,
    who: str | None = None,
    privacy_salt: str | None = None,
    max_rows: int = MAX_ROWS,
) -> tuple[str, dict[str, Any]]:
    """(sql, params) for one export. The search, direction and filter buttons
    apply to `transactions` only; the period and the currency apply to both.

    One row more than `max_rows` is asked for, so the caller can tell a file
    that was cut short from one that happens to have exactly that many rows.
    """
    privacy = privacy_salt is not None
    if what == "transactions":
        clause, params = H.filter_clause(
            reporting=reporting, q=q, kind=kind, currency=currency, flags=flags,
            days=days, who=who, privacy_salt=privacy_salt,
        )
        sql = _transactions(clause, privacy)
    elif what == "lines":
        params = {"rep": reporting}
        if privacy:
            params["salt"] = privacy_salt
        sql = _lines(days, currency, privacy, params)
    else:
        raise ValueError(f"unknown export: {what}")
    return sql, {**params, "max_rows": int(max_rows) + 1}
