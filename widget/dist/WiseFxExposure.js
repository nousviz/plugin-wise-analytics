// WiseFxExposure.tsx
import { useEffect, useState } from "/api/widget-runtime/react.js";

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
var SERIES = [
  "hsl(152 55% 45%)",
  "hsl(214 70% 55%)",
  "hsl(271 55% 58%)",
  "hsl(38 80% 52%)",
  "hsl(190 60% 45%)",
  "hsl(340 60% 58%)",
  "hsl(95 45% 45%)",
  "hsl(255 50% 62%)"
];
var NEGATIVE = "hsl(358 62% 56%)";
function seriesColor(index) {
  return SERIES[index % SERIES.length];
}
var panelStyle = {
  background: T.card,
  color: T.cardForeground,
  border: `1px solid ${T.border}`,
  borderRadius: "0.5rem",
  padding: "1rem",
  colorScheme: "light dark"
};

// WiseFxExposure.tsx
import { jsx, jsxs } from "/api/widget-runtime/react-jsx-runtime.js";
function WiseFxExposure(props) {
  const config = props.config ?? {};
  const endpoint = config.endpoint ?? "/api/plugins/wise-analytics/fx-exposure";
  const title = config.title ?? "Currency exposure";
  const [rows, setRows] = useState(null);
  const [reporting, setReporting] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  useEffect(() => {
    let cancelled = false;
    window.NousViz.widgets.apiFetch(endpoint).then((r) => r.ok ? r.json() : null).then((payload) => {
      if (cancelled) return;
      setRows(payload?.exposure ?? []);
      setReporting(payload?.reporting_currency ?? "");
      setLoading(false);
    }).catch((err) => {
      if (cancelled) return;
      setError(err instanceof Error ? err.message : "Could not load exposure");
      setLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, [endpoint]);
  if (loading) return /* @__PURE__ */ jsx("div", { style: panelStyle, children: "Loading currency exposure\u2026" });
  if (error) {
    return /* @__PURE__ */ jsxs("div", { style: { ...panelStyle, borderColor: NEGATIVE }, children: [
      /* @__PURE__ */ jsx("strong", { children: "Could not load currency exposure." }),
      /* @__PURE__ */ jsx("div", { style: { color: T.muted, fontSize: "0.85rem", marginTop: "0.25rem" }, children: error })
    ] });
  }
  const all = rows ?? [];
  if (all.length === 0) {
    return /* @__PURE__ */ jsxs("div", { style: panelStyle, children: [
      /* @__PURE__ */ jsx("strong", { children: title }),
      /* @__PURE__ */ jsx("div", { style: { color: T.muted, fontSize: "0.85rem", marginTop: "0.5rem" }, children: "No balances synced yet. Run a sync from the Settings tab." })
    ] });
  }
  const converted = all.filter((r) => r.reporting_value !== null && (r.reporting_value ?? 0) !== 0).sort((a, b) => (b.reporting_value ?? 0) - (a.reporting_value ?? 0));
  const unconverted = all.filter((r) => r.reporting_value === null);
  const total = converted.reduce((sum, r) => sum + (r.reporting_value ?? 0), 0);
  const maxValue = Math.max(1, ...converted.map((r) => r.reporting_value ?? 0));
  return /* @__PURE__ */ jsxs("div", { style: panelStyle, children: [
    /* @__PURE__ */ jsxs("div", { style: { display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem" }, children: [
      /* @__PURE__ */ jsx("strong", { children: title }),
      reporting && /* @__PURE__ */ jsxs("span", { style: { color: T.muted, fontSize: "0.8rem" }, children: [
        "Converted to ",
        reporting
      ] })
    ] }),
    /* @__PURE__ */ jsx("div", { style: { display: "flex", flexDirection: "column", gap: "0.5rem", marginTop: "0.75rem" }, children: converted.map((row, index) => {
      const share = total > 0 ? (row.reporting_value ?? 0) / total * 100 : 0;
      const barWidth = (row.reporting_value ?? 0) / maxValue * 100;
      return /* @__PURE__ */ jsxs("div", { children: [
        /* @__PURE__ */ jsxs(
          "div",
          {
            style: {
              display: "flex",
              justifyContent: "space-between",
              fontSize: "0.85rem",
              fontVariantNumeric: "tabular-nums",
              marginBottom: "0.15rem"
            },
            children: [
              /* @__PURE__ */ jsxs("span", { style: { fontWeight: 500 }, children: [
                row.currency,
                /* @__PURE__ */ jsxs("span", { style: { color: T.muted, fontWeight: 400 }, children: [
                  " ",
                  "\xB7 ",
                  fmt(row.amount_value)
                ] })
              ] }),
              /* @__PURE__ */ jsxs("span", { children: [
                fmtMoney(row.reporting_value, reporting),
                /* @__PURE__ */ jsxs("span", { style: { color: T.muted }, children: [
                  " \xB7 ",
                  share.toFixed(1),
                  "%"
                ] })
              ] })
            ]
          }
        ),
        /* @__PURE__ */ jsx(
          "div",
          {
            style: {
              background: T.border,
              borderRadius: "0.2rem",
              height: "0.5rem",
              overflow: "hidden"
            },
            role: "img",
            "aria-label": `${row.currency}: ${share.toFixed(1)} percent of holdings`,
            children: /* @__PURE__ */ jsx(
              "div",
              {
                style: {
                  width: `${Math.max(barWidth, 1)}%`,
                  height: "100%",
                  background: seriesColor(index)
                }
              }
            )
          }
        )
      ] }, row.currency);
    }) }),
    unconverted.length > 0 && /* @__PURE__ */ jsxs(
      "div",
      {
        style: {
          marginTop: "0.85rem",
          paddingTop: "0.65rem",
          borderTop: `1px solid ${T.border}`,
          fontSize: "0.8rem",
          color: T.muted
        },
        children: [
          /* @__PURE__ */ jsx("strong", { style: { color: T.foreground }, children: "Not included above:" }),
          " ",
          unconverted.map((r) => `${r.currency} (${fmt(r.amount_value)})`).join(", "),
          " \u2014 no exchange rate synced yet, so these are excluded from the percentages rather than counted at zero."
        ]
      }
    )
  ] });
}
export {
  WiseFxExposure as default
};
