/// <reference path="./nousviz_widget_types.d.ts" />
/**
 * WiseHome — the Home tab (v0.3.0): where the money is and what moved.
 *
 * One widget, five parts, top to bottom: the total and the last 30 days,
 * a card per balance, 12 months of money in and out, what needs attention
 * (each item filters the list below), and the transaction list with a
 * detail panel.
 *
 * Data: GET /home once, GET /transactions on every filter change. Both are
 * built on balance-statement lines, one row per payment (see
 * src/wise_analytics_home.py). Amounts in other currencies are converted
 * server-side with the latest synced rate; the header says so.
 *
 * Dashboard YAML usage:
 *
 *   - id: home
 *     type: custom
 *     component: WiseHome
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { T, POSITIVE, NEGATIVE, panelStyle } from "./_wise_shared";

const WARN = "hsl(38 80% 48%)";
const SOFT = "hsl(var(--primary) / 0.14)";
const FILL = "hsl(var(--muted-foreground) / 0.12)";

interface TrendPoint { day: string; value: number }
interface Balance {
  balance_id: number; currency: string; name: string | null; amount: number | null;
  rate: number | null; reporting_value: number | null; share: number | null;
  trend: TrendPoint[]; last_date: string | null; last_kind: string | null;
  last_who: string | null; idle_days: number | null; has_lines: boolean;
}
interface HomeData {
  reporting_currency: string; total: number; total_30d_ago: number | null; unconverted: string[];
  balances: Balance[];
  last_30_days: Record<string, number | null>;
  flow: { month: string; money_in: number; money_out: number }[];
  attention: { no_file: number; no_note: number; payments_12m: number; idle_days: number;
    idle: { currency: string; amount: number; days: number | null }[]; fx_cost_pct: number | null };
  payees: { who: string; total: number; payments: number }[];
  movements: number; statements_available: boolean; blocked_reason: string | null;
  last_sync_at: string | null; privacy: boolean;
}
interface Tx {
  id: number; reference_number: string | null; currency: string; line_date: string | null;
  kind: "in" | "out" | "fx"; amount: number | null; fee: number | null; total: number | null;
  running_balance: number | null; exchange_rate: number | null; who: string | null;
  reference: string | null; description: string | null; target_currency: string | null;
  target_value: number | null; note: string | null; file_count: number; wise_link: string | null;
  total_reporting: number | null;
}
interface TxPage { rows: Tx[]; total: number; net: number; fees: number; unconverted: number }
type Kind = "all" | "in" | "out" | "fx";
type Flag = "file" | "note" | "nofile" | "nonote";

const PAGE = 50;
type ExportWhat = "transactions" | "lines";
const PERIOD_LABEL: Record<number, string> = { 30: "last 30 days", 90: "last 90 days", 365: "last 12 months", 0: "all time" };
const KIND_LABEL: Record<Tx["kind"], string> = { in: "Received", out: "Sent", fx: "Converted" };
const KIND_COLOR: Record<Tx["kind"], string> = { in: POSITIVE, out: NEGATIVE, fx: T.primary };
const FLAG_LABEL: Record<Flag, string> = {
  file: "Has attachment", note: "Has note", nofile: "Missing invoice", nonote: "Missing note",
};

function money(value: number | null | undefined, currency: string, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  const n = Number(value);
  try {
    return new Intl.NumberFormat(undefined, {
      // "symbol", not "narrowSymbol": a Canadian and a US dollar must not look alike.
      style: "currency", currency, currencyDisplay: "symbol",
      minimumFractionDigits: digits, maximumFractionDigits: digits,
    }).format(n);
  } catch {
    return `${n.toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits })} ${currency}`;
  }
}

function shortDate(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  const sameYear = d.getFullYear() === new Date().getFullYear();
  return d.toLocaleDateString(undefined, sameYear ? { month: "short", day: "numeric" } : { month: "short", day: "numeric", year: "numeric" });
}

function ago(iso: string | null): string {
  if (!iso) return "never";
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (mins < 60) return `${mins} min ago`;
  if (mins < 48 * 60) return `${Math.round(mins / 60)} h ago`;
  return `${Math.round(mins / 1440)} days ago`;
}

/** Step line of a balance over the last 90 days, ending at today's amount. */
function Trend({ points, now, color }: { points: TrendPoint[]; now: number | null; color: string }) {
  const w = 200, h = 36, end = Date.now(), start = end - 90 * 86400000;
  const series = points.map((p) => ({ t: Math.max(start, new Date(p.day).getTime()), v: p.value }));
  if (now !== null) series.push({ t: end, v: now });
  if (series.length < 2) {
    return (
      <svg viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" className="wh-spark" aria-hidden="true">
        <line x1="0" x2={w} y1={h / 2} y2={h / 2} stroke={T.border} strokeWidth="1.5" strokeDasharray="4 4" vectorEffect="non-scaling-stroke" />
      </svg>
    );
  }
  const lo = Math.min(...series.map((s) => s.v)), hi = Math.max(...series.map((s) => s.v)), span = hi - lo || 1;
  const x = (t: number) => ((t - start) / (end - start)) * w;
  const y = (v: number) => h - 4 - ((v - lo) / span) * (h - 10);
  let d = `M${x(series[0].t).toFixed(1)} ${y(series[0].v).toFixed(1)}`;
  for (let i = 1; i < series.length; i++) d += ` H${x(series[i].t).toFixed(1)} V${y(series[i].v).toFixed(1)}`;
  const last = series[series.length - 1];
  return (
    <svg viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" className="wh-spark" aria-hidden="true">
      <path d={`${d} V${h} H${x(series[0].t).toFixed(1)} Z`} fill={color} opacity="0.12" />
      <path d={d} fill="none" stroke={color} strokeWidth="1.6" vectorEffect="non-scaling-stroke" />
      <circle cx={x(last.t) - 2} cy={y(last.v)} r="2.6" fill={color} />
    </svg>
  );
}

