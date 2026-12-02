/// <reference path="./nousviz_widget_types.d.ts" />
/**
 * WiseCashflow — money in vs money out per day, as a grouped inline-SVG bar
 * chart with a net line.
 *
 * Inline SVG rather than a chart library: the CSP-constrained widget runtime
 * and the "no extra runtime deps" rule in the SDK both point the same way,
 * and this shape is simple enough not to need one.
 *
 * Caveat rendered on the chart, not hidden in a doc: the activity feed mixes
 * currencies, so the bars are a count-weighted view of movement, not a
 * single-currency total. The label says so.
 *
 * Dashboard YAML usage:
 *
 *   - id: cashflow
 *     type: custom
 *     component: WiseCashflow
 *     config:
 *       endpoint: "/api/plugins/wise-analytics/cashflow?days=90"
 *       title: "Money in vs out — last 90 days"
 */

import { useEffect, useState } from "react";
import { fmt, T, panelStyle, POSITIVE, NEGATIVE } from "./_wise_shared";

interface Day {
  day: string;
  money_in: number | null;
  money_out: number | null;
  net: number | null;
  activity_count: number | null;
}

interface Config {
  endpoint?: string;
  title?: string;
}

const HEIGHT = 220;
const PAD_TOP = 16;
const PAD_BOTTOM = 28;
const PAD_LEFT = 8;

export default function WiseCashflow(props: CustomWidgetProps) {
  const config = (props.config ?? {}) as unknown as Config;
  const endpoint = config.endpoint ?? "/api/plugins/wise-analytics/cashflow?days=90";
  const title = config.title ?? "Money in vs out";

  const [days, setDays] = useState<Day[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [hover, setHover] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    window.NousViz.widgets
      .apiFetch(endpoint)
      .then((r) => (r.ok ? r.json() : null))
      .then((payload) => {
        if (cancelled) return;
        setDays(payload?.cashflow ?? []);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Could not load cashflow");
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [endpoint]);

  if (loading) return <div style={panelStyle}>Loading cashflow…</div>;

  if (error) {
    return (
      <div style={{ ...panelStyle, borderColor: NEGATIVE }}>
        <strong>Could not load cashflow.</strong>
        <div style={{ color: T.muted, fontSize: "0.85rem", marginTop: "0.25rem" }}>{error}</div>
      </div>
    );
  }

  const rows = days ?? [];

  if (rows.length === 0) {
    return (
      <div style={panelStyle}>
        <strong>{title}</strong>
        <div style={{ color: T.muted, fontSize: "0.85rem", marginTop: "0.5rem" }}>
          No completed transactions in this window yet. Run a sync, or widen the
          backfill window on the Settings tab.
        </div>
      </div>
    );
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

  return (
    <div style={panelStyle}>
      <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem" }}>
        <strong>{title}</strong>
        <div style={{ display: "flex", gap: "1rem", fontSize: "0.8rem" }}>
          <span style={{ color: POSITIVE }}>▲ In {fmt(totalIn)}</span>
          <span style={{ color: NEGATIVE }}>▼ Out {fmt(totalOut)}</span>
        </div>
      </div>

      <div style={{ color: T.muted, fontSize: "0.75rem", marginTop: "0.15rem" }}>
        Mixed currencies — movement across all balances, not a single-currency total.
      </div>

      {/* Wide content scrolls inside its own container rather than the page. */}
      <div style={{ overflowX: "auto", marginTop: "0.75rem" }}>
        <svg
          viewBox={`0 0 100 ${HEIGHT}`}
          preserveAspectRatio="none"
          role="img"
          aria-label={`Cashflow: ${fmt(totalIn)} in, ${fmt(totalOut)} out across ${rows.length} days`}
          style={{ width: "100%", minWidth: `${Math.max(rows.length * 8, 320)}px`, height: HEIGHT }}
        >
          {/* Baseline */}
          <line
            x1={0}
            y1={PAD_TOP + plotHeight}
            x2={100}
            y2={PAD_TOP + plotHeight}
            stroke={T.border}
            strokeWidth={0.3}
          />

          {rows.map((day, index) => {
            const slotX = index * slotWidth + PAD_LEFT / rows.length;
            const inHeight = ((day.money_in ?? 0) / maxValue) * plotHeight;
            const outHeight = ((day.money_out ?? 0) / maxValue) * plotHeight;
            const isHovered = hover === index;

            return (
              <g
                key={day.day}
                onMouseEnter={() => setHover(index)}
                onMouseLeave={() => setHover(null)}
              >
                {/* Invisible hit area so thin bars are still hoverable. */}
                <rect
                  x={slotX}
                  y={PAD_TOP}
                  width={slotWidth}
                  height={plotHeight}
                  fill={isHovered ? T.accent : "transparent"}
                  opacity={isHovered ? 0.25 : 0}
                />
                <rect
                  x={slotX + slotWidth * 0.12}
                  y={PAD_TOP + plotHeight - inHeight}
                  width={barWidth}
                  height={Math.max(inHeight, 0)}
                  fill={POSITIVE}
                  rx={0.2}
                />
                <rect
                  x={slotX + slotWidth * 0.52}
                  y={PAD_TOP + plotHeight - outHeight}
                  width={barWidth}
                  height={Math.max(outHeight, 0)}
                  fill={NEGATIVE}
                  rx={0.2}
                />
              </g>
            );
          })}
        </svg>
      </div>

      {/* Readout rather than a floating tooltip — survives scroll containers. */}
      <div
        style={{
          marginTop: "0.5rem",
          fontSize: "0.8rem",
          color: T.muted,
          minHeight: "1.2rem",
          fontVariantNumeric: "tabular-nums",
        }}
      >
        {hover !== null && rows[hover] ? (
          <>
            <span style={{ color: T.foreground }}>{rows[hover].day}</span>
            {" · in "}
            <span style={{ color: POSITIVE }}>{fmt(rows[hover].money_in)}</span>
            {" · out "}
            <span style={{ color: NEGATIVE }}>{fmt(rows[hover].money_out)}</span>
            {" · net "}
            <span style={{ color: (rows[hover].net ?? 0) >= 0 ? POSITIVE : NEGATIVE }}>
              {fmt(rows[hover].net)}
            </span>
            {` · ${fmt(rows[hover].activity_count)} transactions`}
          </>
        ) : (
          "Hover a day for the breakdown."
        )}
      </div>
    </div>
  );
}
