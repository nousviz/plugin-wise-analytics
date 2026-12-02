"""
src/wise_analytics_search.py — builds the cross-record search query.

Lives here rather than inline in `api/routes.py` for one reason: this is the
most intricate SQL in the plugin, and as a pure `(filters) -> (sql, params)`
function it can be exercised against a real Postgres without the NousViz
runtime, credentials or a Wise account. `api/routes.py` is then a thin
wrapper that executes what this returns.

Matching strategy is `tsquery OR ILIKE`:

  * `websearch_to_tsquery('simple', q)` parses what people actually type —
    bare words, "quoted phrases", `or`, `-exclusion` — and never raises on
    malformed input. `to_tsquery` throws on a stray operator, which in a
    user-facing search box is a bug generator rather than an edge case.
  * ILIKE catches partial words ("amaz" -> "Amazon") that full-text tokens
    can't match. Without `pg_trgm` (the plugin role cannot CREATE EXTENSION)
    this half is a sequential scan — acceptable at this plugin's row counts.

Slug-prefixed per G-1.
"""

from __future__ import annotations

from typing import Any

# Record types the search spans. A payment appears differently in each: the
# activity feed carries the human-readable title, the transfer carries the
# reference and fee, the statement line carries the merchant name.
SOURCES = ("activity", "transfer", "statement")

MAX_QUERY_LENGTH = 300


def escape_like(term: str) -> str:
    """Escape LIKE wildcards so a typed `%` or `_` is searched literally.

    Backslash is handled first — doing it later would re-escape the escapes
    added for `%` and `_`. Postgres LIKE uses backslash as its default escape
    character, and because the value travels as a bound parameter rather than
    a literal, `standard_conforming_strings` doesn't come into it.
    """
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _branch(source: str, rank_sql: str, text_sql: str) -> str:
    """One SELECT of the UNION, normalised to a common column list.

    Every branch must expose identical column names and compatible types, or
    Postgres rejects the UNION. Casts are explicit for that reason.
    """
    if source == "activity":
        return f"""
            SELECT 'activity'                          AS source,
                   activity_id                         AS record_id,
                   created_on                          AS occurred_at,
                   coalesce(title, description)        AS description,
                   NULL::text                          AS counterparty,
                   primary_amount                      AS amount,
                   primary_currency                    AS currency,
                   direction                           AS direction,
                   status                              AS status,
                   type                                AS record_type,
                   primary_amount_raw                  AS amount_display,
                   resource_id                         AS reference,
                   {rank_sql}                          AS rank
              FROM wise_activities
             WHERE {text_sql}
        """
    if source == "transfer":
        # Transfers are outgoing by definition, and stored positive, so the
        # sign is applied here to keep the union's amount column consistent
        # with the activity feed's signed convention.
        return f"""
            SELECT 'transfer'                          AS source,
                   transfer_id::text                   AS record_id,
                   created_on                          AS occurred_at,
                   coalesce(reference, recipient_name,
                            'Transfer ' || transfer_id::text) AS description,
                   recipient_name                      AS counterparty,
                   -source_value                       AS amount,
                   source_currency                     AS currency,
                   'OUT'::text                         AS direction,
                   status                              AS status,
                   'TRANSFER'::text                    AS record_type,
                   NULL::text                          AS amount_display,
                   reference                           AS reference,
                   {rank_sql}                          AS rank
              FROM wise_transfers
             WHERE {text_sql}
        """
    return f"""
        SELECT 'statement'                             AS source,
               coalesce(reference_number, id::text)    AS record_id,
               line_date                               AS occurred_at,
               coalesce(description, merchant_name, detail_type) AS description,
               merchant_name                           AS counterparty,
               amount_value                            AS amount,
               currency                                AS currency,
               CASE WHEN amount_value < 0 THEN 'OUT' ELSE 'IN' END::text AS direction,
               line_type                               AS status,
               coalesce(detail_type, 'STATEMENT')      AS record_type,
               NULL::text                              AS amount_display,
               payment_reference                       AS reference,
               {rank_sql}                              AS rank
          FROM wise_statement_lines
         WHERE {text_sql}
    """


def build_search_query(
    *,
    q: str = "",
    date_from: str | None = None,
    date_to: str | None = None,
    amount_min: float | None = None,
    amount_max: float | None = None,
    currency: str | None = None,
    direction: str | None = None,
    sources: str | None = None,
    sort: str = "relevance",
    limit: int = 50,
    offset: int = 0,
) -> tuple[str, str, list[Any]]:
    """Return `(count_sql, rows_sql, params)` for a search.

    `params` is positional and shared by both statements; the rows query
    appends limit and offset, so callers pass `params + [limit, offset]`
    to it. Every user-supplied value is a bound parameter — nothing is
    interpolated into the SQL text.
    """
    term = (q or "").strip()[:MAX_QUERY_LENGTH]

    wanted = [
        s for s in SOURCES
        if not sources
        or s in {part.strip().lower() for part in sources.split(",") if part.strip()}
    ]
    if not wanted:
        wanted = list(SOURCES)

    if term:
        rank_sql = "ts_rank(search_tsv, websearch_to_tsquery('simple', %s))"
        text_sql = (
            "(search_tsv @@ websearch_to_tsquery('simple', %s) "
            "OR search_text ILIKE %s)"
        )
        # Param order follows position in the SQL text: the rank expression
        # sits in the SELECT list, which precedes the WHERE clause.
        per_branch: list[Any] = [term, term, f"%{escape_like(term)}%"]
    else:
        rank_sql = "0"
        text_sql = "TRUE"
        per_branch = []

    params: list[Any] = []
    branches: list[str] = []
    for source in wanted:
        branches.append(_branch(source, rank_sql, text_sql))
        params.extend(per_branch)

    union = " UNION ALL ".join(branches)

    filters = ["1=1"]
    if date_from:
        filters.append("occurred_at >= %s::timestamptz")
        params.append(date_from)
    if date_to:
        # Inclusive end date: picking a single day should return that day.
        filters.append("occurred_at < (%s::timestamptz + interval '1 day')")
        params.append(date_to)
    if amount_min is not None:
        # Absolute value: someone searching 500 means "a 500 payment",
        # regardless of which way the money went.
        filters.append("abs(amount) >= %s")
        params.append(amount_min)
    if amount_max is not None:
        filters.append("abs(amount) <= %s")
        params.append(amount_max)
    if currency:
        filters.append("currency = %s")
        params.append(currency.upper())
    if direction:
        filters.append("direction = %s")
        params.append(direction.upper())

    where = " AND ".join(filters)
    order = (
        "rank DESC, occurred_at DESC NULLS LAST"
        if (sort == "relevance" and term)
        else "occurred_at DESC NULLS LAST"
    )

    count_sql = f"SELECT count(*) AS total FROM ({union}) AS combined WHERE {where}"
    rows_sql = (
        f"SELECT * FROM ({union}) AS combined "
        f"WHERE {where} ORDER BY {order} LIMIT %s OFFSET %s"
    )
    return count_sql, rows_sql, params
