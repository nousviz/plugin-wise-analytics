/// <reference path="./nousviz_widget_types.d.ts" />
/**
 * WiseSearch — find a payment across activities, transfers and statement lines.
 *
 * The declarative `table` panel type is read-only — no sort, no filter, no
 * search (G-17) — so identifying a specific payment needs a real widget. This
 * is it.
 *
 * Design notes:
 *
 *   - Empty query shows the most recent records rather than a blank panel, so
 *     the tab is useful before anyone types anything.
 *   - The query is debounced. Every keystroke firing a UNION across three
 *     tables would be wasteful and would race: a slow early response could
 *     land after a fast later one and overwrite it. A request sequence number
 *     guards against that on top of the debounce.
 *   - All result text renders through React's normal text path. Wise
 *     descriptions are attacker-influenced (a merchant name is whatever the
 *     merchant typed), so nothing here touches dangerouslySetInnerHTML.
 *
 * Dashboard YAML usage:
 *
 *   - id: search
 *     type: custom
 *     component: WiseSearch
 *     config:
 *       endpoint: "/api/plugins/wise-analytics/search"
 *       facets_endpoint: "/api/plugins/wise-analytics/search/facets"
 */

import { useEffect, useMemo, useState } from "react";
import { fmt, fmtMoney, T, panelStyle, POSITIVE, NEGATIVE } from "./_wise_shared";

interface Result {
  source: string;
  record_id: string;
  occurred_at: string | null;
  description: string | null;
  counterparty: string | null;
  amount: number | null;
  currency: string | null;
  direction: string | null;
  status: string | null;
  record_type: string | null;
  amount_display: string | null;
  reference: string | null;
}

interface Facets {
  currencies: string[];
  directions: string[];
  counts: Record<string, number>;
}

interface Config {
  endpoint?: string;
  facets_endpoint?: string;
  page_size?: number;
}

const SOURCE_LABEL: Record<string, string> = {
  activity: "Activity",
  transfer: "Transfer",
  statement: "Statement",
};

const inputStyle: Record<string, string> = {
  background: "hsl(var(--background))",
  color: T.foreground,
  border: `1px solid ${T.border}`,
  borderRadius: "0.35rem",
  padding: "0.4rem 0.55rem",
  fontSize: "0.85rem",
  colorScheme: "light dark",
};

