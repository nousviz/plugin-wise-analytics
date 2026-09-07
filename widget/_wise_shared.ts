/// <reference path="./nousviz_widget_types.d.ts" />
/**
 * _wise_shared.ts — helpers shared by the Wise widgets.
 *
 * Underscore prefix keeps it out of build.sh's `[A-Z]*.tsx` glob, so it is
 * bundled into each widget rather than emitted as its own component.
 *
 * Two rules encoded here, both learned the hard way:
 *
 *   1. `window.NousViz.widgets.formatNumber` is NOT null-safe — it calls
 *      `n.toString()` and throws on null/undefined, which blanks the whole
 *      widget in a production build. Everything goes through `fmt()` below.
 *
 *   2. Colours come from host theme tokens (`hsl(var(--primary))`), never
 *      hardcoded hex, or the widget is unreadable in whichever theme it
 *      wasn't designed against.
 */

/** Null-safe number formatting. Never call formatNumber directly. */
export function fmt(value: unknown, dashIfNull = "—"): string {
  if (value === null || value === undefined) return dashIfNull;
  const n = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(n)) return dashIfNull;
  try {
    return window.NousViz.widgets.formatNumber(n);
  } catch {
    return String(n);
  }
}

/** Money with a currency code, e.g. "1,234.56 EUR". */
export function fmtMoney(value: unknown, currency?: string | null): string {
  if (value === null || value === undefined) return "—";
  const n = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(n)) return "—";
  const body = n.toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return currency ? `${body} ${currency}` : body;
}

/**
 * Host theme tokens. `colorScheme: "light dark"` on the root element makes
 * the browser pick native form/scrollbar colours to match, which the host
 * does not do for us inside a plugin widget.
 */
export const T = {
  card: "hsl(var(--card))",
  cardForeground: "hsl(var(--card-foreground))",
  foreground: "hsl(var(--foreground))",
  muted: "hsl(var(--muted-foreground))",
  border: "hsl(var(--border))",
  primary: "hsl(var(--primary))",
  accent: "hsl(var(--accent))",
} as const;

/**
 * Categorical series colours, expressed as host-token-relative hues so they
 * stay legible in both themes. Money-in reads positive, money-out negative;
 * the rest cycle for currency series.
 */
export const SERIES = [
  "hsl(152 55% 45%)",
  "hsl(214 70% 55%)",
  "hsl(271 55% 58%)",
  "hsl(38 80% 52%)",
  "hsl(190 60% 45%)",
  "hsl(340 60% 58%)",
  "hsl(95 45% 45%)",
  "hsl(255 50% 62%)",
] as const;

export const POSITIVE = "hsl(152 55% 45%)";
export const NEGATIVE = "hsl(358 62% 56%)";

export function seriesColor(index: number): string {
  return SERIES[index % SERIES.length];
}

/** Shared panel chrome so the three widgets sit consistently on the page. */
export const panelStyle: Record<string, string> = {
  background: T.card,
  color: T.cardForeground,
  border: `1px solid ${T.border}`,
  borderRadius: "0.5rem",
  padding: "1rem",
  colorScheme: "light dark",
};

export interface FetchState<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
}
