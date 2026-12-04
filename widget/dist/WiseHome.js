// WiseHome.tsx
import { useCallback, useEffect, useRef, useState } from "/api/widget-runtime/react.js";

// _wise_shared.ts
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

// WiseHome.tsx
import { Fragment, jsx, jsxs } from "/api/widget-runtime/react-jsx-runtime.js";
var WARN = "hsl(38 80% 48%)";
var SOFT = "hsl(var(--primary) / 0.14)";
var FILL = "hsl(var(--muted-foreground) / 0.12)";
var PAGE = 50;
var PERIOD_LABEL = { 30: "last 30 days", 90: "last 90 days", 365: "last 12 months", 0: "all time" };
var KIND_LABEL = { in: "Received", out: "Sent", fx: "Converted" };
var KIND_COLOR = { in: POSITIVE, out: NEGATIVE, fx: T.primary };
var FLAG_LABEL = {
  file: "Has attachment",
  note: "Has note",
  nofile: "Missing invoice",
  nonote: "Missing note"
};
function money(value, currency, digits = 2) {
  if (value === null || value === void 0 || !Number.isFinite(Number(value))) return "\u2014";
  const n = Number(value);
  try {
    return new Intl.NumberFormat(void 0, {
      // "symbol", not "narrowSymbol": a Canadian and a US dollar must not look alike.
      style: "currency",
      currency,
      currencyDisplay: "symbol",
      minimumFractionDigits: digits,
      maximumFractionDigits: digits
    }).format(n);
  } catch {
    return `${n.toLocaleString(void 0, { minimumFractionDigits: digits, maximumFractionDigits: digits })} ${currency}`;
  }
}
function shortDate(iso) {
  if (!iso) return "\u2014";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "\u2014";
  const sameYear = d.getFullYear() === (/* @__PURE__ */ new Date()).getFullYear();
  return d.toLocaleDateString(void 0, sameYear ? { month: "short", day: "numeric" } : { month: "short", day: "numeric", year: "numeric" });
}
function ago(iso) {
  if (!iso) return "never";
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 6e4));
  if (mins < 60) return `${mins} min ago`;
  if (mins < 48 * 60) return `${Math.round(mins / 60)} h ago`;
  return `${Math.round(mins / 1440)} days ago`;
}
function Trend({ points, now, color }) {
  const w = 200, h = 36, end = Date.now(), start = end - 90 * 864e5;
  const series = points.map((p) => ({ t: Math.max(start, new Date(p.day).getTime()), v: p.value }));
  if (now !== null) series.push({ t: end, v: now });
  if (series.length < 2) {
    return /* @__PURE__ */ jsx("svg", { viewBox: `0 0 ${w} ${h}`, preserveAspectRatio: "none", className: "wh-spark", "aria-hidden": "true", children: /* @__PURE__ */ jsx("line", { x1: "0", x2: w, y1: h / 2, y2: h / 2, stroke: T.border, strokeWidth: "1.5", strokeDasharray: "4 4", vectorEffect: "non-scaling-stroke" }) });
  }
  const lo = Math.min(...series.map((s) => s.v)), hi = Math.max(...series.map((s) => s.v)), span = hi - lo || 1;
  const x = (t) => (t - start) / (end - start) * w;
  const y = (v) => h - 4 - (v - lo) / span * (h - 10);
  let d = `M${x(series[0].t).toFixed(1)} ${y(series[0].v).toFixed(1)}`;
  for (let i = 1; i < series.length; i++) d += ` H${x(series[i].t).toFixed(1)} V${y(series[i].v).toFixed(1)}`;
  const last = series[series.length - 1];
  return /* @__PURE__ */ jsxs("svg", { viewBox: `0 0 ${w} ${h}`, preserveAspectRatio: "none", className: "wh-spark", "aria-hidden": "true", children: [
    /* @__PURE__ */ jsx("path", { d: `${d} V${h} H${x(series[0].t).toFixed(1)} Z`, fill: color, opacity: "0.12" }),
    /* @__PURE__ */ jsx("path", { d, fill: "none", stroke: color, strokeWidth: "1.6", vectorEffect: "non-scaling-stroke" }),
    /* @__PURE__ */ jsx("circle", { cx: x(last.t) - 2, cy: y(last.v), r: "2.6", fill: color })
  ] });
}
function Flow({ flow, currency }) {
  const months = [];
  const by = new Map(flow.map((f) => [f.month, f]));
  const now = /* @__PURE__ */ new Date();
  for (let k = 11; k >= 0; k--) {
    const d = new Date(now.getFullYear(), now.getMonth() - k, 1);
    const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
    const f = by.get(key);
    months.push({ key, label: d.toLocaleDateString(void 0, { month: "short" }), i: Number(f?.money_in ?? 0), o: Number(f?.money_out ?? 0) });
  }
  const max = Math.max(1, ...months.map((m) => Math.max(m.i, m.o)));
  const w = 720, h = 300, mid = 150, step = w / 12, bw = 24, sc = 120 / max;
  const net = months.map((m, i) => `${i ? "L" : "M"}${(i * step + step / 2).toFixed(1)} ${(mid - (m.i - m.o) * sc).toFixed(1)}`).join(" ");
  return /* @__PURE__ */ jsxs("svg", { viewBox: `0 0 ${w} ${h}`, className: "wh-flow", role: "img", "aria-label": `Money in and out by month, in ${currency}`, children: [
    /* @__PURE__ */ jsx("line", { x1: "0", x2: w, y1: mid, y2: mid, stroke: T.border }),
    /* @__PURE__ */ jsxs("text", { x: "0", y: mid - 124, fontSize: "10", fill: T.muted, children: [
      money(max, currency, 0),
      " in"
    ] }),
    /* @__PURE__ */ jsxs("text", { x: "0", y: mid + 132, fontSize: "10", fill: T.muted, children: [
      money(max, currency, 0),
      " out"
    ] }),
    months.map((m, i) => {
      const cx = i * step + step / 2;
      return /* @__PURE__ */ jsxs("g", { children: [
        /* @__PURE__ */ jsx("title", { children: `${m.label}: in ${money(m.i, currency, 0)}, out ${money(m.o, currency, 0)}, net ${money(m.i - m.o, currency, 0)}` }),
        /* @__PURE__ */ jsx("rect", { x: cx - step / 2, y: "0", width: step, height: h, fill: "transparent" }),
        /* @__PURE__ */ jsx("rect", { x: cx - bw / 2, y: mid - m.i * sc, width: bw, height: m.i * sc, rx: "2", fill: POSITIVE, opacity: "0.85" }),
        /* @__PURE__ */ jsx("rect", { x: cx - bw / 2, y: mid, width: bw, height: m.o * sc, rx: "2", fill: NEGATIVE, opacity: "0.85" }),
        /* @__PURE__ */ jsx("text", { x: cx, y: h - 6, textAnchor: "middle", fontSize: "11", fill: T.muted, children: m.label })
      ] }, m.key);
    }),
    /* @__PURE__ */ jsx("path", { d: net, fill: "none", stroke: T.primary, strokeWidth: "2" }),
    months.map((m, i) => /* @__PURE__ */ jsx("circle", { cx: i * step + step / 2, cy: mid - (m.i - m.o) * sc, r: i === 11 ? 4 : 2.5, fill: T.primary }, m.key))
  ] });
}
var CSS = `
.wh { display: grid; grid-template-columns: minmax(0, 1fr); gap: 14px; color: ${T.foreground}; font-size: 14px; }
.wh * { box-sizing: border-box; }
.wh-num { font-variant-numeric: tabular-nums; font-feature-settings: "tnum"; }
.wh-muted { color: ${T.muted}; }
.wh-small { font-size: 12.5px; }
.wh-h { font-size: 14px; font-weight: 600; margin: 0; }
.wh-head { display: flex; flex-wrap: wrap; gap: 8px 14px; align-items: baseline; justify-content: space-between; }
.wh-summary { display: grid; gap: 12px; grid-template-columns: minmax(240px, 1.3fr) repeat(4, minmax(140px, 1fr)); }
.wh-big { font-size: 32px; font-weight: 500; line-height: 1.15; margin: 6px 0 4px; letter-spacing: -0.01em; }
.wh-tile-v { font-size: 20px; margin: 6px 0 2px; }
.wh-balances { display: grid; gap: 12px; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); }
.wh-spark { display: block; width: 100%; height: 36px; margin-top: 8px; }
.wh-share { height: 4px; border-radius: 2px; background: ${FILL}; margin-top: 10px; }
.wh-share i { display: block; height: 100%; border-radius: 2px; background: ${T.primary}; }
.wh-two { display: grid; gap: 12px; grid-template-columns: minmax(0, 1.6fr) minmax(0, 1fr); align-items: start; }
.wh-flow { display: block; width: 100%; height: auto; margin-top: 8px; }
.wh-legend { display: flex; gap: 14px; flex-wrap: wrap; margin-top: 6px; }
.wh-legend i { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 5px; vertical-align: -1px; }
.wh-attn { display: grid; gap: 8px; margin-top: 12px; }
.wh-attn button { display: flex; justify-content: space-between; gap: 12px; align-items: center; width: 100%; text-align: left; font: inherit;
  color: inherit; background: ${FILL}; border: 1px solid ${T.border}; border-left: 3px solid ${WARN}; border-radius: 8px; padding: 9px 12px; cursor: pointer; }
.wh-attn button.ok { border-left-color: ${POSITIVE}; }
.wh-bars { display: grid; gap: 9px; margin-top: 12px; }
.wh-bars .row { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 4px 12px; }
.wh-bars .t { height: 5px; grid-column: 1 / -1; background: ${FILL}; border-radius: 3px; }
.wh-bars .t i { display: block; height: 100%; background: ${T.primary}; border-radius: 3px; }
.wh-tools { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin: 12px 0 10px; }
.wh-search { flex: 1 1 260px; min-width: 200px; font: inherit; padding: 8px 12px; border-radius: 8px; border: 1px solid ${T.border};
  background: transparent; color: inherit; }
.wh-seg { display: inline-flex; border: 1px solid ${T.border}; border-radius: 8px; overflow: hidden; }
.wh-seg button { font: inherit; font-size: 13px; padding: 5px 10px; border: 0; background: none; color: ${T.muted}; cursor: pointer; }
.wh-seg button + button { border-left: 1px solid ${T.border}; }
.wh-seg button[aria-pressed="true"], .wh-chip[aria-pressed="true"] { background: ${SOFT}; color: ${T.primary}; font-weight: 500; }
.wh-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.wh-chip { font: inherit; font-size: 13px; padding: 4px 10px; border-radius: 999px; border: 1px solid ${T.border}; background: none; color: ${T.muted}; cursor: pointer; }
.wh-chip[aria-pressed="true"] { border-color: ${T.primary}; }
.wh button:focus-visible, .wh input:focus-visible, .wh tr:focus-visible, .wh a:focus-visible { outline: 2px solid ${T.primary}; outline-offset: 2px; }
.wh-scroll { overflow-x: auto; margin-top: 10px; }
.wh-headtools { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.wh-menu { margin-top: 10px; border: 1px solid ${T.border}; border-radius: 8px; overflow: hidden; }
.wh-menu button { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 2px 12px; width: 100%; text-align: left; font: inherit; font-size: 13px; padding: 8px 12px; border: 0; border-top: 1px solid ${T.border}; background: none; color: ${T.foreground}; cursor: pointer; }
.wh-menu button:first-child { border-top: 0; }
.wh-menu button:hover:not(:disabled) { background: ${FILL}; }
.wh-menu button:disabled { opacity: 0.6; cursor: default; }
.wh-menu-note { padding: 8px 12px; border-top: 1px solid ${T.border}; }
.wh table { width: 100%; border-collapse: collapse; min-width: 760px; }
.wh th { text-align: left; font-size: 12px; font-weight: 500; color: ${T.muted}; padding: 8px 10px; border-bottom: 1px solid ${T.border}; white-space: nowrap; }
.wh td { padding: 10px; border-bottom: 1px solid ${T.border}; vertical-align: top; }
.wh .r { text-align: right; }
.wh tbody tr.pick { cursor: pointer; }
.wh tbody tr.pick:hover, .wh tbody tr.sel { background: ${FILL}; }
.wh-pill { font-size: 12px; padding: 1px 8px; border-radius: 999px; border: 1px solid currentColor; white-space: nowrap; }
.wh-mark { font-size: 11px; padding: 1px 6px; border-radius: 4px; background: ${FILL}; color: ${T.muted}; margin-right: 6px; white-space: nowrap; }
.wh-mark.miss { background: hsl(38 80% 48% / 0.16); color: ${WARN}; }
.wh-foot { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; margin-top: 10px; align-items: center; }
.wh-btn { font: inherit; font-size: 13px; border: 1px solid ${T.border}; background: ${FILL}; color: inherit; border-radius: 8px; padding: 5px 12px; cursor: pointer; }
.wh-drawer { position: fixed; top: 0; right: 0; height: 100%; width: min(430px, 100%); background: ${T.card}; color: ${T.cardForeground};
  border-left: 1px solid ${T.border}; padding: 20px; overflow-y: auto; z-index: 60; box-shadow: -12px 0 30px rgb(0 0 0 / 0.22); font-size: 14px; }
.wh-kv { display: grid; grid-template-columns: 1fr auto; gap: 8px 16px; padding: 12px 0; border-top: 1px dashed ${T.border}; margin: 12px 0 0; }
.wh-kv dt { color: ${T.muted}; } .wh-kv dd { margin: 0; text-align: right; overflow-wrap: anywhere; }
.wh-box { border: 1px solid ${T.border}; border-radius: 8px; padding: 10px 12px; margin-top: 8px; overflow-wrap: anywhere; }
.wh-notice { border-left: 3px solid ${WARN}; }
@media (max-width: 980px) { .wh-summary { grid-template-columns: repeat(2, minmax(0, 1fr)); } .wh-summary > :first-child { grid-column: 1 / -1; } .wh-two { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 460px) { .wh-summary { grid-template-columns: minmax(0, 1fr); } .wh-big { font-size: 26px; } }
`;
function WiseHome(props) {
  const base = `/api/plugins/${props.pluginId || "wise-analytics"}`;
  const [home, setHome] = useState(null);
  const [homeError, setHomeError] = useState(null);
  const [page, setPage] = useState(null);
  const [txError, setTxError] = useState(null);
  const [txLoading, setTxLoading] = useState(true);
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("all");
  const [days, setDays] = useState(90);
  const [currency, setCurrency] = useState(null);
  const [flags, setFlags] = useState([]);
  const [selected, setSelected] = useState(null);
  const [history, setHistory] = useState(null);
  const [exportOpen, setExportOpen] = useState(false);
  const [exporting, setExporting] = useState(null);
  const [exportNote, setExportNote] = useState(null);
  const listRef = useRef(null);
  const seq = useRef(0);
  const [epoch, setEpoch] = useState(0);
  const [switching, setSwitching] = useState(false);
  const [switchError, setSwitchError] = useState(null);
  useEffect(() => {
    let cancelled = false;
    window.NousViz.widgets.apiFetch(`${base}/home`).then(async (r) => {
      if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? `HTTP ${r.status}`);
      return r.json();
    }).then((data) => {
      if (!cancelled) setHome(data);
    }).catch((e) => {
      if (!cancelled) setHomeError(e instanceof Error ? e.message : "Could not load");
    });
    return () => {
      cancelled = true;
    };
  }, [base, epoch]);
  useEffect(() => {
    const id = setTimeout(() => setQ(text.trim()), 300);
    return () => clearTimeout(id);
  }, [text]);
  const load = useCallback((offset) => {
    const mine = ++seq.current;
    const p = new URLSearchParams({ days: String(days), limit: String(PAGE), offset: String(offset) });
    if (q) p.set("q", q);
    if (kind !== "all") p.set("kind", kind);
    if (currency) p.set("currency", currency);
    if (flags.length) p.set("flags", flags.join(","));
    setTxLoading(true);
    window.NousViz.widgets.apiFetch(`${base}/transactions?${p.toString()}`).then(async (r) => {
      if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? `HTTP ${r.status}`);
      return r.json();
    }).then((data) => {
      if (mine !== seq.current) return;
      setPage((prev) => offset && prev ? { ...data, rows: [...prev.rows, ...data.rows] } : data);
      setTxError(null);
      setTxLoading(false);
    }).catch((e) => {
      if (mine !== seq.current) return;
      setTxError(e instanceof Error ? e.message : "Could not load transactions");
      setTxLoading(false);
    });
  }, [base, q, kind, days, currency, flags, epoch]);
  useEffect(() => {
    load(0);
  }, [load]);
  const download = useCallback(async (what) => {
    const p = new URLSearchParams({ what, days: String(days) });
    if (currency) p.set("currency", currency);
    if (what === "transactions") {
      if (q) p.set("q", q);
      if (kind !== "all") p.set("kind", kind);
      if (flags.length) p.set("flags", flags.join(","));
    }
    setExporting(what);
    setExportNote(null);
    try {
      const r = await window.NousViz.widgets.apiFetch(`${base}/export?${p.toString()}`);
      if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? `HTTP ${r.status}`);
      const blob = await r.blob();
      const name = /filename="([^"]+)"/.exec(r.headers.get("Content-Disposition") ?? "")?.[1] ?? `wise-${what}.csv`;
      const rows = Number(r.headers.get("X-Export-Rows"));
      const cut = r.headers.get("X-Export-Cut-Short") === "1";
      const url = URL.createObjectURL(blob);
      const a2 = document.createElement("a");
      a2.href = url;
      a2.download = name;
      document.body.appendChild(a2);
      a2.click();
      a2.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1e4);
      const count = Number.isFinite(rows) ? `${rows.toLocaleString()} ${rows === 1 ? "row" : "rows"}` : "file";
      setExportNote(cut ? { ok: false, text: `Saved ${name}: the first ${count} only. Narrow the period to get the rest.` } : { ok: true, text: `Saved ${name} (${count}).` });
    } catch (e) {
      setExportNote({ ok: false, text: `Could not export: ${e instanceof Error ? e.message : "unknown error"}` });
    } finally {
      setExporting(null);
    }
  }, [base, q, kind, days, currency, flags]);
  const switchPrivacy = useCallback((on) => {
    setSwitching(true);
    setSwitchError(null);
    window.NousViz.widgets.apiFetch(`${base}/privacy`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ on })
    }).then(async (r) => {
      if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? `HTTP ${r.status}`);
      setHome(null);
      setSelected(null);
      setHistory(null);
      setPage(null);
      setText("");
      setQ("");
      setEpoch((n) => n + 1);
    }).catch((e) => setSwitchError(e instanceof Error ? e.message : "Could not switch privacy mode")).finally(() => setSwitching(false));
  }, [base]);
  useEffect(() => {
    setHistory(null);
    if (!selected?.who) return;
    let cancelled = false;
    const p = new URLSearchParams({ who: selected.who, days: "365", limit: "20" });
    window.NousViz.widgets.apiFetch(`${base}/transactions?${p.toString()}`).then((r) => r.ok ? r.json() : null).then((data) => {
      if (!cancelled) setHistory(data?.rows ?? []);
    }).catch(() => {
      if (!cancelled) setHistory([]);
    });
    return () => {
      cancelled = true;
    };
  }, [base, selected]);
  useEffect(() => {
    if (!selected) return;
    const onKey = (e) => {
      if (e.key === "Escape") setSelected(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [selected]);
  if (homeError) {
    return /* @__PURE__ */ jsxs("div", { style: { ...panelStyle, borderColor: NEGATIVE }, children: [
      /* @__PURE__ */ jsx("strong", { children: "Could not load the Wise home page." }),
      /* @__PURE__ */ jsx("div", { style: { color: T.muted, fontSize: "0.85rem", marginTop: "0.25rem" }, children: homeError })
    ] });
  }
  if (!home) return /* @__PURE__ */ jsx("div", { style: panelStyle, children: "Loading\u2026" });
  const rep = home.reporting_currency;
  const m = home.last_30_days;
  const change = home.total_30d_ago === null ? null : home.total - home.total_30d_ago;
  const moved = Number(m.out_30 ?? 0) + Number(m.fx_30 ?? 0);
  const a = home.attention;
  const currencies = home.balances.map((b) => b.currency).filter((c, i, all) => all.indexOf(c) === i);
  const showing = page?.rows ?? [];
  const focusList = (next) => {
    setText("");
    setQ("");
    setKind(next.kind ?? "all");
    setDays(next.days ?? 365);
    setCurrency(next.currency ?? null);
    setFlags(next.flags ?? []);
    listRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  const toggleFlag = (f) => setFlags((cur) => cur.includes(f) ? cur.filter((x) => x !== f) : [...cur, f]);
  const tile = (label, value, sub, color) => /* @__PURE__ */ jsxs("div", { style: panelStyle, children: [
    /* @__PURE__ */ jsx("div", { className: "wh-muted wh-small", children: label }),
    /* @__PURE__ */ jsx("div", { className: "wh-tile-v wh-num", style: color ? { color } : void 0, children: money(value, rep, 0) }),
    /* @__PURE__ */ jsx("div", { className: "wh-muted wh-small", children: sub })
  ] });
  const plural = (n, one, many) => `${n ?? 0} ${Number(n) === 1 ? one : many}`;
  return /* @__PURE__ */ jsxs("div", { className: "wh", children: [
    /* @__PURE__ */ jsx("style", { children: CSS }),
    /* @__PURE__ */ jsxs("div", { className: "wh-head", children: [
      /* @__PURE__ */ jsxs("span", { className: "wh-muted wh-small", children: [
        "Totals in ",
        rep,
        ", converted at the latest synced rate. Last sync ",
        ago(home.last_sync_at),
        "."
      ] }),
      /* @__PURE__ */ jsxs(
        "button",
        {
          type: "button",
          className: "wh-chip",
          role: "switch",
          "aria-checked": home.privacy,
          "aria-pressed": home.privacy,
          disabled: switching,
          onClick: () => switchPrivacy(!home.privacy),
          title: "Show names as contacts and hide references and notes, for presenting",
          children: [
            "Privacy mode: ",
            switching ? "switching\u2026" : home.privacy ? "on" : "off"
          ]
        }
      ),
      home.unconverted.length > 0 && /* @__PURE__ */ jsxs("span", { className: "wh-small", style: { color: WARN }, children: [
        "Not in the total, no rate synced: ",
        home.unconverted.join(", ")
      ] })
    ] }),
    switchError && /* @__PURE__ */ jsxs("div", { className: "wh-small", style: { color: NEGATIVE }, children: [
      "Could not switch privacy mode: ",
      switchError
    ] }),
    home.privacy && /* @__PURE__ */ jsxs("div", { style: panelStyle, className: "wh-notice", role: "status", children: [
      /* @__PURE__ */ jsx("strong", { children: "Privacy mode is on." }),
      " ",
      /* @__PURE__ */ jsx("span", { className: "wh-muted", children: "Names show as contacts; references, notes and Wise numbers are hidden. Amounts, dates and currencies are real." })
    ] }),
    /* @__PURE__ */ jsxs("section", { className: "wh-summary", "aria-label": "Summary", children: [
      /* @__PURE__ */ jsxs("div", { style: panelStyle, children: [
        /* @__PURE__ */ jsx("div", { className: "wh-muted wh-small", children: "Total across all balances" }),
        /* @__PURE__ */ jsx("div", { className: "wh-big wh-num", children: money(home.total, rep) }),
        change === null ? /* @__PURE__ */ jsx("div", { className: "wh-muted wh-small", children: "No 30-day comparison yet: the history is shorter than that." }) : /* @__PURE__ */ jsxs("div", { className: "wh-small", children: [
          /* @__PURE__ */ jsxs("span", { className: "wh-num", style: { color: change >= 0 ? POSITIVE : NEGATIVE }, children: [
            change >= 0 ? "+" : "\u2212",
            money(Math.abs(change), rep, 0),
            home.total_30d_ago ? ` (${(change / home.total_30d_ago * 100).toFixed(1)}%)` : ""
          ] }),
          " ",
          /* @__PURE__ */ jsx("span", { className: "wh-muted", children: "against 30 days ago, at today's rates" })
        ] })
      ] }),
      tile("Money in, 30 days", m.in_30, plural(m.in_count, "receipt", "receipts"), POSITIVE),
      tile("Money out, 30 days", m.out_30, `${plural(m.out_count, "payment", "payments")} to ${plural(m.out_people, "recipient", "recipients")}`, NEGATIVE),
      tile("Converted, 30 days", m.fx_30, plural(m.fx_count, "conversion", "conversions")),
      tile("Fees, 30 days", m.fees_30, moved > 0 ? `${(Number(m.fees_30 ?? 0) / moved * 100).toFixed(2)}% of money moved` : "nothing moved")
    ] }),
    /* @__PURE__ */ jsxs("section", { "aria-label": "Balances", children: [
      /* @__PURE__ */ jsxs("div", { className: "wh-head", style: { marginBottom: 10 }, children: [
        /* @__PURE__ */ jsx("h3", { className: "wh-h", children: "Balances" }),
        /* @__PURE__ */ jsx("span", { className: "wh-muted wh-small", children: "Line: the last 90 days. Bar: share of the total." })
      ] }),
      /* @__PURE__ */ jsx("div", { className: "wh-balances", children: home.balances.map((b) => /* @__PURE__ */ jsxs("div", { style: panelStyle, children: [
        /* @__PURE__ */ jsxs("div", { style: { display: "flex", justifyContent: "space-between", alignItems: "baseline" }, children: [
          /* @__PURE__ */ jsxs("span", { style: { fontWeight: 600, letterSpacing: "0.04em" }, children: [
            b.currency,
            b.name ? ` \xB7 ${b.name}` : ""
          ] }),
          /* @__PURE__ */ jsx("span", { className: "wh-muted wh-small wh-num", children: b.share === null ? "" : `${(b.share * 100).toFixed(0)}%` })
        ] }),
        /* @__PURE__ */ jsx("div", { className: "wh-num", style: { fontSize: 19, marginTop: 6 }, children: money(b.amount, b.currency) }),
        /* @__PURE__ */ jsx("div", { className: "wh-muted wh-small wh-num", children: b.currency === rep ? "\xA0" : b.reporting_value === null ? "no rate synced" : `about ${money(b.reporting_value, rep, 0)}` }),
        /* @__PURE__ */ jsx(Trend, { points: b.trend, now: b.amount, color: T.primary }),
        /* @__PURE__ */ jsx("div", { className: "wh-share", children: /* @__PURE__ */ jsx("i", { style: { width: `${((b.share ?? 0) * 100).toFixed(1)}%` } }) }),
        /* @__PURE__ */ jsx("div", { className: "wh-muted wh-small", style: { marginTop: 8 }, children: b.last_date ? `${b.last_kind === "in" ? "Received from" : b.last_kind === "out" ? "Sent to" : "Converted,"} ${b.last_kind === "fx" ? "" : `${b.last_who ?? "unknown"}, `}${shortDate(b.last_date)}` : "No movement in the synced history" })
      ] }, b.balance_id)) })
    ] }),
    home.movements === 0 ? /* @__PURE__ */ jsxs("div", { style: panelStyle, className: "wh-notice", children: [
      /* @__PURE__ */ jsx("strong", { children: home.statements_available ? "No transactions synced yet." : "Wise does not provide statements for this account." }),
      /* @__PURE__ */ jsx("div", { className: "wh-muted wh-small", style: { marginTop: 4 }, children: home.statements_available ? "Run a sync from the Settings tab. Transactions, money in and out, and paperwork checks appear here afterwards." : `${home.blocked_reason ?? "Statements need strong customer authentication outside the US, CA, AU, NZ, SG and MY."} Balances above still update on every sync.` })
    ] }) : /* @__PURE__ */ jsxs(Fragment, { children: [
      /* @__PURE__ */ jsxs("section", { className: "wh-two", children: [
        /* @__PURE__ */ jsxs("div", { style: panelStyle, children: [
          /* @__PURE__ */ jsxs("div", { className: "wh-head", children: [
            /* @__PURE__ */ jsx("h3", { className: "wh-h", children: "Money in and out, last 12 months" }),
            /* @__PURE__ */ jsxs("span", { className: "wh-muted wh-small", children: [
              "in ",
              rep,
              "; conversions left out"
            ] })
          ] }),
          /* @__PURE__ */ jsx(Flow, { flow: home.flow, currency: rep }),
          /* @__PURE__ */ jsxs("div", { className: "wh-legend wh-small wh-muted", children: [
            /* @__PURE__ */ jsxs("span", { children: [
              /* @__PURE__ */ jsx("i", { style: { background: POSITIVE } }),
              "In"
            ] }),
            /* @__PURE__ */ jsxs("span", { children: [
              /* @__PURE__ */ jsx("i", { style: { background: NEGATIVE } }),
              "Out"
            ] }),
            /* @__PURE__ */ jsxs("span", { children: [
              /* @__PURE__ */ jsx("i", { style: { background: T.primary } }),
              "Net"
            ] })
          ] })
        ] }),
        /* @__PURE__ */ jsxs("div", { style: panelStyle, children: [
          /* @__PURE__ */ jsx("h3", { className: "wh-h", children: "Needs attention" }),
          /* @__PURE__ */ jsxs("div", { className: "wh-attn", children: [
            a.no_file > 0 && /* @__PURE__ */ jsxs("button", { type: "button", onClick: () => focusList({ kind: "out", flags: ["nofile"] }), children: [
              /* @__PURE__ */ jsxs("span", { children: [
                /* @__PURE__ */ jsxs("b", { children: [
                  a.no_file,
                  " of ",
                  a.payments_12m,
                  " payments"
                ] }),
                " have no invoice attached"
              ] }),
              /* @__PURE__ */ jsx("span", { className: "wh-muted wh-small", children: "Show" })
            ] }),
            a.no_note > 0 && /* @__PURE__ */ jsxs("button", { type: "button", onClick: () => focusList({ kind: "out", flags: ["nonote"] }), children: [
              /* @__PURE__ */ jsxs("span", { children: [
                /* @__PURE__ */ jsxs("b", { children: [
                  a.no_note,
                  " of ",
                  a.payments_12m,
                  " payments"
                ] }),
                " have no note"
              ] }),
              /* @__PURE__ */ jsx("span", { className: "wh-muted wh-small", children: "Show" })
            ] }),
            a.idle.map((i) => /* @__PURE__ */ jsxs("button", { type: "button", onClick: () => focusList({ currency: i.currency, days: 0 }), children: [
              /* @__PURE__ */ jsxs("span", { children: [
                /* @__PURE__ */ jsx("b", { children: money(i.amount, i.currency) }),
                " ",
                i.days === null ? "has not moved in the synced history" : `has not moved for ${i.days} days`
              ] }),
              /* @__PURE__ */ jsx("span", { className: "wh-muted wh-small", children: "Show" })
            ] }, i.currency)),
            a.fx_cost_pct !== null && /* @__PURE__ */ jsxs("button", { type: "button", className: "ok", onClick: () => focusList({ kind: "fx", days: 90 }), children: [
              /* @__PURE__ */ jsxs("span", { children: [
                "Conversions cost ",
                /* @__PURE__ */ jsxs("b", { children: [
                  a.fx_cost_pct.toFixed(2),
                  "%"
                ] }),
                " in fees, last 90 days"
              ] }),
              /* @__PURE__ */ jsx("span", { className: "wh-muted wh-small", children: "Show" })
            ] }),
            a.no_file === 0 && a.no_note === 0 && a.idle.length === 0 && a.fx_cost_pct === null && /* @__PURE__ */ jsx("div", { className: "wh-muted wh-small", children: "Nothing needs attention." })
          ] }),
          home.payees.length > 0 && /* @__PURE__ */ jsxs(Fragment, { children: [
            /* @__PURE__ */ jsx("h3", { className: "wh-h", style: { marginTop: 18 }, children: "Where the money goes, 12 months" }),
            /* @__PURE__ */ jsx("div", { className: "wh-bars", children: home.payees.map((p) => /* @__PURE__ */ jsxs("div", { className: "row", children: [
              /* @__PURE__ */ jsx("span", { children: p.who }),
              /* @__PURE__ */ jsx("span", { className: "wh-num", children: money(p.total, rep, 0) }),
              /* @__PURE__ */ jsx("div", { className: "t", children: /* @__PURE__ */ jsx("i", { style: { width: `${(p.total / (home.payees[0].total || 1) * 100).toFixed(0)}%` } }) })
            ] }, p.who)) })
          ] })
        ] })
      ] }),
      /* @__PURE__ */ jsxs("section", { style: panelStyle, ref: listRef, children: [
        /* @__PURE__ */ jsxs("div", { className: "wh-head", children: [
          /* @__PURE__ */ jsx("h3", { className: "wh-h", children: "Transactions" }),
          /* @__PURE__ */ jsxs("div", { className: "wh-headtools", children: [
            /* @__PURE__ */ jsx("div", { className: "wh-seg", role: "group", "aria-label": "Period", children: [[30, "30 days"], [90, "90 days"], [365, "12 months"], [0, "All"]].map(([v, label]) => /* @__PURE__ */ jsx("button", { type: "button", "aria-pressed": days === v, onClick: () => setDays(v), children: label }, v)) }),
            /* @__PURE__ */ jsx("button", { type: "button", className: "wh-chip", "aria-expanded": exportOpen, "aria-controls": "wh-export-menu", onClick: () => setExportOpen((o) => !o), children: "Export CSV" })
          ] })
        ] }),
        exportOpen && /* @__PURE__ */ jsxs("div", { className: "wh-menu", id: "wh-export-menu", role: "group", "aria-label": "Export CSV", children: [
          [
            ["transactions", "These transactions", `${page ? page.total.toLocaleString() : "\u2026"}, exactly what the filters below show`],
            ["lines", "Every balance line", `${PERIOD_LABEL[days] ?? "this period"}${currency ? `, ${currency}` : ""}: fees and both sides of each conversion, for reconciling`]
          ].map(([what, label, hint]) => /* @__PURE__ */ jsxs("button", { type: "button", disabled: exporting !== null, onClick: () => download(what), children: [
            /* @__PURE__ */ jsx("span", { children: exporting === what ? "Preparing\u2026" : label }),
            /* @__PURE__ */ jsx("span", { className: "wh-muted wh-small", children: hint })
          ] }, what)),
          home.privacy && /* @__PURE__ */ jsx("div", { className: "wh-menu-note wh-small wh-muted", children: 'Privacy mode is on: a file holds the same aliases as this page, and "Hidden" for references and notes.' }),
          exportNote && /* @__PURE__ */ jsx("div", { className: "wh-menu-note wh-small", role: "status", style: { color: exportNote.ok ? T.muted : WARN }, children: exportNote.text })
        ] }),
        /* @__PURE__ */ jsxs("div", { className: "wh-tools", children: [
          /* @__PURE__ */ jsx(
            "input",
            {
              className: "wh-search",
              type: "search",
              value: text,
              onChange: (e) => setText(e.target.value),
              placeholder: "Search name, reference, note, amount or currency",
              "aria-label": "Search transactions"
            }
          ),
          /* @__PURE__ */ jsx("div", { className: "wh-seg", role: "group", "aria-label": "Direction", children: [["all", "All"], ["in", "In"], ["out", "Out"], ["fx", "Conversions"]].map(([v, label]) => /* @__PURE__ */ jsx("button", { type: "button", "aria-pressed": kind === v, onClick: () => setKind(v), children: label }, v)) })
        ] }),
        /* @__PURE__ */ jsxs("div", { className: "wh-chips", role: "group", "aria-label": "Filters", children: [
          currencies.map((c) => /* @__PURE__ */ jsx("button", { type: "button", className: "wh-chip", "aria-pressed": currency === c, onClick: () => setCurrency(currency === c ? null : c), children: c }, c)),
          Object.keys(FLAG_LABEL).map((f) => /* @__PURE__ */ jsx("button", { type: "button", className: "wh-chip", "aria-pressed": flags.includes(f), onClick: () => toggleFlag(f), children: FLAG_LABEL[f] }, f))
        ] }),
        /* @__PURE__ */ jsx("div", { className: "wh-scroll", children: /* @__PURE__ */ jsxs("table", { children: [
          /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsxs("tr", { children: [
            /* @__PURE__ */ jsx("th", { children: "Date" }),
            /* @__PURE__ */ jsx("th", { children: "Who and what" }),
            /* @__PURE__ */ jsx("th", { children: "Type" }),
            /* @__PURE__ */ jsx("th", { className: "r", children: "Amount" }),
            /* @__PURE__ */ jsxs("th", { className: "r", children: [
              "In ",
              rep
            ] }),
            /* @__PURE__ */ jsx("th", { className: "r", children: "Fee" }),
            /* @__PURE__ */ jsx("th", { children: "Paperwork" })
          ] }) }),
          /* @__PURE__ */ jsxs("tbody", { children: [
            showing.map((t) => /* @__PURE__ */ jsxs(
              "tr",
              {
                tabIndex: 0,
                className: `pick${selected?.id === t.id ? " sel" : ""}`,
                onClick: () => setSelected(t),
                onKeyDown: (e) => {
                  if (e.key === "Enter") setSelected(t);
                },
                children: [
                  /* @__PURE__ */ jsx("td", { className: "wh-num wh-muted", style: { whiteSpace: "nowrap" }, children: shortDate(t.line_date) }),
                  /* @__PURE__ */ jsxs("td", { children: [
                    /* @__PURE__ */ jsx("div", { children: t.who ?? "\u2014" }),
                    /* @__PURE__ */ jsx("div", { className: "wh-muted wh-small", children: [t.reference, t.note].filter(Boolean).join(" \xB7 ") })
                  ] }),
                  /* @__PURE__ */ jsx("td", { children: /* @__PURE__ */ jsx("span", { className: "wh-pill", style: { color: KIND_COLOR[t.kind] }, children: KIND_LABEL[t.kind] }) }),
                  /* @__PURE__ */ jsxs("td", { className: "r wh-num", style: t.kind === "in" ? { color: POSITIVE } : void 0, children: [
                    t.kind === "in" ? "+" : t.kind === "out" ? "\u2212" : "",
                    money(t.total, t.currency),
                    t.target_currency && /* @__PURE__ */ jsxs("div", { className: "wh-muted wh-small", children: [
                      "to ",
                      money(t.target_value, t.target_currency)
                    ] })
                  ] }),
                  /* @__PURE__ */ jsx("td", { className: "r wh-num wh-muted", children: money(t.total_reporting, rep) }),
                  /* @__PURE__ */ jsx("td", { className: "r wh-num wh-muted", children: t.fee ? money(t.fee, t.currency) : "\u2013" }),
                  /* @__PURE__ */ jsx("td", { children: t.kind === "in" ? /* @__PURE__ */ jsx("span", { className: "wh-muted wh-small", children: "n/a" }) : /* @__PURE__ */ jsxs(Fragment, { children: [
                    t.file_count > 0 ? /* @__PURE__ */ jsx("span", { className: "wh-mark", children: "File" }) : t.kind === "out" ? /* @__PURE__ */ jsx("span", { className: "wh-mark miss", children: "No invoice" }) : null,
                    t.note && /* @__PURE__ */ jsx("span", { className: "wh-mark", children: "Note" })
                  ] }) })
                ]
              },
              t.id
            )),
            !txLoading && !txError && showing.length === 0 && /* @__PURE__ */ jsx("tr", { children: /* @__PURE__ */ jsx("td", { colSpan: 7, className: "wh-muted", children: "Nothing matches. Clear the search, switch off a filter or widen the period." }) }),
            txError && /* @__PURE__ */ jsx("tr", { children: /* @__PURE__ */ jsxs("td", { colSpan: 7, style: { color: NEGATIVE }, children: [
              "Could not load transactions: ",
              txError
            ] }) })
          ] })
        ] }) }),
        /* @__PURE__ */ jsxs("div", { className: "wh-foot wh-small wh-muted", children: [
          /* @__PURE__ */ jsxs("span", { children: [
            txLoading ? "Loading\u2026" : `${showing.length} of ${page?.total ?? 0} transactions`,
            page && showing.length < page.total && !txLoading && /* @__PURE__ */ jsxs(Fragment, { children: [
              " \xB7 ",
              /* @__PURE__ */ jsxs("button", { type: "button", className: "wh-btn", onClick: () => load(showing.length), children: [
                "Show ",
                Math.min(PAGE, page.total - showing.length),
                " more"
              ] })
            ] })
          ] }),
          page && /* @__PURE__ */ jsxs("span", { children: [
            "Net of all ",
            page.total,
            ": ",
            /* @__PURE__ */ jsxs("span", { className: "wh-num", children: [
              page.net < 0 ? "\u2212" : "+",
              money(Math.abs(page.net), rep)
            ] }),
            " \xB7 ",
            "fees ",
            /* @__PURE__ */ jsx("span", { className: "wh-num", children: money(page.fees, rep) }),
            page.unconverted > 0 ? ` \xB7 ${page.unconverted} not converted (no rate)` : ""
          ] })
        ] })
      ] })
    ] }),
    selected && /* @__PURE__ */ jsxs("aside", { className: "wh-drawer", "aria-label": "Transaction details", children: [
      /* @__PURE__ */ jsx("button", { type: "button", className: "wh-btn", style: { float: "right" }, onClick: () => setSelected(null), children: "Close" }),
      /* @__PURE__ */ jsxs("div", { className: "wh-muted wh-small", children: [
        KIND_LABEL[selected.kind],
        " \xB7 ",
        shortDate(selected.line_date)
      ] }),
      /* @__PURE__ */ jsx("div", { style: { fontSize: 18, fontWeight: 600, marginTop: 2 }, children: selected.who ?? "\u2014" }),
      /* @__PURE__ */ jsx("div", { className: "wh-num", style: { fontSize: 22, marginTop: 6 }, children: money(selected.total, selected.currency) }),
      /* @__PURE__ */ jsxs("dl", { className: "wh-kv", children: [
        /* @__PURE__ */ jsx("dt", { children: selected.kind === "in" ? "You received" : selected.kind === "fx" ? "Left this balance" : "You sent" }),
        /* @__PURE__ */ jsx("dd", { className: "wh-num", children: money(selected.total, selected.currency) }),
        /* @__PURE__ */ jsx("dt", { children: "Wise's fee" }),
        /* @__PURE__ */ jsx("dd", { className: "wh-num", children: selected.fee ? `${money(selected.fee, selected.currency)}${selected.total ? ` (${(selected.fee / selected.total * 100).toFixed(2)}%)` : ""}` : "none" }),
        selected.kind !== "in" && Number(selected.fee) > 0 && selected.amount !== selected.total && /* @__PURE__ */ jsxs(Fragment, { children: [
          /* @__PURE__ */ jsx("dt", { children: selected.target_currency ? "Converted" : "After the fee" }),
          /* @__PURE__ */ jsx("dd", { className: "wh-num", children: money(selected.amount, selected.currency) })
        ] }),
        selected.target_currency && selected.exchange_rate && /* @__PURE__ */ jsxs(Fragment, { children: [
          /* @__PURE__ */ jsx("dt", { children: "Exchange rate" }),
          /* @__PURE__ */ jsxs("dd", { className: "wh-num", children: [
            "1 ",
            selected.currency,
            " = ",
            selected.exchange_rate,
            " ",
            selected.target_currency
          ] })
        ] }),
        selected.target_currency && /* @__PURE__ */ jsxs(Fragment, { children: [
          /* @__PURE__ */ jsx("dt", { children: selected.kind === "fx" ? "You got" : "They received" }),
          /* @__PURE__ */ jsx("dd", { className: "wh-num", children: money(selected.target_value, selected.target_currency) })
        ] }),
        selected.reference && /* @__PURE__ */ jsxs(Fragment, { children: [
          /* @__PURE__ */ jsx("dt", { children: "Reference" }),
          /* @__PURE__ */ jsx("dd", { children: selected.reference })
        ] }),
        selected.reference_number && /* @__PURE__ */ jsxs(Fragment, { children: [
          /* @__PURE__ */ jsx("dt", { children: "Wise number" }),
          /* @__PURE__ */ jsx("dd", { children: selected.reference_number })
        ] }),
        /* @__PURE__ */ jsxs("dt", { children: [
          "In ",
          rep
        ] }),
        /* @__PURE__ */ jsx("dd", { className: "wh-num", children: money(selected.total_reporting, rep) }),
        selected.running_balance !== null && /* @__PURE__ */ jsxs(Fragment, { children: [
          /* @__PURE__ */ jsx("dt", { children: "Balance afterwards" }),
          /* @__PURE__ */ jsx("dd", { className: "wh-num", children: money(selected.running_balance, selected.currency) })
        ] })
      ] }),
      /* @__PURE__ */ jsx("h3", { className: "wh-h", style: { marginTop: 14 }, children: "Note" }),
      /* @__PURE__ */ jsx("div", { className: "wh-box", children: selected.note ?? /* @__PURE__ */ jsx("span", { className: "wh-muted", children: "No note. Write one on the transaction in Wise and it appears here after the next sync." }) }),
      /* @__PURE__ */ jsx("h3", { className: "wh-h", style: { marginTop: 14 }, children: "Attachment" }),
      /* @__PURE__ */ jsxs("div", { className: "wh-box", children: [
        selected.file_count > 0 ? /* @__PURE__ */ jsxs("div", { children: [
          selected.file_count === 1 ? "1 file" : `${selected.file_count} files`,
          " attached in Wise"
        ] }) : /* @__PURE__ */ jsx("span", { className: "wh-muted", children: "Nothing attached in Wise." }),
        selected.wise_link && /* @__PURE__ */ jsx("div", { style: { marginTop: 8 }, children: /* @__PURE__ */ jsx("a", { href: selected.wise_link, target: "_blank", rel: "noopener noreferrer", style: { color: T.primary }, children: "Open this transaction in Wise" }) }),
        /* @__PURE__ */ jsx("div", { className: "wh-muted wh-small", style: { marginTop: 6 }, children: "Wise does not send the file itself, only that it exists." })
      ] }),
      /* @__PURE__ */ jsx("h3", { className: "wh-h", style: { marginTop: 14 }, children: "Same name, last 12 months" }),
      /* @__PURE__ */ jsx("div", { className: "wh-box wh-small", children: history === null ? /* @__PURE__ */ jsx("span", { className: "wh-muted", children: "Loading\u2026" }) : history.length === 0 ? /* @__PURE__ */ jsx("span", { className: "wh-muted", children: "Nothing else." }) : history.map((h) => /* @__PURE__ */ jsxs("div", { style: { display: "flex", justifyContent: "space-between", gap: 12 }, children: [
        /* @__PURE__ */ jsxs("span", { className: "wh-muted", children: [
          shortDate(h.line_date),
          " \xB7 ",
          h.reference ?? KIND_LABEL[h.kind]
        ] }),
        /* @__PURE__ */ jsxs("span", { className: "wh-num", children: [
          h.kind === "in" ? "+" : h.kind === "out" ? "\u2212" : "",
          money(h.total, h.currency)
        ] })
      ] }, h.id)) })
    ] })
  ] });
}
export {
  WiseHome as default
};