/** Money in (up) and out (down) per month, with the net as a line. */
function Flow({ flow, currency }: { flow: HomeData["flow"]; currency: string }) {
  const months: { key: string; label: string; i: number; o: number }[] = [];
  const by = new Map(flow.map((f) => [f.month, f]));
  const now = new Date();
  for (let k = 11; k >= 0; k--) {
    const d = new Date(now.getFullYear(), now.getMonth() - k, 1);
    const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
    const f = by.get(key);
    months.push({ key, label: d.toLocaleDateString(undefined, { month: "short" }), i: Number(f?.money_in ?? 0), o: Number(f?.money_out ?? 0) });
  }
  const max = Math.max(1, ...months.map((m) => Math.max(m.i, m.o)));
  const w = 720, h = 300, mid = 150, step = w / 12, bw = 24, sc = 120 / max;
  const net = months.map((m, i) => `${i ? "L" : "M"}${(i * step + step / 2).toFixed(1)} ${(mid - (m.i - m.o) * sc).toFixed(1)}`).join(" ");
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="wh-flow" role="img" aria-label={`Money in and out by month, in ${currency}`}>
      <line x1="0" x2={w} y1={mid} y2={mid} stroke={T.border} />
      <text x="0" y={mid - 124} fontSize="10" fill={T.muted}>{money(max, currency, 0)} in</text>
      <text x="0" y={mid + 132} fontSize="10" fill={T.muted}>{money(max, currency, 0)} out</text>
      {months.map((m, i) => {
        const cx = i * step + step / 2;
        return (
          <g key={m.key}>
            <title>{`${m.label}: in ${money(m.i, currency, 0)}, out ${money(m.o, currency, 0)}, net ${money(m.i - m.o, currency, 0)}`}</title>
            <rect x={cx - step / 2} y="0" width={step} height={h} fill="transparent" />
            <rect x={cx - bw / 2} y={mid - m.i * sc} width={bw} height={m.i * sc} rx="2" fill={POSITIVE} opacity="0.85" />
            <rect x={cx - bw / 2} y={mid} width={bw} height={m.o * sc} rx="2" fill={NEGATIVE} opacity="0.85" />
            <text x={cx} y={h - 6} textAnchor="middle" fontSize="11" fill={T.muted}>{m.label}</text>
          </g>
        );
      })}
      <path d={net} fill="none" stroke={T.primary} strokeWidth="2" />
      {months.map((m, i) => (
        <circle key={m.key} cx={i * step + step / 2} cy={mid - (m.i - m.o) * sc} r={i === 11 ? 4 : 2.5} fill={T.primary} />
      ))}
    </svg>
  );
}

