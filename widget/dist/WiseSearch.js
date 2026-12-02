// WiseSearch.tsx
import { useEffect, useMemo, useState } from "/api/widget-runtime/react.js";

// _wise_shared.ts
function fmt(value, dashIfNull = "\u2014") {
  if (value === null || value === void 0) return dashIfNull;
  const n = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(n)) return dashIfNull;
  try {
    return window.NousViz.widgets.formatNumber(n);
  } catch {
    return String(n);
  }
}
function fmtMoney(value, currency) {
  if (value === null || value === void 0) return "\u2014";
  const n = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(n)) return "\u2014";
  const body = n.toLocaleString(void 0, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2
  });
  return currency ? `${body} ${currency}` : body;
}
var T = {
  card: "hsl(var(--card))",
  cardForeground: "hsl(var(--card-foreground))",
  foreground: "hsl(var(--foreground))",
  muted: "hsl(var(--muted-foreground))",
  border: "hsl(var(--border))",
  primary: "hsl(var(--primary))",
  accent: "hsl(var(--accent))"
};
var POSITIVE = "hsl(152 55% 45%)";
var NEGATIVE = "hsl(358 62% 56%)";
var panelStyle = {
  background: T.card,
  color: T.cardForeground,
  border: `1px solid ${T.border}`,
  borderRadius: "0.5rem",
  padding: "1rem",
  colorScheme: "light dark"
};

