"""
src/wise_analytics_home.py — SQL for the Home tab (v0.3.0).

Everything here reads balance-statement lines, not the activity feed: a
statement line carries a signed amount, the fee, the running balance and the
`attachment` object (note, files, link to wise.com). The activity feed carries
display strings.

ONE MOVEMENT PER PAYMENT
------------------------
With `statement_type: FLAT` Wise sends a payment as two lines and a conversion
as three:

    TRANSFER-123        DEBIT   -640.00   fee 8.20      the payment
    FEE-TRANSFER-123    DEBIT     -8.20                 its fee, as its own line

    BALANCE-456         DEBIT   -500.00   (EUR)         the conversion, money leaving
    FEE-BALANCE-456     DEBIT     -2.50   (EUR)         its fee
    BALANCE-456         CREDIT   545.00   (USD)         the same conversion, arriving

The `mv` CTE turns those into one row each. A `FEE-…` line is folded into its
parent (matched on balance and reference), and a conversion keeps its debit
side with what it became. `total` is what left the balance: the amount plus
the fee when the fee was charged as its own line. Where Wise sends no fee line
(COMPACT statements) the amount already includes it and `total` equals it.

Amounts in other currencies are converted with the LATEST synced rate into the
reporting currency (`rep_rate`), not the rate of the day. `rep_rate` is NULL
when no rate has been synced for a currency; sums skip those rows and the
routes report how many were skipped.

Every value is a bound parameter. psycopg2 named style is used, so a literal
percent sign in the SQL is written `%%`.

Exercised against a real Postgres by tests/test_home_sql.py.
"""

from __future__ import annotations

import os
import sys
from typing import Any

# src/ on sys.path so the sibling modules import cleanly however this file was
# loaded. The routes add it before importing this module, so the installed
# plugin never needed it; tooling that imports `src.wise_analytics_home`
# directly (the kit's smoke test) did, and failed without it.
_SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from wise_analytics_privacy import HIDDEN, alias_sql  # noqa: E402
from wise_analytics_search import escape_like  # noqa: E402

KINDS = ("in", "out", "fx")
FLAGS = ("file", "note", "nofile", "nonote")
PERIODS = (0, 30, 90, 365)          # days; 0 = everything synced
IDLE_DAYS = 30                      # a balance with money and no movement this long is listed
MAX_QUERY_LENGTH = 200
MAX_TERMS = 8

_NUM = "CASE WHEN jsonb_typeof({p}) = 'number' THEN ({p})::text::numeric END"


def _num(path: str) -> str:
    return _NUM.format(p=path)


_TO_VALUE = (
    "coalesce("
    + _num("s.raw_data#>'{exchangeDetails,toAmount,value}'")
    + ", "
    + _num("s.raw_data#>'{details,targetAmount,value}'")
    + ")"
)

