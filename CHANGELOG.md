# Changelog

All notable changes to this plugin are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

(Draft the next entry here BEFORE writing code. See `PLAN.md` for the SOP.)

---

## [0.6.0] — Export to CSV

### Added

- **Export CSV** on Home's transaction list.
  - **These transactions** downloads exactly what the search, direction,
    currency, filters and period on screen match: every row, not just the
    first page. One row per movement, as the page shows it: a payment with
    its fee, a conversion as one row.
  - **Every balance line** is the file for reconciling: every line of every
    balance for the period, both sides of each conversion, so the amounts of
    one currency add up to the change in that balance.
- Files open correctly in Excel and Google Sheets: one header row, ISO
  dates, plain decimal amounts, signed (money in is positive, money out is
  negative), the fee in its own column and the currency on every row.
- **Privacy mode applies to exports.** With it on, a file holds the same
  aliases as the page, references and notes read "Hidden", and the file's
  name ends in `-privacy`.
- A cell that would be run as a formula by a spreadsheet (text starting with
  `=`, `+`, `-` or `@`) is written with a leading apostrophe.
- Each export is noted in the plugin's log: what was exported, how many
  rows and whether it was masked, never the contents.

### Fixed

- On a phone the Home tab was wider than the screen, so the whole page
  scrolled sideways. The transaction table now scrolls inside its own panel.

---

## [0.5.0] — What the data means

Nothing on the pages changes. The plugin now explains its own data, so the
data catalog, the Insights page and any agent working on your instance can
read it correctly.

### Added

- **A description for every table and column.** Each of the eight tables says
  what one row is, what is safe to add up and how it joins to the others. All
  105 columns are described.
- **The traps written down.** A payment is two statement lines (the amount
  and its fee). A conversion shows once on each balance. Amounts in the
  activity feed are display text. Rates exist only towards your reporting
  currency. An agent that reads these stops double counting.
- **Insight cards** on the Insights page: payments with no invoice attached,
  payments with no note, a balance sitting idle, costly conversions,
  statements blocked by Wise's security check, and a sync that has stopped.
  They show counts, amounts and currencies only, never a name or a
  reference.
- **Questions an agent should get right**, with the points a good answer
  makes, for checking an agent against this plugin.
- **The context only you can add, declared**: a note on a payment, an
  attached invoice, a tag on a contact. The score built on these comes next.

### Fixed

- **The Home module can be imported on its own.** Since v0.4.0 it relied on
  the routes having set up the import path first. The installed plugin was
  not affected, but the authoring kit's smoke test failed on it.

---

## [0.4.0] — Privacy mode

### Added

- **Privacy mode.** Switch it on to show the plugin to someone else without
  showing who you pay. Names of people and companies become `Contact 7F3A`
  (the same contact everywhere, so totals and filters still make sense),
  references and notes become `Hidden`, Wise transaction numbers are blanked
  and the link to wise.com is removed. Amounts, dates and currencies stay as
  they are.
  - Switch it from the top of **Home**, or with the **Privacy mode on / off**
    button on the **Settings** tab.
  - It covers Home, Search, Overview and Activity. The masking is done on the
    server: with it on, the real names are not sent to the browser.
  - On the Search tab the text box is not applied while it is on; the date,
    amount, currency and direction filters still work.

### Notes

- Privacy mode covers this plugin's own pages. The data itself is unchanged,
  so other tools that read it (a custom dashboard, SQL, an export, an AI
  agent) still see the real names.
- Anyone who can open the plugin can switch it off. It is for presenting, not
  for restricting access.

---

## [0.3.0] — Home

### Added

- **Home tab.** The plugin now opens on a page that shows where the money is
  and what moved:
  - the total across all balances in your reporting currency, with money in,
    money out, conversions and fees for the last 30 days;
  - one card per balance with its last 90 days, its share of the total and
    its last movement;
  - money in and out by month for the last 12 months;
  - **Needs attention**: payments with no invoice attached, payments with no
    note, balances that have not moved, and what conversions cost. Each one
    filters the transaction list;
  - **Recent transactions** with search (name, reference, note, amount,
    currency), In / Out / Conversions, currency and paperwork filters, and a
    period switch. Click a row for the full detail: amount, fee, rate, what
    the recipient got, reference, note and attachment.
- **Notes and attachments.** A note written on a transaction in Wise, and the
  fact that a file is attached, now show in NousViz after the next sync. The
  file itself stays in Wise; the page links to the transaction there when
  Wise provides the link.
- A payment and its fee are shown as one transaction, and a conversion as one
  row, instead of the two or three statement lines Wise sends.

### Fixed

- **The statements route failed on every call** (`GET /statements` answered
  500 since v0.1.0). No screen used it, so nothing showed the error.

### Notes

- Amounts in other currencies are converted with the latest synced rate, not
  the rate on the day.
- Home is built on balance statements. Where Wise does not provide them (SCA),
  it shows balances and explains why the rest is empty.

---

## [0.2.2] — Dashboard tabs

### Fixed