export default function WiseSearch(props: CustomWidgetProps) {
  const config = (props.config ?? {}) as unknown as Config;
  const endpoint = config.endpoint ?? "/api/plugins/wise-analytics/search";
  const facetsEndpoint = config.facets_endpoint ?? "/api/plugins/wise-analytics/search/facets";
  const pageSize = config.page_size ?? 50;

  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [amountMin, setAmountMin] = useState("");
  const [amountMax, setAmountMax] = useState("");
  const [currency, setCurrency] = useState("");
  const [direction, setDirection] = useState("");
  const [page, setPage] = useState(0);

  const [results, setResults] = useState<Result[]>([]);
  const [total, setTotal] = useState(0);
  const [facets, setFacets] = useState<Facets | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);
  // Privacy mode (v0.4.0): the route masks the rows and does not apply the text box.
  const [privacy, setPrivacy] = useState(false);

  // Debounce the text box only. Dropdowns and dates apply immediately —
  // they're discrete choices, not typing.
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebounced(query);
      setPage(0);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    let cancelled = false;
    window.NousViz.widgets
      .apiFetch(facetsEndpoint)
      .then((r) => (r.ok ? r.json() : null))
      .then((payload) => {
        if (!cancelled && payload) setFacets(payload);
      })
      .catch(() => {
        /* Facets are a convenience; the search box works without them. */
      });
    return () => {
      cancelled = true;
    };
  }, [facetsEndpoint]);

  const params = useMemo(() => {
    const p = new URLSearchParams();
    if (debounced) p.set("q", debounced);
    if (dateFrom) p.set("date_from", dateFrom);
    if (dateTo) p.set("date_to", dateTo);
    if (amountMin) p.set("amount_min", amountMin);
    if (amountMax) p.set("amount_max", amountMax);
    if (currency) p.set("currency", currency);
    if (direction) p.set("direction", direction);
    p.set("limit", String(pageSize));
    p.set("offset", String(page * pageSize));
    return p.toString();
  }, [debounced, dateFrom, dateTo, amountMin, amountMax, currency, direction, page, pageSize]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);

    window.NousViz.widgets
      .apiFetch(`${endpoint}?${params}`)
      .then(async (r) => {
        if (r.ok) return r.json();
        // The route answers 400 with a human-readable reason (bad date, etc).
        const body = await r.json().catch(() => null);
        throw new Error(body?.detail ?? `Search failed (${r.status})`);
      })
      .then((payload) => {
        if (cancelled) return;
        setResults(payload?.results ?? []);
        setTotal(payload?.total ?? 0);
        setPrivacy(payload?.privacy === true);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Search failed");
        setResults([]);
        setTotal(0);
        setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [endpoint, params]);

  const hasFilters =
    Boolean(debounced || dateFrom || dateTo || amountMin || amountMax || currency || direction);
  const totalPages = Math.ceil(total / pageSize);

  function reset() {
    setQuery("");
    setDateFrom("");
    setDateTo("");
    setAmountMin("");
    setAmountMax("");
    setCurrency("");
    setDirection("");
    setPage(0);
  }

  return (
    <div style={panelStyle}>
      {privacy && (
        <div
          role="status"
          style={{ borderLeft: "3px solid hsl(38 80% 48%)", padding: "0.4rem 0.75rem", marginBottom: "0.75rem", fontSize: "0.85rem" }}
        >
          <strong>Privacy mode is on.</strong>{" "}
          <span style={{ color: T.muted }}>
            Names show as contacts and references are hidden. The text box is not applied while it is on; the date,
            amount, currency and direction filters still work. Switch it off on the Home tab or in Settings.
          </span>
        </div>
      )}
      {/* Search box */}
      <input
        type="search"
        disabled={privacy}
        value={query}
        onChange={(e) => setQuery(e.currentTarget.value)}
        placeholder='Search payments — a name, reference, amount, or date. Use "quotes" for an exact phrase, -word to exclude.'
        aria-label="Search Wise records"
        style={{ ...inputStyle, width: "100%", padding: "0.6rem 0.75rem", fontSize: "0.95rem" }}
      />

      {/* Filters */}
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          gap: "0.5rem",
          alignItems: "center",
          marginTop: "0.6rem",
        }}
      >
        <label style={{ fontSize: "0.75rem", color: T.muted }}>
          From{" "}
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => {
              setDateFrom(e.currentTarget.value);
              setPage(0);
            }}
            style={inputStyle}
          />
        </label>
        <label style={{ fontSize: "0.75rem", color: T.muted }}>
          To{" "}
          <input
            type="date"
            value={dateTo}
            onChange={(e) => {
              setDateTo(e.currentTarget.value);
              setPage(0);
            }}
            style={inputStyle}
          />
        </label>
        <input
          type="number"
          value={amountMin}
          onChange={(e) => {
            setAmountMin(e.currentTarget.value);
            setPage(0);
          }}
          placeholder="Min amount"
          aria-label="Minimum amount"
          style={{ ...inputStyle, width: "7.5rem" }}
        />
        <input
          type="number"
          value={amountMax}
          onChange={(e) => {
            setAmountMax(e.currentTarget.value);
            setPage(0);
          }}
          placeholder="Max amount"
          aria-label="Maximum amount"
          style={{ ...inputStyle, width: "7.5rem" }}
        />
        <select
          value={currency}
          onChange={(e) => {
            setCurrency(e.currentTarget.value);
            setPage(0);
          }}
          aria-label="Currency"
          style={inputStyle}
        >
          <option value="">All currencies</option>
          {(facets?.currencies ?? []).map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
        <select
          value={direction}
          onChange={(e) => {
            setDirection(e.currentTarget.value);
            setPage(0);
          }}
          aria-label="Direction"
          style={inputStyle}
        >
          <option value="">In and out</option>
          <option value="IN">Money in</option>
          <option value="OUT">Money out</option>
        </select>
        {hasFilters && (
          <button
            type="button"
            onClick={reset}
            style={{ ...inputStyle, cursor: "pointer", color: T.muted }}
          >
            Clear
          </button>
        )}
      </div>

      {/* Result count */}
      <div style={{ fontSize: "0.8rem", color: T.muted, margin: "0.7rem 0 0.4rem" }}>
        {loading
          ? "Searching…"
          : hasFilters
            ? `${fmt(total)} match${total === 1 ? "" : "es"}`
            : `Showing the most recent of ${fmt(total)} record${total === 1 ? "" : "s"}`}
      </div>

      {error && (
        <div
          style={{
            border: `1px solid ${NEGATIVE}`,
            borderRadius: "0.35rem",
            padding: "0.6rem",
            fontSize: "0.85rem",
            marginBottom: "0.5rem",
          }}
        >
          {error}
        </div>
      )}

      {/* Results */}
      {!loading && !error && results.length === 0 && (
        <div style={{ color: T.muted, fontSize: "0.85rem", padding: "1rem 0" }}>
          {hasFilters ? (
            <>
              <strong style={{ color: T.foreground }}>Nothing matched.</strong> Searchable
              fields are the description, counterparty, reference, merchant, amount, currency,
              status and date of every transaction, transfer and statement line. Try a shorter
              term, or clear the filters.
            </>
          ) : (
            <>
              <strong style={{ color: T.foreground }}>No records yet.</strong> Run a sync from
              the Settings tab.
            </>
          )}
        </div>
      )}

      {results.length > 0 && (
        <div style={{ overflowX: "auto" }}>
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.85rem" }}>
            <thead>
              <tr style={{ textAlign: "left", color: T.muted }}>
                <th style={{ padding: "0.35rem 0.5rem", fontWeight: 500 }}>Date</th>
                <th style={{ padding: "0.35rem 0.5rem", fontWeight: 500 }}>Description</th>
                <th style={{ padding: "0.35rem 0.5rem", fontWeight: 500 }}>Type</th>
                <th style={{ padding: "0.35rem 0.5rem", fontWeight: 500, textAlign: "right" }}>
                  Amount
                </th>
                <th style={{ padding: "0.35rem 0.5rem", fontWeight: 500 }}>Status</th>
                <th style={{ padding: "0.35rem 0.5rem", fontWeight: 500 }}>Found in</th>
              </tr>
            </thead>
            <tbody>
              {results.map((row) => {
                const key = `${row.source}:${row.record_id}`;
                const isOut = row.direction === "OUT";
                return (
                  <tr
                    key={key}
                    onClick={() => setExpanded(expanded === key ? null : key)}
                    style={{ borderTop: `1px solid ${T.border}`, cursor: "pointer" }}
                  >
                    <td style={{ padding: "0.4rem 0.5rem", whiteSpace: "nowrap" }}>
                      {row.occurred_at ? row.occurred_at.slice(0, 10) : "—"}
                    </td>
                    <td style={{ padding: "0.4rem 0.5rem" }}>
                      {row.description || "—"}
                      {row.counterparty && row.counterparty !== row.description && (
                        <span style={{ color: T.muted }}> · {row.counterparty}</span>
                      )}
                      {expanded === key && row.reference && (
                        <div style={{ color: T.muted, fontSize: "0.78rem", marginTop: "0.2rem" }}>
                          Reference: {row.reference}
                        </div>
                      )}
                      {expanded === key && (
                        <div style={{ color: T.muted, fontSize: "0.78rem" }}>
                          ID: {row.record_id}
                        </div>
                      )}
                    </td>
                    <td style={{ padding: "0.4rem 0.5rem", color: T.muted }}>
                      {row.record_type || "—"}
                    </td>
                    <td
                      style={{
                        padding: "0.4rem 0.5rem",
                        textAlign: "right",
                        whiteSpace: "nowrap",
                        fontVariantNumeric: "tabular-nums",
                        color: isOut ? NEGATIVE : POSITIVE,
                      }}
                    >
                      {row.amount_display || fmtMoney(row.amount, row.currency)}
                    </td>
                    <td style={{ padding: "0.4rem 0.5rem", color: T.muted }}>
                      {row.status || "—"}
                    </td>
                    <td style={{ padding: "0.4rem 0.5rem", color: T.muted }}>
                      {SOURCE_LABEL[row.source] ?? row.source}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Pagination */}
      {totalPages > 1 && (
        <div
          style={{
            display: "flex",
            gap: "0.5rem",
            alignItems: "center",
            marginTop: "0.75rem",
            fontSize: "0.8rem",
          }}
        >
          <button
            type="button"
            disabled={page === 0}
            onClick={() => setPage((p) => Math.max(0, p - 1))}
            style={{ ...inputStyle, cursor: page === 0 ? "default" : "pointer", opacity: page === 0 ? 0.5 : 1 }}
          >
            Previous
          </button>
          <span style={{ color: T.muted }}>
            Page {page + 1} of {totalPages}
          </span>
          <button
            type="button"
            disabled={page + 1 >= totalPages}
            onClick={() => setPage((p) => p + 1)}
            style={{
              ...inputStyle,
              cursor: page + 1 >= totalPages ? "default" : "pointer",
              opacity: page + 1 >= totalPages ? 0.5 : 1,
            }}
          >
            Next
          </button>
        </div>
      )}
    </div>
  );
}