# `ln` = every statement line that is not a fee line, described.
# `mv` = `ln` without the arriving half of a conversion: one row per movement.
# With privacy mode on, `ln` is the masked version of the real lines (below),
# so nothing downstream of it can see a real name.
_MOVEMENTS = f"""
rate AS (
    SELECT DISTINCT ON (source_currency) source_currency, rate
      FROM wise_rates
     WHERE target_currency = %(rep)s
  ORDER BY source_currency, rate_date DESC
),
__LN__ AS (
    SELECT s.id, s.reference_number, s.balance_id, s.currency, s.line_date,
           s.line_type, s.detail_type,
           CASE WHEN s.detail_type = 'CONVERSION' THEN 'fx'
                WHEN s.line_type = 'CREDIT' THEN 'in'
                ELSE 'out' END                                        AS kind,
           abs(s.amount_value)                                        AS amount,
           coalesce(f.fee, s.fee_value, 0)                            AS fee,
           abs(s.amount_value)
             + CASE WHEN s.line_type = 'DEBIT' THEN coalesce(f.fee, 0) ELSE 0 END AS total,
           s.running_balance_value                                    AS running_balance,
           s.exchange_rate,
           coalesce(nullif(s.raw_data#>>'{{details,recipient,name}}', ''),
                    nullif(s.raw_data#>>'{{details,senderName}}', ''),
                    nullif(s.merchant_name, ''),
                    nullif(s.raw_data#>>'{{details,merchant,name}}', ''),
                    nullif(s.description, ''),
                    s.detail_type)                                    AS who,
           coalesce(nullif(s.raw_data#>>'{{details,recipient,name}}', ''),
                    nullif(s.raw_data#>>'{{details,senderName}}', ''),
                    nullif(s.merchant_name, ''),
                    nullif(s.raw_data#>>'{{details,merchant,name}}', '')) IS NOT NULL AS named,
           nullif(s.payment_reference, '')                            AS reference,
           s.description,
           coalesce(s.raw_data#>>'{{exchangeDetails,toAmount,currency}}',
                    s.raw_data#>>'{{details,targetAmount,currency}}') AS to_currency,
           {_TO_VALUE} AS to_value,
           nullif(btrim(s.raw_data#>>'{{attachment,note}}'), '')        AS note,
           CASE WHEN jsonb_typeof(s.raw_data#>'{{attachment,items}}') = 'array'
                THEN jsonb_array_length(s.raw_data#>'{{attachment,items}}') ELSE 0 END AS file_count,
           CASE WHEN s.raw_data#>>'{{attachment,downloadLink}}' LIKE 'https://wise.com/%%'
                THEN s.raw_data#>>'{{attachment,downloadLink}}' END     AS wise_link,
           CASE WHEN s.currency = %(rep)s THEN 1 ELSE r.rate END      AS rep_rate,
           s.search_text
      FROM wise_statement_lines s
 LEFT JOIN rate r ON r.source_currency = s.currency
 LEFT JOIN LATERAL (
           SELECT sum(abs(x.amount_value)) AS fee
             FROM wise_statement_lines x
            WHERE x.balance_id = s.balance_id
              AND x.reference_number = 'FEE-' || s.reference_number
      ) f ON true
     WHERE (s.reference_number IS NULL OR s.reference_number NOT LIKE 'FEE-%%')
       AND s.amount_value IS NOT NULL
),__MASK__
mv AS (
    SELECT ln.*,
           CASE WHEN to_currency IS DISTINCT FROM currency THEN to_currency END AS target_currency,
           CASE WHEN to_currency IS DISTINCT FROM currency THEN to_value END    AS target_value,
           concat_ws(' ', search_text, who, reference, note,
                     trim(to_char(total, 'FM999999999990.00')),
                     trim(to_char(amount, 'FM999999999990.00')),
                     CASE WHEN to_currency IS DISTINCT FROM currency
                          THEN to_currency || ' ' || trim(to_char(to_value, 'FM999999999990.00')) END,
                     CASE kind WHEN 'fx' THEN 'conversion converted'
                               WHEN 'in' THEN 'received in'
                               ELSE 'sent out' END)                    AS hay
      FROM ln
     -- IS DISTINCT FROM, not <>: a line with no detail type must stay in.
     WHERE (detail_type IS DISTINCT FROM 'CONVERSION' OR line_type IS DISTINCT FROM 'CREDIT')
)
"""


# Privacy mode (v0.4.0). Every column of the real lines is listed, so a column
# added to them later fails here loudly instead of slipping through unmasked.
_MASK = f"""
ln AS (
    SELECT id,
           regexp_replace(reference_number, '[0-9]', '•', 'g')        AS reference_number,
           balance_id, currency, line_date, line_type, detail_type, kind,
           amount, fee, total, running_balance, exchange_rate,
           -- A row with no counterparty took its label from the description,
           -- which can name someone ("Sent money to …"): give it a plain one.
           CASE WHEN named THEN {alias_sql("who")}
                WHEN kind = 'fx' THEN currency || ' to ' || coalesce(to_currency, 'another currency')
                ELSE coalesce(initcap(replace(lower(detail_type), '_', ' ')), 'Transaction') END AS who,
           named,
           CASE WHEN reference IS NOT NULL THEN '{HIDDEN}' END         AS reference,
           NULL::text                                                  AS description,
           to_currency, to_value,
           CASE WHEN note IS NOT NULL THEN '{HIDDEN}' END              AS note,
           file_count,
           NULL::text                                                  AS wise_link,
           rep_rate,
           NULL::text                                                  AS search_text
      FROM ln_real
),"""


def movements_sql(privacy: bool = False) -> str:
    """The `rate`, `ln` and `mv` CTEs. With `privacy`, `ln` is built from the
    real lines with names aliased and references, notes, descriptions, the
    wise.com link and the search text removed; the query then needs %(salt)s."""
    if privacy:
        return _MOVEMENTS.replace("__LN__", "ln_real").replace("__MASK__", _MASK)
    return _MOVEMENTS.replace("__LN__", "ln").replace("__MASK__", "")


def _with(privacy: bool = False) -> str:
    return "WITH " + movements_sql(privacy).strip() + "\n"