// WiseSearch.tsx
import { Fragment, jsx, jsxs } from "/api/widget-runtime/react-jsx-runtime.js";
var SOURCE_LABEL = {
  activity: "Activity",
  transfer: "Transfer",
  statement: "Statement"
};
var inputStyle = {
  background: "hsl(var(--background))",
  color: T.foreground,
  border: `1px solid ${T.border}`,
  borderRadius: "0.35rem",
  padding: "0.4rem 0.55rem",
  fontSize: "0.85rem",
  colorScheme: "light dark"
};
function WiseSearch(props) {
  const config = props.config ?? {};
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
  const [results, setResults] = useState([]);
  const [total, setTotal] = useState(0);
  const [facets, setFacets] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [expanded, setExpanded] = useState(null);
  const [privacy, setPrivacy] = useState(false);
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebounced(query);
      setPage(0);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [query]);
  useEffect(() => {
    let cancelled = false;
    window.NousViz.widgets.apiFetch(facetsEndpoint).then((r) => r.ok ? r.json() : null).then((payload) => {
      if (!cancelled && payload) setFacets(payload);
    }).catch(() => {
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
    window.NousViz.widgets.apiFetch(`${endpoint}?${params}`).then(async (r) => {
      if (r.ok) return r.json();
      const body = await r.json().catch(() => null);
      throw new Error(body?.detail ?? `Search failed (${r.status})`);
    }).then((payload) => {
      if (cancelled) return;
      setResults(payload?.results ?? []);
      setTotal(payload?.total ?? 0);
      setPrivacy(payload?.privacy === true);
      setLoading(false);
    }).catch((err) => {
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
  const hasFilters = Boolean(debounced || dateFrom || dateTo || amountMin || amountMax || currency || direction);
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
  return /* @__PURE__ */ jsxs("div", { style: panelStyle, children: [
    privacy && /* @__PURE__ */ jsxs(
      "div",
      {
        role: "status",
        style: { borderLeft: "3px solid hsl(38 80% 48%)", padding: "0.4rem 0.75rem", marginBottom: "0.75rem", fontSize: "0.85rem" },
        children: [
          /* @__PURE__ */ jsx("strong", { children: "Privacy mode is on." }),
          " ",
          /* @__PURE__ */ jsx("span", { style: { color: T.muted }, children: "Names show as contacts and references are hidden. The text box is not applied while it is on; the date, amount, currency and direction filters still work. Switch it off on the Home tab or in Settings." })
        ]
      }
    ),
    /* @__PURE__ */ jsx(
      "input",
      {
        type: "search",
        disabled: privacy,
        value: query,
        onChange: (e) => setQuery(e.currentTarget.value),
        placeholder: 'Search payments \u2014 a name, reference, amount, or date. Use "quotes" for an exact phrase, -word to exclude.',
        "aria-label": "Search Wise records",
        style: { ...inputStyle, width: "100%", padding: "0.6rem 0.75rem", fontSize: "0.95rem" }
      }
    ),
    /* @__PURE__ */ jsxs(
      "div",
      {
        style: {
          display: "flex",
          flexWrap: "wrap",
          gap: "0.5rem",
          alignItems: "center",
          marginTop: "0.6rem"
        },
        children: [
          /* @__PURE__ */ jsxs("label", { style: { fontSize: "0.75rem", color: T.muted }, children: [
            "From",
            " ",
            /* @__PURE__ */ jsx(
              "input",
              {
                type: "date",
                value: dateFrom,
                onChange: (e) => {
                  setDateFrom(e.currentTarget.value);
                  setPage(0);
                },
                style: inputStyle
              }
            )
          ] }),
          /* @__PURE__ */ jsxs("label", { style: { fontSize: "0.75rem", color: T.muted }, children: [
            "To",
            " ",
            /* @__PURE__ */ jsx(
              "input",
              {
                type: "date",
                value: dateTo,
                onChange: (e) => {
                  setDateTo(e.currentTarget.value);
                  setPage(0);
                },
                style: inputStyle
              }
            )
          ] }),
          /* @__PURE__ */ jsx(
            "input",
            {
              type: "number",
              value: amountMin,
              onChange: (e) => {
                setAmountMin(e.currentTarget.value);
                setPage(0);
              },
              placeholder: "Min amount",
              "aria-label": "Minimum amount",
              style: { ...inputStyle, width: "7.5rem" }
            }
          ),
          /* @__PURE__ */ jsx(
            "input",
            {
              type: "number",
              value: amountMax,
              onChange: (e) => {
                setAmountMax(e.currentTarget.value);
                setPage(0);
              },
              placeholder: "Max amount",
              "aria-label": "Maximum amount",
              style: { ...inputStyle, width: "7.5rem" }
            }
          ),
          /* @__PURE__ */ jsxs(
            "select",
            {
              value: currency,
              onChange: (e) => {
                setCurrency(e.currentTarget.value);
                setPage(0);
              },
              "aria-label": "Currency",
              style: inputStyle,
              children: [
                /* @__PURE__ */ jsx("option", { value: "", children: "All currencies" }),
                (facets?.currencies ?? []).map((c) => /* @__PURE__ */ jsx("option", { value: c, children: c }, c))
              ]
            }
          ),
          /* @__PURE__ */ jsxs(
            "select",
            {
              value: direction,
              onChange: (e) => {
                setDirection(e.currentTarget.value);
                setPage(0);
              },
              "aria-label": "Direction",
              style: inputStyle,
              children: [
                /* @__PURE__ */ jsx("option", { value: "", children: "In and out" }),
                /* @__PURE__ */ jsx("option", { value: "IN", children: "Money in" }),
                /* @__PURE__ */ jsx("option", { value: "OUT", children: "Money out" })
              ]
            }
          ),
          hasFilters && /* @__PURE__ */ jsx(
            "button",
            {
              type: "button",
              onClick: reset,
              style: { ...inputStyle, cursor: "pointer", color: T.muted },
              children: "Clear"
            }
          )
        ]
      }
    ),
    /* @__PURE__ */ jsx("div", { style: { fontSize: "0.8rem", color: T.muted, margin: "0.7rem 0 0.4rem" }, children: loading ? "Searching\u2026" : hasFilters ? `${fmt(total)} match${total === 1 ? "" : "es"}` : `Showing the most recent of ${fmt(total)} record${total === 1 ? "" : "s"}` }),
    error && /* @__PURE__ */ jsx(
      "div",
      {
        style: {
          border: `1px solid ${NEGATIVE}`,
          borderRadius: "0.35rem",
          padding: "0.6rem",
          fontSize: "0.85rem",
          marginBottom: "0.5rem"
        },
        children: error
      }
    ),
    !loading && !error && results.length === 0 && /* @__PURE__ */ jsx("div", { style: { color: T.muted, fontSize: "0.85rem", padding: "1rem 0" }, children: hasFilters ? /* @__PURE__ */ jsxs(Fragment, { children: [
      /* @__PURE__ */ jsx("strong", { style: { color: T.foreground }, children: "Nothing matched." }),
      " Searchable fields are the description, counterparty, reference, merchant, amount, currency, status and date of every transaction, transfer and statement line. Try a shorter term, or clear the filters."
    ] }) : /* @__PURE__ */ jsxs(Fragment, { children: [
      /* @__PURE__ */ jsx("strong", { style: { color: T.foreground }, children: "No records yet." }),
      " Run a sync from the Settings tab."
    ] }) }),
    results.length > 0 && /* @__PURE__ */ jsx("div", { style: { overflowX: "auto" }, children: /* @__PURE__ */ jsxs("table", { style: { width: "100%", borderCollapse: "collapse", fontSize: "0.85rem" }, children: [
      /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsxs("tr", { style: { textAlign: "left", color: T.muted }, children: [
        /* @__PURE__ */ jsx("th", { style: { padding: "0.35rem 0.5rem", fontWeight: 500 }, children: "Date" }),
        /* @__PURE__ */ jsx("th", { style: { padding: "0.35rem 0.5rem", fontWeight: 500 }, children: "Description" }),
        /* @__PURE__ */ jsx("th", { style: { padding: "0.35rem 0.5rem", fontWeight: 500 }, children: "Type" }),
        /* @__PURE__ */ jsx("th", { style: { padding: "0.35rem 0.5rem", fontWeight: 500, textAlign: "right" }, children: "Amount" }),
        /* @__PURE__ */ jsx("th", { style: { padding: "0.35rem 0.5rem", fontWeight: 500 }, children: "Status" }),
        /* @__PURE__ */ jsx("th", { style: { padding: "0.35rem 0.5rem", fontWeight: 500 }, children: "Found in" })
      ] }) }),
      /* @__PURE__ */ jsx("tbody", { children: results.map((row) => {
        const key = `${row.source}:${row.record_id}`;
        const isOut = row.direction === "OUT";
        return /* @__PURE__ */ jsxs(
          "tr",
          {
            onClick: () => setExpanded(expanded === key ? null : key),
            style: { borderTop: `1px solid ${T.border}`, cursor: "pointer" },
            children: [
              /* @__PURE__ */ jsx("td", { style: { padding: "0.4rem 0.5rem", whiteSpace: "nowrap" }, children: row.occurred_at ? row.occurred_at.slice(0, 10) : "\u2014" }),
              /* @__PURE__ */ jsxs("td", { style: { padding: "0.4rem 0.5rem" }, children: [
                row.description || "\u2014",
                row.counterparty && row.counterparty !== row.description && /* @__PURE__ */ jsxs("span", { style: { color: T.muted }, children: [
                  " \xB7 ",
                  row.counterparty
                ] }),
                expanded === key && row.reference && /* @__PURE__ */ jsxs("div", { style: { color: T.muted, fontSize: "0.78rem", marginTop: "0.2rem" }, children: [
                  "Reference: ",
                  row.reference
                ] }),
                expanded === key && /* @__PURE__ */ jsxs("div", { style: { color: T.muted, fontSize: "0.78rem" }, children: [
                  "ID: ",
                  row.record_id
                ] })
              ] }),
              /* @__PURE__ */ jsx("td", { style: { padding: "0.4rem 0.5rem", color: T.muted }, children: row.record_type || "\u2014" }),
              /* @__PURE__ */ jsx(
                "td",
                {
                  style: {
                    padding: "0.4rem 0.5rem",
                    textAlign: "right",
                    whiteSpace: "nowrap",
                    fontVariantNumeric: "tabular-nums",
                    color: isOut ? NEGATIVE : POSITIVE
                  },
                  children: row.amount_display || fmtMoney(row.amount, row.currency)
                }
              ),
              /* @__PURE__ */ jsx("td", { style: { padding: "0.4rem 0.5rem", color: T.muted }, children: row.status || "\u2014" }),
              /* @__PURE__ */ jsx("td", { style: { padding: "0.4rem 0.5rem", color: T.muted }, children: SOURCE_LABEL[row.source] ?? row.source })
            ]
          },
          key
        );
      }) })
    ] }) }),
    totalPages > 1 && /* @__PURE__ */ jsxs(
      "div",
      {
        style: {
          display: "flex",
          gap: "0.5rem",
          alignItems: "center",
          marginTop: "0.75rem",
          fontSize: "0.8rem"
        },
        children: [
          /* @__PURE__ */ jsx(
            "button",
            {
              type: "button",
              disabled: page === 0,
              onClick: () => setPage((p) => Math.max(0, p - 1)),
              style: { ...inputStyle, cursor: page === 0 ? "default" : "pointer", opacity: page === 0 ? 0.5 : 1 },
              children: "Previous"
            }
          ),
          /* @__PURE__ */ jsxs("span", { style: { color: T.muted }, children: [
            "Page ",
            page + 1,
            " of ",
            totalPages
          ] }),
          /* @__PURE__ */ jsx(
            "button",
            {
              type: "button",
              disabled: page + 1 >= totalPages,
              onClick: () => setPage((p) => p + 1),
              style: {
                ...inputStyle,
                cursor: page + 1 >= totalPages ? "default" : "pointer",
                opacity: page + 1 >= totalPages ? 0.5 : 1
              },
              children: "Next"
            }
          )
        ]
      }
    )
  ] });
}
export {
  WiseSearch as default
};