const CSS = `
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

export default function WiseHome(props: CustomWidgetProps) {
  const base = `/api/plugins/${props.pluginId || "wise-analytics"}`;

  // Every hook is declared before any early return (React #310 otherwise).
  const [home, setHome] = useState<HomeData | null>(null);
  const [homeError, setHomeError] = useState<string | null>(null);
  const [page, setPage] = useState<TxPage | null>(null);
  const [txError, setTxError] = useState<string | null>(null);
  const [txLoading, setTxLoading] = useState(true);
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [kind, setKind] = useState<Kind>("all");
  const [days, setDays] = useState(90);
  const [currency, setCurrency] = useState<string | null>(null);
  const [flags, setFlags] = useState<Flag[]>([]);
  const [selected, setSelected] = useState<Tx | null>(null);
  const [history, setHistory] = useState<Tx[] | null>(null);
  const [exportOpen, setExportOpen] = useState(false);
  const [exporting, setExporting] = useState<ExportWhat | null>(null);
  const [exportNote, setExportNote] = useState<{ ok: boolean; text: string } | null>(null);
  const listRef = useRef<HTMLElement | null>(null);
  const seq = useRef(0);
  // Bumped after privacy mode is switched: both fetches run again, so nothing
  // from the other mode stays on screen.
  const [epoch, setEpoch] = useState(0);
  const [switching, setSwitching] = useState(false);
  const [switchError, setSwitchError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    window.NousViz.widgets.apiFetch(`${base}/home`)
      .then(async (r) => {
        if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? `HTTP ${r.status}`);
        return r.json();
      })
      .then((data: HomeData) => { if (!cancelled) setHome(data); })
      .catch((e: unknown) => { if (!cancelled) setHomeError(e instanceof Error ? e.message : "Could not load"); });
    return () => { cancelled = true; };
  }, [base, epoch]);

  useEffect(() => {
    const id = setTimeout(() => setQ(text.trim()), 300);
    return () => clearTimeout(id);
  }, [text]);

  const load = useCallback((offset: number) => {
    const mine = ++seq.current;
    const p = new URLSearchParams({ days: String(days), limit: String(PAGE), offset: String(offset) });
    if (q) p.set("q", q);
    if (kind !== "all") p.set("kind", kind);
    if (currency) p.set("currency", currency);
    if (flags.length) p.set("flags", flags.join(","));
    setTxLoading(true);
    window.NousViz.widgets.apiFetch(`${base}/transactions?${p.toString()}`)
      .then(async (r) => {
        if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? `HTTP ${r.status}`);
        return r.json();
      })
      .then((data: TxPage) => {
        if (mine !== seq.current) return;      // a newer request has been sent
        setPage((prev) => (offset && prev ? { ...data, rows: [...prev.rows, ...data.rows] } : data));
        setTxError(null);
        setTxLoading(false);
      })
      .catch((e: unknown) => {
        if (mine !== seq.current) return;
        setTxError(e instanceof Error ? e.message : "Could not load transactions");
        setTxLoading(false);
      });
  }, [base, q, kind, days, currency, flags, epoch]);

  useEffect(() => { load(0); }, [load]);

  // One CSV file. "transactions" takes every filter on screen; "lines" is
  // every balance line for the period (and the currency chip, if one is on).
  // The server builds both from the same rows as this page, so the file
  // follows privacy mode and holds exactly what the list counts.
  const download = useCallback(async (what: ExportWhat) => {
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
      const a = document.createElement("a");
      a.href = url;
      a.download = name;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
      const count = Number.isFinite(rows) ? `${rows.toLocaleString()} ${rows === 1 ? "row" : "rows"}` : "file";
      setExportNote(cut
        ? { ok: false, text: `Saved ${name}: the first ${count} only. Narrow the period to get the rest.` }
        : { ok: true, text: `Saved ${name} (${count}).` });
    } catch (e: unknown) {
      setExportNote({ ok: false, text: `Could not export: ${e instanceof Error ? e.message : "unknown error"}` });
    } finally {
      setExporting(null);
    }
  }, [base, q, kind, days, currency, flags]);

  const switchPrivacy = useCallback((on: boolean) => {
    setSwitching(true);
    setSwitchError(null);
    window.NousViz.widgets.apiFetch(`${base}/privacy`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ on }),
    })
      .then(async (r) => {
        if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? `HTTP ${r.status}`);
        // Clear what the other mode loaded before asking again: a real name
        // must not sit on screen while the masked rows are on their way.
        setHome(null); setSelected(null); setHistory(null); setPage(null); setText(""); setQ("");
        setEpoch((n) => n + 1);
      })
      .catch((e: unknown) => setSwitchError(e instanceof Error ? e.message : "Could not switch privacy mode"))
      .finally(() => setSwitching(false));
  }, [base]);

  useEffect(() => {
    setHistory(null);
    if (!selected?.who) return;
    let cancelled = false;
    const p = new URLSearchParams({ who: selected.who, days: "365", limit: "20" });
    window.NousViz.widgets.apiFetch(`${base}/transactions?${p.toString()}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data: TxPage | null) => { if (!cancelled) setHistory(data?.rows ?? []); })
      .catch(() => { if (!cancelled) setHistory([]); });
    return () => { cancelled = true; };
  }, [base, selected]);

  useEffect(() => {
    if (!selected) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setSelected(null); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [selected]);

  if (homeError) {
    return (
      <div style={{ ...panelStyle, borderColor: NEGATIVE }}>
        <strong>Could not load the Wise home page.</strong>
        <div style={{ color: T.muted, fontSize: "0.85rem", marginTop: "0.25rem" }}>{homeError}</div>
      </div>
    );
  }
  if (!home) return <div style={panelStyle}>Loading…</div>;

  const rep = home.reporting_currency;
  const m = home.last_30_days;
  const change = home.total_30d_ago === null ? null : home.total - home.total_30d_ago;
  const moved = Number(m.out_30 ?? 0) + Number(m.fx_30 ?? 0);
  const a = home.attention;
  const currencies = home.balances.map((b) => b.currency).filter((c, i, all) => all.indexOf(c) === i);
  const showing = page?.rows ?? [];

  const focusList = (next: { kind?: Kind; days?: number; currency?: string | null; flags?: Flag[] }) => {
    setText(""); setQ("");
    setKind(next.kind ?? "all"); setDays(next.days ?? 365);
    setCurrency(next.currency ?? null); setFlags(next.flags ?? []);
    listRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  const toggleFlag = (f: Flag) => setFlags((cur) => (cur.includes(f) ? cur.filter((x) => x !== f) : [...cur, f]));
  const tile = (label: string, value: number | null, sub: string, color?: string) => (
    <div style={panelStyle}>
      <div className="wh-muted wh-small">{label}</div>
      <div className="wh-tile-v wh-num" style={color ? { color } : undefined}>{money(value, rep, 0)}</div>
      <div className="wh-muted wh-small">{sub}</div>
    </div>
  );
  const plural = (n: number | null, one: string, many: string) => `${n ?? 0} ${Number(n) === 1 ? one : many}`;

  return (
    <div className="wh">
      <style>{CSS}</style>

      <div className="wh-head">
        <span className="wh-muted wh-small">
          Totals in {rep}, converted at the latest synced rate. Last sync {ago(home.last_sync_at)}.
        </span>
        <button
          type="button" className="wh-chip" role="switch" aria-checked={home.privacy} aria-pressed={home.privacy}
          disabled={switching} onClick={() => switchPrivacy(!home.privacy)}
          title="Show names as contacts and hide references and notes, for presenting"
        >
          Privacy mode: {switching ? "switching…" : home.privacy ? "on" : "off"}
        </button>
        {home.unconverted.length > 0 && (
          <span className="wh-small" style={{ color: WARN }}>
            Not in the total, no rate synced: {home.unconverted.join(", ")}
          </span>
        )}
      </div>

      {switchError && <div className="wh-small" style={{ color: NEGATIVE }}>Could not switch privacy mode: {switchError}</div>}
      {home.privacy && (
        <div style={panelStyle} className="wh-notice" role="status">
          <strong>Privacy mode is on.</strong>{" "}
          <span className="wh-muted">
            Names show as contacts; references, notes and Wise numbers are hidden. Amounts, dates and currencies are real.
          </span>
        </div>
      )}

      <section className="wh-summary" aria-label="Summary">
        <div style={panelStyle}>
          <div className="wh-muted wh-small">Total across all balances</div>
          <div className="wh-big wh-num">{money(home.total, rep)}</div>
          {change === null ? (
            <div className="wh-muted wh-small">No 30-day comparison yet: the history is shorter than that.</div>
          ) : (
            <div className="wh-small">
              <span className="wh-num" style={{ color: change >= 0 ? POSITIVE : NEGATIVE }}>
                {change >= 0 ? "+" : "−"}{money(Math.abs(change), rep, 0)}
                {home.total_30d_ago ? ` (${((change / home.total_30d_ago) * 100).toFixed(1)}%)` : ""}
              </span>{" "}
              <span className="wh-muted">against 30 days ago, at today's rates</span>
            </div>
          )}
        </div>
        {tile("Money in, 30 days", m.in_30, plural(m.in_count, "receipt", "receipts"), POSITIVE)}
        {tile("Money out, 30 days", m.out_30, `${plural(m.out_count, "payment", "payments")} to ${plural(m.out_people, "recipient", "recipients")}`, NEGATIVE)}
        {tile("Converted, 30 days", m.fx_30, plural(m.fx_count, "conversion", "conversions"))}
        {tile("Fees, 30 days", m.fees_30, moved > 0 ? `${((Number(m.fees_30 ?? 0) / moved) * 100).toFixed(2)}% of money moved` : "nothing moved")}
      </section>

      <section aria-label="Balances">
        <div className="wh-head" style={{ marginBottom: 10 }}>
          <h3 className="wh-h">Balances</h3>
          <span className="wh-muted wh-small">Line: the last 90 days. Bar: share of the total.</span>
        </div>
        <div className="wh-balances">
          {home.balances.map((b) => (
            <div key={b.balance_id} style={panelStyle}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
                <span style={{ fontWeight: 600, letterSpacing: "0.04em" }}>{b.currency}{b.name ? ` · ${b.name}` : ""}</span>
                <span className="wh-muted wh-small wh-num">{b.share === null ? "" : `${(b.share * 100).toFixed(0)}%`}</span>
              </div>
              <div className="wh-num" style={{ fontSize: 19, marginTop: 6 }}>{money(b.amount, b.currency)}</div>
              <div className="wh-muted wh-small wh-num">
                {b.currency === rep ? " " : b.reporting_value === null ? "no rate synced" : `about ${money(b.reporting_value, rep, 0)}`}
              </div>
              <Trend points={b.trend} now={b.amount} color={T.primary} />
              <div className="wh-share"><i style={{ width: `${((b.share ?? 0) * 100).toFixed(1)}%` }} /></div>
              <div className="wh-muted wh-small" style={{ marginTop: 8 }}>
                {b.last_date
                  ? `${b.last_kind === "in" ? "Received from" : b.last_kind === "out" ? "Sent to" : "Converted,"} ${b.last_kind === "fx" ? "" : `${b.last_who ?? "unknown"}, `}${shortDate(b.last_date)}`
                  : "No movement in the synced history"}
              </div>
            </div>
          ))}
        </div>
      </section>

      {home.movements === 0 ? (
        <div style={panelStyle} className="wh-notice">
          <strong>{home.statements_available ? "No transactions synced yet." : "Wise does not provide statements for this account."}</strong>
          <div className="wh-muted wh-small" style={{ marginTop: 4 }}>
            {home.statements_available
              ? "Run a sync from the Settings tab. Transactions, money in and out, and paperwork checks appear here afterwards."
              : `${home.blocked_reason ?? "Statements need strong customer authentication outside the US, CA, AU, NZ, SG and MY."} Balances above still update on every sync.`}
          </div>
        </div>
      ) : (
        <>
          <section className="wh-two">
            <div style={panelStyle}>
              <div className="wh-head">
                <h3 className="wh-h">Money in and out, last 12 months</h3>
                <span className="wh-muted wh-small">in {rep}; conversions left out</span>
              </div>
              <Flow flow={home.flow} currency={rep} />
              <div className="wh-legend wh-small wh-muted">
                <span><i style={{ background: POSITIVE }} />In</span>
                <span><i style={{ background: NEGATIVE }} />Out</span>
                <span><i style={{ background: T.primary }} />Net</span>
              </div>
            </div>
            <div style={panelStyle}>
              <h3 className="wh-h">Needs attention</h3>
              <div className="wh-attn">
                {a.no_file > 0 && (
                  <button type="button" onClick={() => focusList({ kind: "out", flags: ["nofile"] })}>
                    <span><b>{a.no_file} of {a.payments_12m} payments</b> have no invoice attached</span>
                    <span className="wh-muted wh-small">Show</span>
                  </button>
                )}
                {a.no_note > 0 && (
                  <button type="button" onClick={() => focusList({ kind: "out", flags: ["nonote"] })}>
                    <span><b>{a.no_note} of {a.payments_12m} payments</b> have no note</span>
                    <span className="wh-muted wh-small">Show</span>
                  </button>
                )}
                {a.idle.map((i) => (
                  <button type="button" key={i.currency} onClick={() => focusList({ currency: i.currency, days: 0 })}>
                    <span><b>{money(i.amount, i.currency)}</b> {i.days === null ? "has not moved in the synced history" : `has not moved for ${i.days} days`}</span>
                    <span className="wh-muted wh-small">Show</span>
                  </button>
                ))}
                {a.fx_cost_pct !== null && (
                  <button type="button" className="ok" onClick={() => focusList({ kind: "fx", days: 90 })}>
                    <span>Conversions cost <b>{a.fx_cost_pct.toFixed(2)}%</b> in fees, last 90 days</span>
                    <span className="wh-muted wh-small">Show</span>
                  </button>
                )}
                {a.no_file === 0 && a.no_note === 0 && a.idle.length === 0 && a.fx_cost_pct === null && (
                  <div className="wh-muted wh-small">Nothing needs attention.</div>
                )}
              </div>
              {home.payees.length > 0 && (
                <>
                  <h3 className="wh-h" style={{ marginTop: 18 }}>Where the money goes, 12 months</h3>
                  <div className="wh-bars">
                    {home.payees.map((p) => (
                      <div className="row" key={p.who}>
                        <span>{p.who}</span>
                        <span className="wh-num">{money(p.total, rep, 0)}</span>
                        <div className="t"><i style={{ width: `${((p.total / (home.payees[0].total || 1)) * 100).toFixed(0)}%` }} /></div>
                      </div>
                    ))}
                  </div>
                </>
              )}
            </div>
          </section>

          <section style={panelStyle} ref={listRef}>
            <div className="wh-head">
              <h3 className="wh-h">Transactions</h3>
              <div className="wh-headtools">
                <div className="wh-seg" role="group" aria-label="Period">
                  {([[30, "30 days"], [90, "90 days"], [365, "12 months"], [0, "All"]] as [number, string][]).map(([v, label]) => (
                    <button type="button" key={v} aria-pressed={days === v} onClick={() => setDays(v)}>{label}</button>
                  ))}
                </div>
                <button type="button" className="wh-chip" aria-expanded={exportOpen} aria-controls="wh-export-menu" onClick={() => setExportOpen((o) => !o)}>
                  Export CSV
                </button>
              </div>
            </div>
            {exportOpen && (
              <div className="wh-menu" id="wh-export-menu" role="group" aria-label="Export CSV">
                {([
                  ["transactions", "These transactions", `${page ? page.total.toLocaleString() : "…"}, exactly what the filters below show`],
                  ["lines", "Every balance line", `${PERIOD_LABEL[days] ?? "this period"}${currency ? `, ${currency}` : ""}: fees and both sides of each conversion, for reconciling`],
                ] as [ExportWhat, string, string][]).map(([what, label, hint]) => (
                  <button type="button" key={what} disabled={exporting !== null} onClick={() => download(what)}>
                    <span>{exporting === what ? "Preparing…" : label}</span>
                    <span className="wh-muted wh-small">{hint}</span>
                  </button>
                ))}
                {home.privacy && (
                  <div className="wh-menu-note wh-small wh-muted">Privacy mode is on: a file holds the same aliases as this page, and "Hidden" for references and notes.</div>
                )}
                {exportNote && (
                  <div className="wh-menu-note wh-small" role="status" style={{ color: exportNote.ok ? T.muted : WARN }}>{exportNote.text}</div>
                )}
              </div>
            )}
            <div className="wh-tools">
              <input
                className="wh-search" type="search" value={text} onChange={(e) => setText(e.target.value)}
                placeholder="Search name, reference, note, amount or currency" aria-label="Search transactions"
              />
              <div className="wh-seg" role="group" aria-label="Direction">
                {([["all", "All"], ["in", "In"], ["out", "Out"], ["fx", "Conversions"]] as [Kind, string][]).map(([v, label]) => (
                  <button type="button" key={v} aria-pressed={kind === v} onClick={() => setKind(v)}>{label}</button>
                ))}
              </div>
            </div>
            <div className="wh-chips" role="group" aria-label="Filters">
              {currencies.map((c) => (
                <button type="button" className="wh-chip" key={c} aria-pressed={currency === c} onClick={() => setCurrency(currency === c ? null : c)}>{c}</button>
              ))}
              {(Object.keys(FLAG_LABEL) as Flag[]).map((f) => (
                <button type="button" className="wh-chip" key={f} aria-pressed={flags.includes(f)} onClick={() => toggleFlag(f)}>{FLAG_LABEL[f]}</button>
              ))}
            </div>
            <div className="wh-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Date</th><th>Who and what</th><th>Type</th><th className="r">Amount</th>
                    <th className="r">In {rep}</th><th className="r">Fee</th><th>Paperwork</th>
                  </tr>
                </thead>
                <tbody>
                  {showing.map((t) => (
                    <tr
                      key={t.id} tabIndex={0} className={`pick${selected?.id === t.id ? " sel" : ""}`}
                      onClick={() => setSelected(t)} onKeyDown={(e) => { if (e.key === "Enter") setSelected(t); }}
                    >
                      <td className="wh-num wh-muted" style={{ whiteSpace: "nowrap" }}>{shortDate(t.line_date)}</td>
                      <td>
                        <div>{t.who ?? "—"}</div>
                        <div className="wh-muted wh-small">{[t.reference, t.note].filter(Boolean).join(" · ")}</div>
                      </td>
                      <td><span className="wh-pill" style={{ color: KIND_COLOR[t.kind] }}>{KIND_LABEL[t.kind]}</span></td>
                      <td className="r wh-num" style={t.kind === "in" ? { color: POSITIVE } : undefined}>
                        {t.kind === "in" ? "+" : t.kind === "out" ? "−" : ""}{money(t.total, t.currency)}
                        {t.target_currency && <div className="wh-muted wh-small">to {money(t.target_value, t.target_currency)}</div>}
                      </td>
                      <td className="r wh-num wh-muted">{money(t.total_reporting, rep)}</td>
                      <td className="r wh-num wh-muted">{t.fee ? money(t.fee, t.currency) : "–"}</td>
                      <td>
                        {t.kind === "in" ? <span className="wh-muted wh-small">n/a</span> : (
                          <>
                            {t.file_count > 0 ? <span className="wh-mark">File</span> : t.kind === "out" ? <span className="wh-mark miss">No invoice</span> : null}
                            {t.note && <span className="wh-mark">Note</span>}
                          </>
                        )}
                      </td>
                    </tr>
                  ))}
                  {!txLoading && !txError && showing.length === 0 && (
                    <tr><td colSpan={7} className="wh-muted">Nothing matches. Clear the search, switch off a filter or widen the period.</td></tr>
                  )}
                  {txError && <tr><td colSpan={7} style={{ color: NEGATIVE }}>Could not load transactions: {txError}</td></tr>}
                </tbody>
              </table>
            </div>
            <div className="wh-foot wh-small wh-muted">
              <span>
                {txLoading ? "Loading…" : `${showing.length} of ${page?.total ?? 0} transactions`}
                {page && showing.length < page.total && !txLoading && (
                  <> · <button type="button" className="wh-btn" onClick={() => load(showing.length)}>Show {Math.min(PAGE, page.total - showing.length)} more</button></>
                )}
              </span>
              {page && (
                <span>
                  Net of all {page.total}: <span className="wh-num">{page.net < 0 ? "−" : "+"}{money(Math.abs(page.net), rep)}</span>
                  {" · "}fees <span className="wh-num">{money(page.fees, rep)}</span>
                  {page.unconverted > 0 ? ` · ${page.unconverted} not converted (no rate)` : ""}
                </span>
              )}
            </div>
          </section>
        </>
      )}

      {selected && (
        <aside className="wh-drawer" aria-label="Transaction details">
          <button type="button" className="wh-btn" style={{ float: "right" }} onClick={() => setSelected(null)}>Close</button>
          <div className="wh-muted wh-small">{KIND_LABEL[selected.kind]} · {shortDate(selected.line_date)}</div>
          <div style={{ fontSize: 18, fontWeight: 600, marginTop: 2 }}>{selected.who ?? "—"}</div>
          <div className="wh-num" style={{ fontSize: 22, marginTop: 6 }}>{money(selected.total, selected.currency)}</div>
          <dl className="wh-kv">
            <dt>{selected.kind === "in" ? "You received" : selected.kind === "fx" ? "Left this balance" : "You sent"}</dt>
            <dd className="wh-num">{money(selected.total, selected.currency)}</dd>
            <dt>Wise's fee</dt>
            <dd className="wh-num">
              {selected.fee ? `${money(selected.fee, selected.currency)}${selected.total ? ` (${((selected.fee / selected.total) * 100).toFixed(2)}%)` : ""}` : "none"}
            </dd>
            {selected.kind !== "in" && Number(selected.fee) > 0 && selected.amount !== selected.total && (
              <><dt>{selected.target_currency ? "Converted" : "After the fee"}</dt><dd className="wh-num">{money(selected.amount, selected.currency)}</dd></>
            )}
            {selected.target_currency && selected.exchange_rate && (
              <><dt>Exchange rate</dt><dd className="wh-num">1 {selected.currency} = {selected.exchange_rate} {selected.target_currency}</dd></>
            )}
            {selected.target_currency && (
              <><dt>{selected.kind === "fx" ? "You got" : "They received"}</dt><dd className="wh-num">{money(selected.target_value, selected.target_currency)}</dd></>
            )}
            {selected.reference && <><dt>Reference</dt><dd>{selected.reference}</dd></>}
            {selected.reference_number && <><dt>Wise number</dt><dd>{selected.reference_number}</dd></>}
            <dt>In {rep}</dt><dd className="wh-num">{money(selected.total_reporting, rep)}</dd>
            {selected.running_balance !== null && (
              <><dt>Balance afterwards</dt><dd className="wh-num">{money(selected.running_balance, selected.currency)}</dd></>
            )}
          </dl>
          <h3 className="wh-h" style={{ marginTop: 14 }}>Note</h3>
          <div className="wh-box">
            {selected.note ?? <span className="wh-muted">No note. Write one on the transaction in Wise and it appears here after the next sync.</span>}
          </div>
          <h3 className="wh-h" style={{ marginTop: 14 }}>Attachment</h3>
          <div className="wh-box">
            {selected.file_count > 0
              ? <div>{selected.file_count === 1 ? "1 file" : `${selected.file_count} files`} attached in Wise</div>
              : <span className="wh-muted">Nothing attached in Wise.</span>}
            {selected.wise_link && (
              <div style={{ marginTop: 8 }}>
                <a href={selected.wise_link} target="_blank" rel="noopener noreferrer" style={{ color: T.primary }}>Open this transaction in Wise</a>
              </div>
            )}
            <div className="wh-muted wh-small" style={{ marginTop: 6 }}>Wise does not send the file itself, only that it exists.</div>
          </div>
          <h3 className="wh-h" style={{ marginTop: 14 }}>Same name, last 12 months</h3>
          <div className="wh-box wh-small">
            {history === null ? <span className="wh-muted">Loading…</span> : history.length === 0 ? <span className="wh-muted">Nothing else.</span> : history.map((h) => (
              <div key={h.id} style={{ display: "flex", justifyContent: "space-between", gap: 12 }}>
                <span className="wh-muted">{shortDate(h.line_date)} · {h.reference ?? KIND_LABEL[h.kind]}</span>
                <span className="wh-num">{h.kind === "in" ? "+" : h.kind === "out" ? "−" : ""}{money(h.total, h.currency)}</span>
              </div>
            ))}
          </div>
        </aside>
      )}
    </div>
  );
}