def summary_sql(privacy: bool = False) -> str:
    """One row: the last 30 days, the paperwork gaps and what conversions cost."""
    return _with(privacy) + """
    SELECT coalesce(sum(total * rep_rate) FILTER (WHERE kind = 'in'  AND d30), 0) AS in_30,
           coalesce(sum(total * rep_rate) FILTER (WHERE kind = 'out' AND d30), 0) AS out_30,
           coalesce(sum(total * rep_rate) FILTER (WHERE kind = 'fx'  AND d30), 0) AS fx_30,
           coalesce(sum(fee * rep_rate)   FILTER (WHERE d30), 0)                  AS fees_30,
           count(*) FILTER (WHERE kind = 'in'  AND d30)                           AS in_count,
           count(*) FILTER (WHERE kind = 'out' AND d30)                           AS out_count,
           count(*) FILTER (WHERE kind = 'fx'  AND d30)                           AS fx_count,
           count(DISTINCT who) FILTER (WHERE kind = 'out' AND d30)                AS out_people,
           count(*) FILTER (WHERE kind = 'out' AND d365 AND file_count = 0)       AS no_file,
           count(*) FILTER (WHERE kind = 'out' AND d365 AND note IS NULL)         AS no_note,
           count(*) FILTER (WHERE kind = 'out' AND d365)                          AS out_365,
           sum(fee * rep_rate)   FILTER (WHERE kind = 'fx' AND d90)               AS fx_fee_90,
           sum(amount * rep_rate) FILTER (WHERE kind = 'fx' AND d90)              AS fx_amount_90,
           count(*) FILTER (WHERE rep_rate IS NULL)                               AS unconverted,
           count(*)                                                               AS movements,
           min(line_date)                                                         AS earliest,
           max(line_date)                                                         AS latest
      FROM (SELECT mv.*,
                   line_date >= now() - interval '30 days'  AS d30,
                   line_date >= now() - interval '90 days'  AS d90,
                   line_date >= now() - interval '365 days' AS d365
              FROM mv) m
    """


def flow_sql(privacy: bool = False) -> str:
    """Money in and out per month, last 12 months, in the reporting currency.
    Conversions are neither: the money stayed in the account."""
    return _with(privacy) + """
    SELECT to_char(date_trunc('month', line_date), 'YYYY-MM')                  AS month,
           coalesce(sum(total * rep_rate) FILTER (WHERE kind = 'in'), 0)       AS money_in,
           coalesce(sum(total * rep_rate) FILTER (WHERE kind = 'out'), 0)      AS money_out
      FROM mv
     WHERE kind IN ('in', 'out')
       AND line_date >= date_trunc('month', now()) - interval '11 months'
  GROUP BY 1
  ORDER BY 1
    """


def payees_sql(privacy: bool = False) -> str:
    """Who was paid the most in the last 12 months."""
    return _with(privacy) + """
    SELECT who, sum(total * rep_rate) AS total, count(*) AS payments
      FROM mv
     WHERE kind = 'out' AND rep_rate IS NOT NULL
       AND line_date >= now() - interval '365 days'
  GROUP BY who
  ORDER BY total DESC, who
     LIMIT %(top)s
    """


def balances_sql(privacy: bool = False) -> str:
    """Every visible balance, its converted value and its last movement."""
    return _with(privacy) + """
    SELECT b.balance_id, b.currency, b.type, b.name, b.amount_value,
           CASE WHEN b.currency = %(rep)s THEN 1 ELSE r.rate END AS rep_rate,
           l.line_date AS last_date, l.kind AS last_kind, l.who AS last_who,
           (SELECT count(*) FROM ln x WHERE x.balance_id = b.balance_id) AS line_count
      FROM wise_balances b
 LEFT JOIN rate r ON r.source_currency = b.currency
 LEFT JOIN LATERAL (
           SELECT x.line_date, x.kind, x.who
             FROM ln x
            WHERE x.balance_id = b.balance_id
         ORDER BY x.line_date DESC NULLS LAST, x.id DESC
            LIMIT 1
      ) l ON true
     WHERE b.visible IS NOT false
  ORDER BY b.amount_value * (CASE WHEN b.currency = %(rep)s THEN 1 ELSE r.rate END) DESC NULLS LAST,
           b.currency
    """


def trend_sql() -> str:
    """The running balance at the end of each day with a movement, for the
    last %(days)s days, plus the last value before that window.

    At one timestamp a fee line and its parent both carry a running balance.
    Wise books the fee first, so the parent holds the later figure and wins.
    No params dict is shared with MOVEMENTS here: this reads the raw lines."""
    return """
    SELECT balance_id, day, running_balance FROM (
        SELECT DISTINCT ON (balance_id, line_date::date)
               balance_id, line_date::date AS day, running_balance_value AS running_balance
          FROM wise_statement_lines
         WHERE running_balance_value IS NOT NULL
           AND line_date >= now() - (%(days)s::int * interval '1 day')
      ORDER BY balance_id, line_date::date, line_date DESC,
               (reference_number LIKE 'FEE-%%') ASC, id DESC
    ) inside
    UNION ALL
    SELECT balance_id, day, running_balance FROM (
        SELECT DISTINCT ON (balance_id)
               balance_id, line_date::date AS day, running_balance_value AS running_balance
          FROM wise_statement_lines
         WHERE running_balance_value IS NOT NULL
           AND line_date < now() - (%(days)s::int * interval '1 day')
      ORDER BY balance_id, line_date DESC, (reference_number LIKE 'FEE-%%') ASC, id DESC
    ) before
    ORDER BY balance_id, day
    """


