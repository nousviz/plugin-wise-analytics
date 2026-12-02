/// <reference path="./nousviz_widget_types.d.ts" />
/**
 * WiseBalanceCards — one card per currency balance, plus a converted total.
 *
 * A single summed "total balance" across currencies would be meaningless,
 * so the headline is the reporting-currency conversion (computed server-side
 * from the last synced rate) and each currency keeps its own card. Where no
 * rate has been synced yet the card says so instead of silently dropping
 * that currency out of the total.
 *
 * Dashboard YAML usage:
 *
 *   - id: balance_cards
 *     type: custom
 *     component: WiseBalanceCards
 *     config:
 *       endpoint: "/api/plugins/wise-analytics/balances"
 *       exposure_endpoint: "/api/plugins/wise-analytics/fx-exposure"
 */

import { useEffect, useState } from "react";
import { fmt, fmtMoney, T, panelStyle, seriesColor } from "./_wise_shared";

interface Balance {
  balance_id: number;
  currency: string;
  type: string | null;
  name: string | null;
  amount_value: number | null;
  reserved_value: number | null;
  profile_name: string | null;
}

interface Exposure {
  currency: string;
  amount_value: number | null;
  rate: number | null;
  reporting_value: number | null;
}

interface Config {
  endpoint?: string;
  exposure_endpoint?: string;
}

export default function WiseBalanceCards(props: CustomWidgetProps) {
  const config = (props.config ?? {}) as unknown as Config;
  const endpoint = config.endpoint ?? "/api/plugins/wise-analytics/balances";
  const exposureEndpoint = config.exposure_endpoint ?? "/api/plugins/wise-analytics/fx-exposure";

  // Every hook is declared before any early return. A conditional hook
  // order throws React #310, which in a minified production build blanks
  // the page with no useful message.
  const [balances, setBalances] = useState<Balance[] | null>(null);
  const [exposure, setExposure] = useState<Exposure[] | null>(null);
  const [reporting, setReporting] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    Promise.all([
      window.NousViz.widgets.apiFetch(endpoint).then((r) => (r.ok ? r.json() : null)),
      window.NousViz.widgets.apiFetch(exposureEndpoint).then((r) => (r.ok ? r.json() : null)),
    ])
      .then(([balancePayload, exposurePayload]) => {
        if (cancelled) return;
        setBalances(balancePayload?.balances ?? []);
        setExposure(exposurePayload?.exposure ?? []);
        setReporting(exposurePayload?.reporting_currency ?? "");
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Could not load balances");
        setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [endpoint, exposureEndpoint]);

  if (loading) {
    return <div style={panelStyle}>Loading balances…</div>;
  }

  if (error) {
    return (
      <div style={{ ...panelStyle, borderColor: "hsl(358 62% 56%)" }}>
        <strong>Could not load balances.</strong>
        <div style={{ color: T.muted, fontSize: "0.85rem", marginTop: "0.25rem" }}>{error}</div>
      </div>
    );
  }

  const rows = balances ?? [];

  if (rows.length === 0) {
    return (
      <div style={panelStyle}>
        <strong>No balances yet.</strong>
        <div style={{ color: T.muted, fontSize: "0.85rem", marginTop: "0.25rem" }}>
          Save your Wise API token on the Settings tab, then click Run sync.
        </div>
      </div>
    );
  }

  const converted = (exposure ?? []).filter((e) => e.reporting_value !== null);
  const total = converted.reduce((sum, e) => sum + (e.reporting_value ?? 0), 0);
  const unconverted = (exposure ?? []).filter((e) => e.reporting_value === null);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
      {/* Headline: converted total, with an explicit caveat when partial. */}
      <div style={panelStyle}>
        <div
          style={{
            fontSize: "0.7rem",
            textTransform: "uppercase",
            letterSpacing: "0.06em",
            color: T.muted,
          }}
        >
          Total across currencies{reporting ? ` (${reporting})` : ""}
        </div>
        <div style={{ fontSize: "2rem", fontWeight: 600, fontVariantNumeric: "tabular-nums" }}>
          {converted.length > 0 ? fmtMoney(total, reporting) : "—"}
        </div>
        {unconverted.length > 0 && (
          <div style={{ color: T.muted, fontSize: "0.8rem", marginTop: "0.25rem" }}>
            Excludes {unconverted.map((e) => e.currency).join(", ")} — no exchange rate
            synced yet. Rates arrive on the next sync.
          </div>
        )}
      </div>

      {/* One card per balance. */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fill, minmax(180px, 1fr))",
          gap: "0.75rem",
        }}
      >
        {rows.map((balance, index) => (
          <div key={balance.balance_id} style={panelStyle}>
            <div
              style={{
                display: "flex",
                alignItems: "center",
                gap: "0.4rem",
                fontSize: "0.7rem",
                textTransform: "uppercase",
                letterSpacing: "0.06em",
                color: T.muted,
              }}
            >
              <span
                aria-hidden="true"
                style={{
                  width: "0.5rem",
                  height: "0.5rem",
                  borderRadius: "50%",
                  background: seriesColor(index),
                  flexShrink: 0,
                }}
              />
              {balance.currency}
              {balance.type === "SAVINGS" && " · Jar"}
            </div>

            <div
              style={{
                fontSize: "1.5rem",
                fontWeight: 600,
                fontVariantNumeric: "tabular-nums",
                marginTop: "0.25rem",
              }}
            >
              {fmt(balance.amount_value)}
            </div>

            {balance.name && (
              <div style={{ color: T.muted, fontSize: "0.8rem" }}>{balance.name}</div>
            )}

            {balance.reserved_value !== null && balance.reserved_value > 0 && (
              <div style={{ color: T.muted, fontSize: "0.75rem", marginTop: "0.15rem" }}>
                {fmt(balance.reserved_value)} reserved
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
