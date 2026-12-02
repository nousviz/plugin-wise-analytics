/// <reference path="./nousviz_widget_types.d.ts" />
/**
 * WiseFxExposure — how holdings split across currencies, converted to the
 * reporting currency.
 *
 * A horizontal bar list rather than a donut: with 5-15 currencies at wildly
 * different magnitudes, a donut becomes unreadable slivers, and bars let the
 * currency code, converted value and share all sit on one legible row.
 *
 * Currencies with no synced rate are shown in their own section rather than
 * silently omitted — dropping them would understate exposure without saying so.
 *
 * Dashboard YAML usage:
 *
 *   - id: fx_exposure
 *     type: custom
 *     component: WiseFxExposure
 *     config:
 *       endpoint: "/api/plugins/wise-analytics/fx-exposure"
 *       title: "Where your money sits"
 */

import { useEffect, useState } from "react";
import { fmt, fmtMoney, T, panelStyle, seriesColor, NEGATIVE } from "./_wise_shared";

interface ExposureRow {
  currency: string;
  amount_value: number | null;
  rate: number | null;
  reporting_value: number | null;
}

interface Config {
  endpoint?: string;
  title?: string;
}

export default function WiseFxExposure(props: CustomWidgetProps) {
  const config = (props.config ?? {}) as unknown as Config;
  const endpoint = config.endpoint ?? "/api/plugins/wise-analytics/fx-exposure";
  const title = config.title ?? "Currency exposure";

  const [rows, setRows] = useState<ExposureRow[] | null>(null);
  const [reporting, setReporting] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    window.NousViz.widgets
      .apiFetch(endpoint)
      .then((r) => (r.ok ? r.json() : null))
      .then((payload) => {
        if (cancelled) return;
        setRows(payload?.exposure ?? []);
        setReporting(payload?.reporting_currency ?? "");
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Could not load exposure");
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [endpoint]);

  if (loading) return <div style={panelStyle}>Loading currency exposure…</div>;

  if (error) {
    return (
      <div style={{ ...panelStyle, borderColor: NEGATIVE }}>
        <strong>Could not load currency exposure.</strong>
        <div style={{ color: T.muted, fontSize: "0.85rem", marginTop: "0.25rem" }}>{error}</div>
      </div>
    );
  }

  const all = rows ?? [];

  if (all.length === 0) {
    return (
      <div style={panelStyle}>
        <strong>{title}</strong>
        <div style={{ color: T.muted, fontSize: "0.85rem", marginTop: "0.5rem" }}>
          No balances synced yet. Run a sync from the Settings tab.
        </div>
      </div>
    );
  }

  const converted = all
    .filter((r) => r.reporting_value !== null && (r.reporting_value ?? 0) !== 0)
    .sort((a, b) => (b.reporting_value ?? 0) - (a.reporting_value ?? 0));
  const unconverted = all.filter((r) => r.reporting_value === null);

  const total = converted.reduce((sum, r) => sum + (r.reporting_value ?? 0), 0);
  const maxValue = Math.max(1, ...converted.map((r) => r.reporting_value ?? 0));

  return (
    <div style={panelStyle}>
      <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem" }}>
        <strong>{title}</strong>
        {reporting && (
          <span style={{ color: T.muted, fontSize: "0.8rem" }}>
            Converted to {reporting}
          </span>
        )}
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem", marginTop: "0.75rem" }}>
        {converted.map((row, index) => {
          const share = total > 0 ? ((row.reporting_value ?? 0) / total) * 100 : 0;
          const barWidth = ((row.reporting_value ?? 0) / maxValue) * 100;

          return (
            <div key={row.currency}>
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  fontSize: "0.85rem",
                  fontVariantNumeric: "tabular-nums",
                  marginBottom: "0.15rem",
                }}
              >
                <span style={{ fontWeight: 500 }}>
                  {row.currency}
                  <span style={{ color: T.muted, fontWeight: 400 }}>
                    {" "}· {fmt(row.amount_value)}
                  </span>
                </span>
                <span>
                  {fmtMoney(row.reporting_value, reporting)}
                  <span style={{ color: T.muted }}> · {share.toFixed(1)}%</span>
                </span>
              </div>

              <div
                style={{
                  background: T.border,
                  borderRadius: "0.2rem",
                  height: "0.5rem",
                  overflow: "hidden",
                }}
                role="img"
                aria-label={`${row.currency}: ${share.toFixed(1)} percent of holdings`}
              >
                <div
                  style={{
                    width: `${Math.max(barWidth, 1)}%`,
                    height: "100%",
                    background: seriesColor(index),
                  }}
                />
              </div>
            </div>
          );
        })}
      </div>

      {unconverted.length > 0 && (
        <div
          style={{
            marginTop: "0.85rem",
            paddingTop: "0.65rem",
            borderTop: `1px solid ${T.border}`,
            fontSize: "0.8rem",
            color: T.muted,
          }}
        >
          <strong style={{ color: T.foreground }}>Not included above:</strong>{" "}
          {unconverted.map((r) => `${r.currency} (${fmt(r.amount_value)})`).join(", ")} — no
          exchange rate synced yet, so these are excluded from the percentages rather
          than counted at zero.
        </div>
      )}
    </div>
  );
}
