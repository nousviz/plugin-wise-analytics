// WiseBalanceCards.tsx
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

// WiseBalanceCards.tsx
import { jsx, jsxs } from "/api/widget-runtime/react-jsx-runtime.js";
function WiseBalanceCards(props) {
  const config = props.config ?? {};
  const endpoint = config.endpoint ?? "/api/plugins/wise-analytics/balances";
  const exposureEndpoint = config.exposure_endpoint ?? "/api/plugins/wise-analytics/fx-exposure";
  const [balances, setBalances] = useState(null);
  const [exposure, setExposure] = useState(null);
  const [reporting, setReporting] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  useEffect(() => {
    let cancelled = false;
    Promise.all([
      window.NousViz.widgets.apiFetch(endpoint).then((r) => r.ok ? r.json() : null),
      window.NousViz.widgets.apiFetch(exposureEndpoint).then((r) => r.ok ? r.json() : null)
    ]).then(([balancePayload, exposurePayload]) => {
      if (cancelled) return;
      setBalances(balancePayload?.balances ?? []);
      setExposure(exposurePayload?.exposure ?? []);
      setReporting(exposurePayload?.reporting_currency ?? "");
      setLoading(false);
    }).catch((err) => {
      if (cancelled) return;
      setError(err instanceof Error ? err.message : "Could not load balances");
      setLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, [endpoint, exposureEndpoint]);
  if (loading) {
    return /* @__PURE__ */ jsx("div", { style: panelStyle, children: "Loading balances\u2026" });
  }
  if (error) {
    return /* @__PURE__ */ jsxs("div", { style: { ...panelStyle, borderColor: "hsl(358 62% 56%)" }, children: [
      /* @__PURE__ */ jsx("strong", { children: "Could not load balances." }),
      /* @__PURE__ */ jsx("div", { style: { color: T.muted, fontSize: "0.85rem", marginTop: "0.25rem" }, children: error })
    ] });
  }
  const rows = balances ?? [];
  if (rows.length === 0) {
    return /* @__PURE__ */ jsxs("div", { style: panelStyle, children: [
      /* @__PURE__ */ jsx("strong", { children: "No balances yet." }),
      /* @__PURE__ */ jsx("div", { style: { color: T.muted, fontSize: "0.85rem", marginTop: "0.25rem" }, children: "Save your Wise API token on the Settings tab, then click Run sync." })
    ] });
  }
  const converted = (exposure ?? []).filter((e) => e.reporting_value !== null);
  const total = converted.reduce((sum, e) => sum + (e.reporting_value ?? 0), 0);
  const unconverted = (exposure ?? []).filter((e) => e.reporting_value === null);
  return /* @__PURE__ */ jsxs("div", { style: { display: "flex", flexDirection: "column", gap: "0.75rem" }, children: [
    /* @__PURE__ */ jsxs("div", { style: panelStyle, children: [
      /* @__PURE__ */ jsxs(
        "div",
        {
          style: {
            fontSize: "0.7rem",
            textTransform: "uppercase",
            letterSpacing: "0.06em",
            color: T.muted
          },
          children: [
            "Total across currencies",
            reporting ? ` (${reporting})` : ""
          ]
        }
      ),
      /* @__PURE__ */ jsx("div", { style: { fontSize: "2rem", fontWeight: 600, fontVariantNumeric: "tabular-nums" }, children: converted.length > 0 ? fmtMoney(total, reporting) : "\u2014" }),
      unconverted.length > 0 && /* @__PURE__ */ jsxs("div", { style: { color: T.muted, fontSize: "0.8rem", marginTop: "0.25rem" }, children: [
        "Excludes ",
        unconverted.map((e) => e.currency).join(", "),
        " \u2014 no exchange rate synced yet. Rates arrive on the next sync."
      ] })
    ] }),
    /* @__PURE__ */ jsx(
      "div",
      {
        style: {
          display: "grid",
          gridTemplateColumns: "repeat(auto-fill, minmax(180px, 1fr))",
          gap: "0.75rem"
        },
        children: rows.map((balance, index) => /* @__PURE__ */ jsxs("div", { style: panelStyle, children: [
          /* @__PURE__ */ jsxs(
            "div",
            {
              style: {
                display: "flex",
                alignItems: "center",
                gap: "0.4rem",
                fontSize: "0.7rem",
                textTransform: "uppercase",
                letterSpacing: "0.06em",
                color: T.muted
              },
              children: [
                /* @__PURE__ */ jsx(
                  "span",
                  {
                    "aria-hidden": "true",
                    style: {
                      width: "0.5rem",
                      height: "0.5rem",
                      borderRadius: "50%",
                      background: seriesColor(index),
                      flexShrink: 0
                    }
                  }
                ),
                balance.currency,
                balance.type === "SAVINGS" && " \xB7 Jar"
              ]
            }
          ),
          /* @__PURE__ */ jsx(
            "div",
            {
              style: {
                fontSize: "1.5rem",
                fontWeight: 600,
                fontVariantNumeric: "tabular-nums",
                marginTop: "0.25rem"
              },
              children: fmt(balance.amount_value)
            }
          ),
          balance.name && /* @__PURE__ */ jsx("div", { style: { color: T.muted, fontSize: "0.8rem" }, children: balance.name }),
          balance.reserved_value !== null && balance.reserved_value > 0 && /* @__PURE__ */ jsxs("div", { style: { color: T.muted, fontSize: "0.75rem", marginTop: "0.15rem" }, children: [
            fmt(balance.reserved_value),
            " reserved"
          ] })
        ] }, balance.balance_id))
      }
    )
  ] });
}
export {
  WiseBalanceCards as default
};