ROW_COLUMNS = """
    id, reference_number, balance_id, currency, line_date, kind, detail_type,
    amount, fee, total, running_balance, exchange_rate, who, reference, description,
    target_currency, target_value, note, file_count, wise_link,
    total * rep_rate AS total_reporting
"""


def filter_clause(
    *,
    reporting: str,
    q: str = "",
    kind: str | None = None,
    currency: str | None = None,
    flags: str | None = None,
    days: int = 90,
    who: str | None = None,
    privacy_salt: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """(where clause over `mv`, params): what the transaction list shows.

    The one definition of the list's filter. The page and the CSV export
    (wise_analytics_export) both use it, so a file can never hold different
    rows from the screen. Unknown `kind`, `flags` or `days` values are ignored
    rather than refused: they come from a URL a person may have edited.

    `privacy_salt` switches privacy mode on: `q` and `who` are then matched
    against the masked rows, so a real name finds nothing and an alias finds
    its contact.
    """
    params: dict[str, Any] = {"rep": reporting}
    if privacy_salt is not None:
        params["salt"] = privacy_salt
    where = ["true"]

    if days in PERIODS and days:
        where.append("line_date >= now() - (%(days)s::int * interval '1 day')")
        params["days"] = days
    if kind in KINDS:
        where.append("kind = %(kind)s")
        params["kind"] = kind
    if currency:
        where.append("(currency = %(cur)s OR target_currency = %(cur)s)")
        params["cur"] = currency.strip().upper()[:3]
    wanted = {f.strip() for f in (flags or "").split(",")} & set(FLAGS)
    if "file" in wanted:
        where.append("file_count > 0")
    if "note" in wanted:
        where.append("note IS NOT NULL")
    if "nofile" in wanted:
        where.append("kind = 'out' AND file_count = 0")
    if "nonote" in wanted:
        where.append("kind = 'out' AND note IS NULL")
    if who:
        where.append("who = %(who)s")
        params["who"] = who[:300]
    for i, term in enumerate((q or "")[:MAX_QUERY_LENGTH].split()[:MAX_TERMS]):
        where.append(f"hay ILIKE %(q{i})s")
        params[f"q{i}"] = f"%{escape_like(term)}%"

    return " AND ".join(f"({w})" for w in where), params


# Signed for the list's net, in the row's own currency: money in adds, money
# out takes away, a conversion is neither (the money stayed in the account).
NET = "CASE kind WHEN 'in' THEN total WHEN 'out' THEN -total ELSE 0 END"


def build_transactions_query(
    *,
    reporting: str,
    q: str = "",
    kind: str | None = None,
    currency: str | None = None,
    flags: str | None = None,
    days: int = 90,
    who: str | None = None,
    limit: int = 50,
    offset: int = 0,
    privacy_salt: str | None = None,
) -> tuple[str, str, dict[str, Any]]:
    """(totals_sql, rows_sql, params) for one page of the transaction list.

    totals_sql returns one row: how many movements match, their net and fees
    in the reporting currency, and how many could not be converted.
    """
    privacy = privacy_salt is not None
    clause, params = filter_clause(
        reporting=reporting, q=q, kind=kind, currency=currency, flags=flags,
        days=days, who=who, privacy_salt=privacy_salt,
    )
    params = {**params, "limit": limit, "offset": offset}
    totals_sql = _with(privacy) + f"""
    SELECT count(*)                                                       AS total,
           coalesce(sum({NET} * rep_rate), 0)                             AS net,
           coalesce(sum(fee * rep_rate), 0)                               AS fees,
           count(*) FILTER (WHERE rep_rate IS NULL)                       AS unconverted
      FROM mv
     WHERE {clause}
    """
    rows_sql = _with(privacy) + f"""
    SELECT {ROW_COLUMNS}
      FROM mv
     WHERE {clause}
  ORDER BY line_date DESC NULLS LAST, id DESC
     LIMIT %(limit)s OFFSET %(offset)s
    """
    return totals_sql, rows_sql, params


def value_on(points: list[dict[str, Any]], day: Any) -> Any:
    """The running balance on `day` from trend points (ascending): the last
    point on or before it, or None when the series starts later."""
    found = None
    for p in points:
        if p["day"] <= day:
            found = p["running_balance"]
        else:
            break
    return found


__all__ = [
    "FLAGS", "IDLE_DAYS", "KINDS", "PERIODS", "balances_sql", "build_transactions_query",
    "flow_sql", "movements_sql", "payees_sql", "summary_sql", "trend_sql", "value_on",
]
