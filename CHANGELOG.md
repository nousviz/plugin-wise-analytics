# Changelog

All notable changes to this plugin are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

(Draft the next entry here BEFORE writing code. See `PLAN.md` for the SOP.)

---

## [0.1.0] — Read-only Wise ingestion

First release. Reads a Wise business account through a Personal API Token and
turns it into NousViz data. Read-only: no code path in this version calls a
Wise endpoint that moves money.

### Added

- **Connection** — Wise Personal API Token (secret), plus base URL, API
  version, first-sync backfill window, statement line format and reporting
  currency. The API version is operator-settable because Wise uses
  calendar-based URL versioning and ships a new version each quarter.
- **Schema** — eight `wise_`-prefixed tables: `wise_profiles`,
  `wise_balances`, `wise_balance_history`, `wise_activities`,
  `wise_transfers`, `wise_statement_lines`, `wise_rates`, `wise_sync_state`.
- **Sync** (every 6 hours, async, incremental) — profiles → balances + daily
  history snapshot → total funds → activities → transfer detail → balance
  statements → FX rates. Each phase is independently fault-isolated: one
  failing phase degrades the run to partial rather than discarding the phases
  that already succeeded.
- **Overview dashboard** — per-currency balance cards with a reporting-currency
  total, headline KPIs, a money-in-vs-out cashflow chart, currency exposure,
  monthly fee spend, balance trend, recent transfers, and a panel stating
  balance-statement availability per profile.
- **Activity dashboard** — transaction browser with needs-attention triage,
  type mix, the full feed and accounting-grade statement lines.
- **Widgets** — `WiseBalanceCards`, `WiseCashflow`, `WiseFxExposure`. Inline
  SVG, no charting dependency, host theme tokens throughout so they stay
  legible in light and dark.
- **Routes** — `/health-check`, `/test-connection`, `/sync-now`, `/overview`,
  `/balances`, `/balance-history`, `/cashflow`, `/fx-exposure`, `/activities`,
  `/activities/filters`, `/fees`, `/transfers`, `/statements`. Every data route
  carries `Depends(_require_analyst)`.
- **Lifecycle hooks** — the credentials-saved hook probes `GET /profiles`
  immediately and reports both that the token works and whether balance
  statements will be reachable for the account's region.

### Handled

- **SCA on balance statements.** Wise requires Strong Customer Authentication
  for statement reads on profiles registered outside the US, Canada, Australia,
  New Zealand, Singapore and Malaysia, and a personal API token cannot satisfy
  it. The plugin detects the region up front, skips the request rather than
  burning it on a guaranteed `403`, records `SCA_REQUIRED`, keeps the sync
  green, and explains the empty panel in the UI. Every other dataset is
  unaffected.
- **Display-string amounts.** The activity feed returns amounts as strings
  (`"150 JPY"`, `"-1,234.56 EUR"`), not numbers. These are parsed into a
  numeric value plus currency — including `1.234,56`, `1 234,56` and
  `1'234.56` locale formats — with Wise's original string retained alongside
  so a parse failure stays auditable instead of silently zeroing a row.
- **HTML in activity text.** `title` and `description` arrive with markup
  (`"<strong>Test Payment</strong>"`). Tags are stripped server-side at
  ingestion, so nothing renders raw markup into a widget.
- **Statement lines without a reference number.** Wise omits
  `referenceNumber` on some line types, which would duplicate those rows on
  every overlapping statement window. Lines without one get a content-hash key
  so the upsert stays idempotent.
- **Rate limits.** 429 responses are retried with `Retry-After` honoured,
  falling back to exponential backoff.
- **No list-transfers endpoint.** Wise ships none in 2026Q3, Preview 2026Q4 or
  Legacy. Transfers are discovered through the activity feed and enriched
  per-ID, capped per run and drained across subsequent runs.
- **Activity status mutation.** The incremental watermark rewinds one day on
  each run, because `since` filters on creation time and an in-flight transfer
  would otherwise stay frozen at its first-seen status.

### Known limitations

- **Balance history starts at install.** Wise exposes no historical-balance
  endpoint, so the trend chart accumulates from the first sync forward.
  Transactions still backfill to the configured window.
- **Recipients and quotes are not synced.** Wise's endpoint reference marks
  `/accounts` and `/quotes` as `UserToken` only, contradicting Wise's own
  personal-token guide. Worth re-testing against a live token; if they are in
  fact reachable, they are a v0.2.0 addition.
- **Not yet verified against a live Wise account.** The client, parsers and
  SCA logic are covered by offline test harnesses, but field paths in the
  transfer and statement responses are taken from Wise's published examples
  rather than observed traffic.
