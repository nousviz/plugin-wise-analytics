// WiseCashflow.tsx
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

// WiseCashflow.tsx
import { Fragment, jsx, jsxs } from "/api/widget-runtime/react-jsx-runtime.js";
var HEIGHT = 220;
var PAD_TOP = 16;
var PAD_BOTTOM = 28;
var PAD_LEFT = 8;
function WiseCashflow(props) {
  const config = props.config ?? {};
  const endpoint = config.endpoint ?? "/api/plugins/wise-analytics/cashflow?days=90";
  const title = config.title ?? "Money in vs out";
  const [days, setDays] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [hover, setHover] = useState(null);
  useEffect(() => {
    let cancelled = false;
    window.NousViz.widgets.apiFetch(endpoint).then((r) => r.ok ? r.json() : null).then((payload) => {
      if (cancelled) return;
      setDays(payload?.cashflow ?? []);
      setLoading(false);
    }).catch((err) => {
      if (cancelled) return;
      setError(err instanceof Error ? err.message : "Could not load cashflow");
      setLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, [endpoint]);
  if (loading) return /* @__PURE__ */ jsx("div", { style: panelStyle, children: "Loading cashflow\u2026" });
  if (error) {
    return /* @__PURE__ */ jsxs("div", { style: { ...panelStyle, borderColor: NEGATIVE }, children: [
      /* @__PURE__ */ jsx("strong", { children: "Could not load cashflow." }),
      /* @__PURE__ */ jsx("div", { style: { color: T.muted, fontSize: "0.85rem", marginTop: "0.25rem" }, children: error })
    ] });
  }
  const rows = days ?? [];
  if (rows.length === 0) {
    return /* @__PURE__ */ jsxs("div", { style: panelStyle, children: [
      /* @__PURE__ */ jsx("strong", { children: title }),
      /* @__PURE__ */ jsx("div", { style: { color: T.muted, fontSize: "0.85rem", marginTop: "0.5rem" }, children: "No completed transactions in this window yet. Run a sync, or widen the backfill window on the Settings tab." })
    ] });
  }
  const maxValue = Math.max(
    1,
    ...rows.map((d) => Math.max(Math.abs(d.money_in ?? 0), Math.abs(d.money_out ?? 0)))
  );
  const totalIn = rows.reduce((s, d) => s + (d.money_in ?? 0), 0);
  const totalOut = rows.reduce((s, d) => s + (d.money_out ?? 0), 0);
  const plotHeight = HEIGHT - PAD_TOP - PAD_BOTTOM;
  const slotWidth = 100 / rows.length;
  const barWidth = Math.max(slotWidth * 0.34, 0.4);
  return /* @__PURE__ */ jsxs("div", { style: panelStyle, children: [
    /* @__PURE__ */ jsxs("div", { style: { display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem" }, children: [
      /* @__PURE__ */ jsx("strong", { children: title }),
      /* @__PURE__ */ jsxs("div", { style: { display: "flex", gap: "1rem", fontSize: "0.8rem" }, children: [
        /* @__PURE__ */ jsxs("span", { style: { color: POSITIVE }, children: [
          "\u25B2 In ",
          fmt(totalIn)
        ] }),
        /* @__PURE__ */ jsxs("span", { style: { color: NEGATIVE }, children: [
          "\u25BC Out ",
          fmt(totalOut)
        ] })
      ] })
    ] }),
    /* @__PURE__ */ jsx("div", { style: { color: T.muted, fontSize: "0.75rem", marginTop: "0.15rem" }, children: "Mixed currencies \u2014 movement across all balances, not a single-currency total." }),
    /* @__PURE__ */ jsx("div", { style: { overflowX: "auto", marginTop: "0.75rem" }, children: /* @__PURE__ */ jsxs(
      "svg",
      {
        viewBox: `0 0 100 ${HEIGHT}`,
        preserveAspectRatio: "none",
        role: "img",
        "aria-label": `Cashflow: ${fmt(totalIn)} in, ${fmt(totalOut)} out across ${rows.length} days`,
        style: { width: "100%", minWidth: `${Math.max(rows.length * 8, 320)}px`, height: HEIGHT },
        children: [
          /* @__PURE__ */ jsx(
            "line",
            {
              x1: 0,
              y1: PAD_TOP + plotHeight,
              x2: 100,
              y2: PAD_TOP + plotHeight,
              stroke: T.border,
              strokeWidth: 0.3
            }
          ),
          rows.map((day, index) => {
            const slotX = index * slotWidth + PAD_LEFT / rows.length;
            const inHeight = (day.money_in ?? 0) / maxValue * plotHeight;
            const outHeight = (day.money_out ?? 0) / maxValue * plotHeight;
            const isHovered = hover === index;
            return /* @__PURE__ */ jsxs(
              "g",
              {
                onMouseEnter: () => setHover(index),
                onMouseLeave: () => setHover(null),
                children: [
                  /* @__PURE__ */ jsx(
                    "rect",
                    {
                      x: slotX,
                      y: PAD_TOP,
                      width: slotWidth,
                      height: plotHeight,
                      fill: isHovered ? T.accent : "transparent",
                      opacity: isHovered ? 0.25 : 0
                    }
                  ),
                  /* @__PURE__ */ jsx(
                    "rect",
                    {
                      x: slotX + slotWidth * 0.12,
                      y: PAD_TOP + plotHeight - inHeight,
                      width: barWidth,
                      height: Math.max(inHeight, 0),
                      fill: POSITIVE,
                      rx: 0.2
                    }
                  ),
                  /* @__PURE__ */ jsx(
                    "rect",
                    {
                      x: slotX + slotWidth * 0.52,
                      y: PAD_TOP + plotHeight - outHeight,
                      width: barWidth,
                      height: Math.max(outHeight, 0),
                      fill: NEGATIVE,
                      rx: 0.2
                    }
                  )
                ]
              },
              day.day
            );
          })
        ]
      }
    ) }),
    /* @__PURE__ */ jsx(
      "div",
      {
        style: {
          marginTop: "0.5rem",
          fontSize: "0.8rem",
          color: T.muted,
          minHeight: "1.2rem",
          fontVariantNumeric: "tabular-nums"
        },
        children: hover !== null && rows[hover] ? /* @__PURE__ */ jsxs(Fragment, { children: [
          /* @__PURE__ */ jsx("span", { style: { color: T.foreground }, children: rows[hover].day }),
          " \xB7 in ",
          /* @__PURE__ */ jsx("span", { style: { color: POSITIVE }, children: fmt(rows[hover].money_in) }),
          " \xB7 out ",
          /* @__PURE__ */ jsx("span", { style: { color: NEGATIVE }, children: fmt(rows[hover].money_out) }),
          " \xB7 net ",
          /* @__PURE__ */ jsx("span", { style: { color: (rows[hover].net ?? 0) >= 0 ? POSITIVE : NEGATIVE }, children: fmt(rows[hover].net) }),
          ` \xB7 ${fmt(rows[hover].activity_count)} transactions`
        ] }) : "Hover a day for the breakdown."
      }
    )
  ] });
}
export {
  WiseCashflow as default
};