- **Search, Overview and Activity now appear as tabs on the plugin page.**
  Since v0.1.0 the page showed only a **Settings** tab: the dashboards were
  installed and opened by direct URL, but nothing linked to them, and the page
  kept opening on Settings even after setup was complete. The manifest declared
  a single navigation entry with no dashboard in its path, and NousViz builds
  the tab bar from navigation entries, not from the `dashboards:` list. There
  is now one navigation entry per dashboard.

### Changed

- **Landing tab.** While the setup checklist is incomplete the page still opens
  on Settings. Once setup is complete it opens on **Search**.
- **Sidebar.** The plugin is now a collapsible **Wise Analytics** group
  containing Search, Dashboards (Overview, Activity) and Settings, instead of
  a single row.

No route, schema, sync, dashboard or widget changes. Update in place; no
reinstall and no need to re-enter the token.

---

## [0.2.1] — Renamed to wise-analytics

Identity and housekeeping only. No route, schema, sync or search behaviour
changes.

### Changed

- **Slug `wise` → `wise-analytics`**, display name **Wise Analytics**, so the
  plugin matches its repository name (`plugin-wise-analytics`). The plugin now
  mounts at `/plugin/wise-analytics` and `/api/plugins/wise-analytics/*`, and
  its sync job id is `sync:wise-analytics`.
- **Python modules renamed** to carry the full slug prefix (G-1):
  `src/wise_*.py` → `src/wise_analytics_*.py`.
- **Repository** is now `https://github.com/nousviz/plugin-wise-analytics`.
- Unchanged: table names and the `wise_` prefix, migration filenames, widget
  component names, and the `wise_api` connection name.

### Added

- `LICENSE` (MIT), matching the `license:` field already in `plugin.yaml`.

### Upgrade note

NousViz keys the install directory, the route prefix and the stored
credentials on the slug, so `wise-analytics` is a different plugin from
`wise`. An instance that installed `wise` should uninstall it and install
`wise-analytics`, then re-enter the token.

---

## [0.2.0] — Search

Adds the thing that makes the stored data usable: one search box across every
transaction, transfer and statement line.

Both dashboards in v0.1.0 were declarative `table` panels, which are read-only
— no sort, no filter, no search (G-17). The data was there but a specific
payment could not be found without scrolling. Search spans all three record
types deliberately: the same payment appears with a human-readable title in the
activity feed, a reference and fee on the transfer, and a merchant name on the
statement line, so searching one table misses the match the user typed.

### Added

- **Search tab**, listed first — free-text box plus date-range, amount-range,
  currency and direction filters, ranked results, pagination and expandable
  row detail showing the reference and record ID.
- **`GET /search`** — one `UNION ALL` across `wise_activities`,
  `wise_transfers` and `wise_statement_lines`, normalised to a common result
  shape that names which record type each hit came from.
- **`GET /search/facets`** — currency list, direction list, date span and
  per-source record counts for the filter UI.
- **`WiseSearch` widget** — debounced query, immediate filters, empty-query
  browse mode, and a zero-results state that names what is actually searchable
  rather than just saying "no results".
- **Migration `002_wise_search.sql`** — `search_text` plus a generated
  `search_tsv` column with a GIN index on all three tables, including a
  backfill so records synced before this version are searchable too. Columns
  and indexes only, no new tables, so the manual-migration GRANT trap does not
  apply.
- **`src/wise_search.py`** — the query builder as a pure
  `(filters) -> (sql, params)` function, extracted from the route so the
  riskiest SQL in the plugin can be tested against a real Postgres without
  credentials, the NousViz runtime, or a Wise account.

### Search behaviour

- Bare words, `"quoted phrases"`, `or`, and `-exclusion`, via
  `websearch_to_tsquery` — which, unlike `to_tsquery`, never raises on
  malformed input. A search box that 500s on a stray quote is a bug generator.
- Partial words match too (`amaz` finds `Amazon`) through a parallel ILIKE.
- Dates and amounts are folded into the indexed text in three spellings
  (`2026-03-14`, `14 March 2026`, `March 2026`), so they can simply be typed
  rather than requiring a filter.
- Amount ranges match on absolute value: searching 500 finds an outgoing -500.
- Date ranges are inclusive of the end date — picking one day returns that day.
- `'simple'` text-search config, not `'english'`: no stemming, because
  financial text is dense with proper nouns and reference codes that stemming
  mangles ("Payoneer" would index as "payone").

### Verified

Against a real PostgreSQL 16: both migrations apply clean, and 25 search
assertions pass — cross-source coverage, phrase and exclusion operators,
partial-word matching, date and amount ranges, source/currency/direction
filters, relevance ordering, pagination, `%` and `_` treated as literals,
apostrophes and injection-shaped input inert with tables intact, and eight
malformed tsquery inputs handled without raising.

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
  fact reachable, they are a future addition.
- **Not yet verified against a live Wise account.** The client, parsers and
  SCA logic are covered by offline test harnesses, but field paths in the
  transfer and statement responses are taken from Wise's published examples
  rather than observed traffic.
