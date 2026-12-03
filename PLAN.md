# PLAN.md — plugin-wise-analytics

The SOP for this plugin. Every change goes through these gates **before** code is
written:

1. **Ticket** — what's missing, with specific evidence
2. **Plan** — how
3. **Test plan** — operator-visible success criteria
4. **CHANGELOG stub** — the user-facing entry

Reference: `docs/08-sop-and-discipline.md` in the parent `nousviz-plugin-authoring`
guide.

---

## Scope research — what a Personal API Token can actually reach

Harvested 2026-09-07 from `docs.wise.com` (raw HTML → text; the rendered docs site
truncates under WebFetch). Cached under `docs-wise-api/` (gitignored).

**The two Wise docs pages disagree, and the endpoint reference wins.** The
[Personal API token guide](https://docs.wise.com/guides/developer/auth-and-security/personal-api-token)
claims personal tokens are "limited to the endpoints for creating quotes,
retrieving and creating recipients, creating transfers and batch groups, and
tracking transfer events". The per-endpoint reference pages contradict this in
both directions — they annotate each endpoint with the accepted token types, and
the read surface is **much wider** than the guide implies while quotes and
recipients are marked `UserToken` only.

Verified per-endpoint annotations (`Security: UserToken or PersonalToken`), API
version `2026Q3`, base URL `https://api.wise.com`:

| Endpoint | Method | PersonalToken | Notes |
|---|---|---|---|
| `/profiles` | GET | ✅ | Personal + business profiles |
| `/profiles/{id}` | GET | ✅ | |
| `/profiles/{id}/activities` | GET | ✅ | **The transaction feed.** Cursor paging, `size` max 100 |
| `/profiles/{id}/balances?types=STANDARD,SAVINGS` | GET | ✅ | Balances + Jars, `investmentState` |
| `/profiles/{id}/balances/{balanceId}` | GET | ✅ | |
| `/profiles/{id}/total-funds/{currency}` | GET | ✅ | Net worth in one currency |
| `/profiles/{id}/balance-capacity` | GET | ✅ | Deposit limits |
| `/profiles/{id}/balance-statements/{balanceId}/statement.json` | GET | ✅ | **SCA-protected.** The richest data — see below |
| `/transfers/{transferId}` | GET | ✅ | No list endpoint exists; IDs come from activities |
| `/transfers/{transferId}/payments` | GET | ✅ | |
| `/transfers/{transferId}/receipt.pdf` | GET | ✅ | |
| `/transfers/{transferId}/invoices/bankingpartner` | GET | ✅ | |
| `/rates` | GET | ✅ | Live + historical FX |
| `/currencies` | GET | ✅ | Reference data |
| `/profiles/{id}/balance-movements` | POST | ✅ | **Write** — currency conversion |
| `/profiles/{id}/transfers/{id}/payments` | POST | ✅ | **Write** — fund a transfer |
| `/transfers/{transferId}/cancel` | PUT | ✅ | **Write** |
| `/profiles/{id}/batch-groups` | POST/GET | ✅ | **Write** — batch payouts |
| `/accounts` (recipients) | GET/POST | ❌ `UserToken` only | Contradicts the guide |
| `/profiles/{id}/quotes` | POST/GET | ❌ `UserToken` only | Contradicts the guide |
| `/profiles/{id}/multi-currency-account` | GET | ❌ `UserToken` only | |
| `/incoming-transfers/{id}` | GET | ❌ `ClientCredentialsToken or UserToken` | |

Everything under Cards, Card Transactions, Spend Limits/Controls, Disputes, KYC
Review, Webhooks, Simulations, Payins, Bulk Settlement, Direct Debit and GPI
Tracking is **partner-only** (OAuth 2.0 + partnership agreement + mTLS). Not
reachable with a personal token; out of scope permanently.

**No `list transfers` endpoint exists** in `2026Q3`, `Preview 2026Q4` or `Legacy`.
`/profiles/{id}/activities` is the only way to enumerate money movement, and
transfer detail is then fetched per-ID.

### SCA gate on balance statements (load-bearing)

`GET /balance-statements/.../statement.json` is annotated:

> This endpoint is SCA protected. SCA requirements apply to profiles registered
> outside of the following regions: **US, AU, NZ, SG, CA, MY**. This additional
> authentication is only required once every 90 days.

A non-exempt profile gets **HTTP 403** on the first call. Satisfying it requires
the One Time Token / SCA-over-API flow, which is documented for partner
integrations, not personal tokens.

Consequence for the design: the statement sync must treat 403 as an **expected,
non-fatal** outcome — record it, surface it in the UI as "statements unavailable
for this profile (SCA required)", and fall back to `/activities`. It must not
fail the sync run.

Statement constraints: `intervalStart`/`intervalEnd` window **cannot exceed 469
days**; `type=COMPACT` (one line per transaction) or `FLAT` (fees on separate
lines — the accounting-correct choice).

### Other verified constraints

- **Rate limits**: 100 req/sec, 1000 req/min. `429` returns `Retry-After`.
- **Versioning**: calendar-based, quarterly, URL-based (`/2026Q3/...`). `2026Q4`
  becomes Latest on 1 Oct 2026. Breaking changes only at a version bump, so the
  version segment must be a config field, not a hardcoded constant.
- **Correlation header**: `X-External-Correlation-Id` (UUID, ≤36 chars), echoed
  back. Response carries `x-trace-id` — worth logging for support tickets.
- **Activity amounts are display strings** (`"150 JPY"`, `"1.50 SGD"`), not
  structured numerics. Must be parsed into amount + currency.
- **Activity `title`/`description` contain HTML** (`"<strong>Test Payment</strong>"`).
  Must be stripped server-side — never rendered raw into a widget.

### Open questions (must be answered before v0.1.0 ships)

1. **Which country is the Wise business profile registered in?** If US/CA/AU/NZ/
   SG/MY, balance statements work and become the primary data source. Otherwise
   the plugin runs in activities-only mode. Code handles both; this only changes
   how rich the dashboards are.
2. **Does the token-creation UI still offer read-only vs full-access?** Not
   documented on the current Personal API token page. To be confirmed by the
   operator at token-creation time. The plugin assumes read-only and never calls
   a write endpoint in v0.1.0.

---

## Implementation phases

### v0.1.0 — Read-only ingestion + Overview

**Ticket.** No NousViz plugin exists for Wise. A Wise business account holds
multi-currency balances and a full money-movement history that is currently only
visible by logging into wise.com. Operators want balances, cashflow, FX exposure
and fee spend as first-class NousViz data alongside their other sources.

**Plan.**
1. `plugin.yaml` — one `api_key` connection: `api_token` (secret), plus
   non-secret `api_version` (default `2026Q3`), `base_url` (default
   `https://api.wise.com`), `backfill_days` (default `365`),
   `statement_type` (`FLAT`).
2. Migration `001_wise_schema.sql` + matching `_down.sql` — 8 tables, `wise_`
   prefix (see schema below).
3. `src/wise_client.py` — bearer auth, version-prefixed path builder, correlation
   ID per request, 429 backoff honouring `Retry-After`, cursor paginator, and a
   `ScaRequired` exception raised on 403 from statement endpoints.
4. `src/wise_sync.py` — `BaseSyncScript` subclass. Order: profiles → balances →
   total funds → activities (incremental via `since` watermark) → transfer detail
   for new `TRANSFER`-type activities → statements per balance (skipped on 403) →
   rates for held currencies.
5. `api/routes.py` — `/health-check`, `/test-connection`, `/overview`,
   `/balances`, `/cashflow`, `/activities`, `/fees`, `/fx`. Every data route gets
   `Depends(_require_analyst)`.
6. `dashboards/overview.yaml` — one consolidated Overview rather than a tab
   per metric, plus an Activities browser tab.
7. Widgets: `WiseBalanceCards.tsx` (multi-currency KPI row), `WiseCashflow.tsx`
   (in/out/net bars), `WiseFxExposure.tsx` (currency split donut). Host theme
   tokens only, no hardcoded hex.
8. `smoke-test.sh` + `preflight.sh` clean, then tag.

**Schema (`wise_` prefix, 8 tables).**

| Table | Grain | Source |
|---|---|---|
| `wise_profiles` | one row per profile | `/profiles` |
| `wise_balances` | one row per balance, current snapshot | `/profiles/{id}/balances` |
| `wise_balance_history` | one row per balance per day | daily snapshot of the above |
| `wise_activities` | one row per activity | `/profiles/{id}/activities` |
| `wise_transfers` | one row per transfer | `/transfers/{id}` |
| `wise_statement_lines` | one row per statement line | `statement.json` (SCA-gated) |
| `wise_rates` | one row per currency pair per day | `/rates` |
| `wise_sync_state` | watermarks + SCA status per profile | internal |

**Test plan.**

#### Install + first launch
- [ ] Install from Git completes without an error toast
- [ ] Sidebar shows "Wise"
- [ ] `/plugin/wise` loads with no "Plugin failed to load" banner
- [ ] No browser console errors

#### Settings tab
- [ ] Connection form shows: API token, API version, Base URL, Backfill days, Statement type
- [ ] API token renders as ●●●●●●●● ; the other four render as plain text
- [ ] Saving an obviously bad token → **Test connection** returns a clear failure, not a 500

#### Configure → test → sync
- [ ] **Test connection** with a real token returns the profile name(s) and profile type(s)
- [ ] **Run sync** completes; the run appears in Settings → System → Logs with `[wise]`
- [ ] `wise_profiles` has ≥1 row; `wise_balances` row count == currencies held
- [ ] `wise_activities` populated; `primary_amount` and `primary_currency` are split correctly (no `"150 JPY"` strings in a numeric column)
- [ ] No HTML tags survive in `wise_activities.title`
- [ ] A second **Run sync** is incremental — activity count grows by the true delta, not by a full re-import

#### SCA branch (whichever applies)
- [ ] Exempt profile (US/CA/AU/NZ/SG/MY): `wise_statement_lines` populated, `wise_sync_state.sca_status = 'OK'`
- [ ] Non-exempt profile: sync **still completes green**, `sca_status = 'SCA_REQUIRED'`, and the Overview shows the explanatory empty state rather than a blank panel

#### Overview
- [ ] Balance cards show one card per held currency with the correct amount
- [ ] Cashflow chart in/out totals reconcile against a hand-check of the same window in the Wise UI
- [ ] Every widget is legible in both light and dark mode

#### Uninstall
- [ ] Uninstall drops all 8 tables (down migration runs clean)

**CHANGELOG stub.** See `CHANGELOG.md` `[Unreleased]`.

---

### v0.2.0 — Search across everything

**Ticket.** The plugin stores the data but gives no way to *find* anything in
it. Both dashboards are declarative `table` panels, which are read-only — no
sort, no filter, no search, no drill (G-17). An operator who wants to answer
"what did we pay that supplier in March" has to eyeball a 100-row table or
leave for wise.com. The stated goal is to make it easy to identify payments,
so search is the product, not a nice-to-have.

Search must span all three record types, because a single payment shows up
differently in each: the activity feed has the human-readable title, the
transfer row has the reference and the fee, and the statement line has the
merchant name and payment reference. Searching only one of them misses the
match that the user actually typed.

**Plan.**
1. Migration `002_wise_search.sql` — add a `search_text TEXT` column and a
   `search_tsv tsvector GENERATED ALWAYS AS (to_tsvector('simple',
   coalesce(search_text,''))) STORED` column to `wise_activities`,
   `wise_transfers` and `wise_statement_lines`, each with a GIN index.
   Backfill `search_text` for rows already stored. Columns only — no new
   tables — so the manual-migration GRANT trap doesn't apply.
2. `wise_parsers.build_search_text()` — one function per record type composing
   the searchable blob. The sync writes it on every upsert, so it can never
   drift from the row.
3. `GET /search` — one route spanning all three tables via UNION ALL, with
   `q`, `date_from`, `date_to`, `amount_min`, `amount_max`, `currency`,
   `direction`, `sources`, `limit`, `offset`. Ranked by relevance or date.
4. `WiseSearch.tsx` — search box, filter row, ranked results, pagination,
   expandable row detail.
5. New `dashboards/search.yaml` tab, listed first in navigation.

**Query design, and why.**

- **`websearch_to_tsquery('simple', q)`**, not `to_tsquery`. It parses what
  users actually type — bare words, `"quoted phrases"`, `or`, `-exclusion` —
  and does not raise on malformed input. `to_tsquery` throws a 500 on a stray
  operator, which for a user-facing search box is a bug generator.
- **`'simple'` config, not `'english'`.** No stemming: financial text is full
  of proper nouns, references and codes where stemming actively hurts
  ("Payoneer" → "payone"). Also keeps the generated column immutable.
- **tsquery OR ILIKE, together.** Full-text matches whole words and phrases
  fast; ILIKE catches partial words ("amaz" → "Amazon") and embedded
  reference fragments that tokenise badly. Without `pg_trgm` (the plugin role
  cannot `CREATE EXTENSION`) the ILIKE half is a sequential scan — acceptable
  at the row counts this plugin holds, and revisited if it stops being.
- **Dates and amounts are folded into `search_text`** as text, so typing
  `2026-03-14` or `1234.56` matches without the user learning a filter syntax,
  while the explicit date/amount range params stay available for precision.

**Test plan.**

#### Search correctness
- [ ] Bare word matches a supplier name appearing in an activity title
- [ ] `"exact phrase"` in quotes matches only the contiguous phrase
- [ ] `-word` excludes results containing that word
- [ ] Partial word (`amaz`) matches `Amazon` — the ILIKE half is working
- [ ] A date typed as `2026-03-14` returns that day's records
- [ ] An amount typed as `1234.56` returns records with that value
- [ ] Malformed input (`"unclosed`, `AND OR`, `((`, a lone `-`) returns an
      empty or best-effort result set, never a 500
- [ ] An apostrophe and a `%` in the query are treated as literals, not as
      SQL or LIKE wildcards

#### Coverage
- [ ] The same payment is findable by activity title, by transfer reference,
      and by statement merchant name
- [ ] `sources=` filter restricts to the named record types
- [ ] Result rows name which record type they came from

#### Filters
- [ ] Date range bounds are inclusive and filter correctly
- [ ] Amount range matches on absolute value, so an outgoing `-500` is found
      by a `500` search
- [ ] Currency and direction filters combine with the text query

#### UI
- [ ] Empty query shows recent records rather than a blank panel
- [ ] Zero results state names what is searchable instead of just "no results"
- [ ] Pagination works and the total count is correct
- [ ] Legible in light and dark
- [ ] Result text renders as text — a stored `<script>` in a Wise description
      must not execute

**CHANGELOG stub.** See `CHANGELOG.md` `[Unreleased]`.

---

### v0.2.1 — Rename to wise-analytics

**Ticket.** The authoring kit scaffolds a plugin with slug `<slug>` into a
repository named `plugin-<slug>`. This repository is `plugin-wise-analytics`
but the slug was `wise`, so the two did not match. The repository also had no
`LICENSE` file despite `license: MIT` in the manifest.

**Plan.**
1. `plugin.yaml` — `name: wise-analytics`, `display_name: Wise Analytics`,
   navigation path, action endpoints, `sync.script`, `repository`.
2. `PLUGIN_SLUG` in `api/routes.py`, `hooks/lifecycle.py` and the sync script.
   The sync job id follows from it (`sync:wise-analytics`); the Overview
   "Last sync" panel's SQL is updated to match.
3. Rename `src/wise_*.py` → `src/wise_analytics_*.py` and update imports
   (G-1: modules carry the slug prefix).
4. Widget default endpoints and dashboard `config:` endpoints →
   `/api/plugins/wise-analytics/...`; rebuild `widget/dist`.
5. Add `LICENSE`.
6. Unchanged on purpose: table names and the `wise_` prefix, migration
   filenames, widget component names, the `wise_api` connection name.

The sections above this one were written before the rename and still use the
old slug and module names.

**Test plan.**

#### Offline
- [ ] `tests/test_parsers.py` and `tests/test_client.py` pass against the
      renamed modules
- [ ] `build_search_query()` returns identical SQL and params before and
      after the rename
- [ ] Widget typecheck and build pass; bundle hygiene invariants hold; no
      `/api/plugins/wise/` path remains in `widget/dist`

#### On a NousViz instance
- [ ] Install from Git completes; the sidebar entry opens
      `/plugin/wise-analytics`
- [ ] `GET /api/plugins/wise-analytics/health-check` reports version `0.2.1`
- [ ] **Test connection** and **Run sync** work; the run is recorded with job
      id `sync:wise-analytics`
- [ ] Overview "Last sync (min ago)" populates after a successful sync

**CHANGELOG stub.** See `CHANGELOG.md` `[0.2.1]`.

---

### v0.2.2 — Dashboard tabs missing from the plugin page

**Ticket.** After install, the plugin page shows a single tab, **Settings**.
Search, Overview and Activity are served (`/plugin/wise-analytics/overview`
opens when typed into the address bar) but nothing links to them, and the page
keeps landing on Settings after setup is complete. Present since v0.1.0.

Evidence, from NousViz core v1.0.6 and v1.1.0:

- The in-page tab bar is built from `navigation:` entries only, by taking the
  segment after `/plugin/<slug>/` — `apps/web/src/pages/PluginPage.tsx:724-729`.
  `dashboards:` supplies the routes (`:986-992`) but no tabs.
- This plugin declared one entry, `path: /plugin/wise-analytics`, which has no
  such segment, so it produced no tab.
- Settings is appended automatically for any plugin with `connections:`
  (`:746-749`), which left it as the only tab and therefore the landing tab
  (`:784-787`).
- Reproduced by rendering that host page in a browser against the v0.2.1
  manifest: tab bar `Settings`, landing `/plugin/wise-analytics/settings`,
  with the checklist both incomplete and complete.

The single-entry form is the one the kit documents for a single-tab plugin
(`docs/02-plugin-contract.md`, "`navigation:` — sidebar entries"). This plugin
has three dashboards and needed the multi-tab form.

**Plan.**
1. `plugin.yaml` `navigation:` — replace the single entry with one entry per
   dashboard, in the same order as `dashboards:` (Search, Overview, Activity),
   each path ending in the dashboard's `name`.
2. No Settings entry: the host appends that tab itself.
3. Bump `version:` to `0.2.2` (and the widget package version, which tracks
   it). No route, schema, sync, dashboard or widget change; `widget/dist` is
   not rebuilt.

Consequence in the sidebar (`apps/web/src/components/layout/Sidebar.tsx:278-339`):
a plugin with more than one navigation entry is shown as a collapsible group
titled with the display name, so the old single row labelled by `label: Wise`
is replaced by **Wise Analytics** → Search, Dashboards (Overview, Activity),
Settings.

**Test plan.**

#### Before tagging
- [ ] Manifest validator, smoke test and preflight pass
- [ ] The host plugin page rendered against the new manifest shows the tab bar
      **Search · Overview · Activity · Settings**
- [ ] Clicking each dashboard tab opens `/plugin/wise-analytics/<name>` and the
      host requests that dashboard's spec
- [ ] Landing tab is Settings while the setup checklist is incomplete, and
      Search once it is complete
- [ ] `widget/dist` is byte-identical to v0.2.1

#### On a NousViz instance
- [ ] **Update** to v0.2.2; `GET /api/plugins/wise-analytics/health-check`
      reports version `0.2.2`
- [ ] The tab bar shows Search, Overview, Activity and Settings
- [ ] Overview opens from its tab and its panels render (empty until a first
      sync has run)
- [ ] The sidebar shows the **Wise Analytics** group with the three dashboards

**CHANGELOG stub.** See `CHANGELOG.md` `[0.2.2]`.

---

### v0.3.0 — Home tab: balances, money in and out, recent transactions

**Ticket.** Requested by the operator on 2026-12-02: the plugin "looks boring",
and they expect "a home dashboard with summary of balance" and "recent
transactions with some toggles and search functionality". A mockup was agreed
the same day; this ships its shell on real data.

Evidence, from a live install on v0.2.2:

- There is no landing page. The page opens on **Search**, an empty box. The
  balance cards sit on the second tab, with four stat tiles that count rows.
- The Overview's money in/out is built from the activity feed, and that feed is
  parsed wrongly: an outgoing payment whose amount has a thousands separator
  is stored a thousand times too small, with direction `IN`. Statement lines carry the same payments correctly (signed
  amount, fee, running balance).
- Nothing shows a transaction as one thing. With `statement_type: FLAT` a
  payment is two lines (`TRANSFER-n` and `FEE-TRANSFER-n`) and a conversion is
  three (`BALANCE-n` debit, `FEE-BALANCE-n`, `BALANCE-n` credit).
- Wise returns an `attachment` object on a statement line (`note`, `items`, a
  link to the transaction on wise.com). It is stored in `raw_data` and shown
  nowhere. On the install checked, one line has a file and none has a note
  yet.
- `wise_balance_history` only starts on the day of the first sync, so a trend
  from it is empty for months. The statement's running balance goes back to
  the backfill start.

**Plan.**
1. `src/wise_analytics_home.py` — SQL builders over statement lines. One
   "movement" per payment: fee lines are folded into their parent and a
   conversion is one row (the debit side, with what it became). Money out
   counts the fee when Wise charged it as its own line.
2. Routes `GET /home` (reporting-currency total, the last 30 days, each
   balance with its 90-day running balance, 12 months by month, what needs
   attention, top recipients) and `GET /transactions` (search, in/out/
   conversions, currency, has/missing attachment or note, period, paging).
   Both `Depends(_require_analyst)`, all values parameterised.
3. `widget/WiseHome.tsx` — the mockup's layout on host theme tokens: summary
   strip, balance cards, 12-month chart, needs-attention list that filters the
   table, recipients, transactions table and a detail panel with note and
   attachment.
4. `dashboards/home.yaml`, one `navigation:` entry and `frontend.components`
   entry; Home is first, so it is the landing tab once setup is complete.
5. `tests/test_home_sql.py` + `tests/seed_home.sql` — invented data covering a
   flat payment with its fee line, a conversion triple, a deposit, a line with
   a file and one with a note.

Decisions:
- Amounts are converted with the latest synced rate into the configured
  reporting currency, and the page says so. There is one reporting currency;
  the mockup's currency switch is left out because rates are only synced
  towards it.
- No fallback to the activity feed when statements are unavailable (SCA): its
  amounts are not reliable (above). The page then shows balances and says why
  the rest is empty.
- The attached file itself is not available from the API. The page shows that
  a file exists and links to the transaction on wise.com when Wise supplies
  the link.
- Search, Overview and Activity are unchanged.

Not in this ticket: the activity-feed parsing fault, a category per
transaction, recipient email and bank details, a semantics file.

**Test plan.**

#### Before tagging
- [x] `tests/test_home_sql.py` passes on a throwaway Postgres with the two
      migrations: fee lines never appear as rows; a conversion is one row with
      its target amount; money out includes the separately charged fee; totals
      per filter equal a direct sum; search finds by name, reference, note and
      amount; missing-invoice and missing-note only list outgoing payments;
      paging; `%` and `_` typed in the search box match literally
- [x] Existing harnesses (`test_parsers`, `test_client`, `test_search_sql`) pass
- [x] `npm run typecheck`, `./build.sh`, the three bundle hygiene checks
- [x] Manifest validator, smoke test, preflight
- [x] The page rendered in a browser on real synced data: every section fills;
      a needs-attention row filters the table; search, each toggle and chip
      narrow it; a row opens the detail panel; Escape closes it; an account
      with no statement lines shows balances and the explanation

#### On a NousViz instance
- [ ] **Update** to v0.3.0; the tab bar is Home · Search · Overview ·
      Activity · Settings and the page lands on Home
- [ ] The total equals the sum of the balance cards' converted values
- [ ] A payment's amount, fee and reference match the same transaction on
      wise.com
- [ ] Add a note to a transaction in Wise, run a sync: the note appears in the
      row and the detail panel

**Found while building (2026-12-02).**
1. A statement line with no detail type was dropped by `NOT (detail_type =
   'CONVERSION' AND …)`: with a NULL the whole test is NULL. Now `IS DISTINCT
   FROM`. Caught by the two older fixture lines in `tests/seed.sql`.
2. `GET /statements` has answered 500 on every call since v0.1.0. Its query
   holds a literal `%` (`LIKE 'sca:%'`) and runs with an empty parameter
   tuple; psycopg2 formats the statement anyway and raises IndexError. Fixed
   (`%%`), and the route now shares one helper with `/home`. No dashboard or
   widget calls it, which is why nobody saw it.
3. Balances that hold money and have no statement line at all are listed
   under "needs attention" as not moved in the synced history.
4. Currency symbols use the long form (`CA$`, not `$`): three of this
   account's balances are dollars of different countries.
5. The browser check ran in headless Chrome on the built bundle with the
   real routes, against a copy of a live install's Wise tables in a
   throwaway Postgres, on the fixture data, and on a database with balances, no statement lines and an SCA
   block. It was not run inside a NousViz window.
6. Preflight warns that the semantic score is 0/100. Unchanged by this
   ticket; it needs its own.

**CHANGELOG stub.** See `CHANGELOG.md` `[0.3.0]`.

---

### v0.4.0 — Privacy mode: show the plugin without showing who you pay

**Ticket.** Requested by the operator on 2026-12-02: "I want to show the
plugin in action but it's got confidential company or personal names … it
would be nice to toggle and see that and emails, company names, ibans or any
other relevant confidential data to be covered up", with the toggle in
Settings.

Evidence (v0.3.0):

- Every page names counterparties: Home (transactions, last movement on each
  balance card, "where the money goes"), Search, the Activity tab's three
  tables and the Overview's transfers table. References, notes and Wise
  transaction numbers sit beside them.
- Nothing can hide them. A screenshot or a screen share shows who the account
  pays and what for.
- Four panels are declarative SQL (`dashboards/activity.yaml`,
  `dashboards/overview.yaml`). NousViz runs that SQL itself, so a switch that
  only lives in the plugin's Python would leave them unmasked.
- Emails, IBANs and bank details are stored in `raw_data` and are not sent to
  any page today. That has to stay true.

**Plan.**
1. State in the plugin's own table: `wise_sync_state` key `privacy` holds
   `{"on": true|false, "salt": "…"}`. It is there, not in plugin settings, so
   the SQL panels can read it too. The salt is random, made the first time
   the mode is switched on.
2. Masking happens on the server; with the mode on, real names never reach
   the browser.
   - A name becomes `Contact XXXX`: four hex digits of `md5(salt || name)`.
     The same name is the same contact on every page and after every sync, so
     totals per recipient, filters and "same name" history keep working.
   - References and notes become `Hidden` (a note still counts as a note).
   - Wise transaction numbers lose their digits, the link to wise.com is
     dropped, profile and jar names become generic.
   - Amounts, dates, currencies, fees and rates stay. Hiding those is not
     this ticket.
3. `src/wise_analytics_privacy.py`: the alias in Python and as a SQL
   expression, and the row maskers for the older routes.
   `wise_analytics_home.movements_sql(privacy)` masks inside the `ln` CTE, so
   search, filters and grouping only ever see masked text: typing a real name
   finds nothing, typing `Contact 7F3A` finds that contact.
4. Search tab: results are masked and the text box is not applied while the
   mode is on (it would answer "is this name in the account"). The date,
   amount, currency and direction filters still work, and the page says so.
5. The four SQL panels mask with a `CASE` on the same state row.
6. Switches: a **Privacy mode** switch at the top of Home, and a button on
   the Settings tab (`actions:`, `POST /privacy/toggle`). `GET /privacy`
   reports the state. A banner on Home and Search says when it is on.

Limits, stated on the Settings description and in the README:
- It covers this plugin's pages and routes. The tables still hold the real
  data, so anything else that reads them (a custom dashboard, SQL, an export,
  an AI agent) shows it.
- It is a presentation aid, not access control: anyone who can open the
  plugin can switch it off.

**Test plan.**

#### Before tagging
- [x] `tests/test_privacy.py`: the Python alias equals the SQL alias for
      plain, accented and padded names; a different salt gives different
      aliases; every masker removes every real string from its row
- [x] `tests/test_home_sql.py` with the mode on: no fixture name, reference,
      note or transaction number appears anywhere in `/transactions`,
      summary, recipients or balances; one name is one alias everywhere;
      searching a real name finds nothing; searching and filtering by the
      alias finds that contact's rows; totals are the same as with it off
- [x] Every route called with the mode on against the fixture data: no real
      name, reference, note, profile name or transaction number in any
      response body
- [x] The five SQL panels' queries run on Postgres with the mode on and off,
      and show no real name when on
- [x] Browser: switch on from Home, every section re-renders masked, the
      banner shows; a "needs attention" row still filters; a row opens the
      panel with `Hidden` reference and note and no Wise link; Search shows
      masked rows and the notice; switch off, real names return
- [x] Existing harnesses, typecheck, build, bundle hygiene, manifest
      validator, smoke test, preflight

#### On a NousViz instance
- [ ] **Update** to v0.4.0; Settings shows the **Privacy mode on / off**
      button and pressing it reports the new state
- [ ] With it on: Home, Search, Overview and Activity show `Contact XXXX`
      and `Hidden` where names, references and notes were
- [ ] With it off: everything reads as before

**Found while building (2026-12-02).**
1. Five SQL panels name someone, not four: the Overview's "Balance statement
   access" table shows the profile name. All five follow the switch.
2. A sweep of every route against a copy of a live install's data, with the
   mode on, found Wise's own profile number in `/balances`. Balance and
   profile numbers are now removed too (a balance gets its position in the
   list, which is all a page needs as a key). The same sweep confirms that
   account numbers and email addresses held in `raw_data` are sent by no
   route in either mode.
3. Blanking the digits of a search result's record id made every row's key
   the same (`TRANSFER-••••`), and React warned about duplicate keys. Row
   identifiers are now an opaque, unique stand-in.
4. A transaction with no counterparty took its label from the description,
   which can name someone. With the mode on it gets a plain label from
   Wise's type code ("Money Added", "EUR to USD").
5. The statement-block reason can be Wise's own error text, so it is not
   shown while the mode is on.
6. The browser check ran in headless Chrome on the built bundles with the
   real routes, on the fixture data and on a copy of a live install's data.
   Not run inside a NousViz window; the Settings button in particular is
   drawn by NousViz and was only exercised through its route.

**CHANGELOG stub.** See `CHANGELOG.md` `[0.4.0]`.

---

### v0.5.0 — Say what the data means

**Ticket.** The plugin stores eight tables and 105 columns and describes none
of them. The authoring kit's semantic score (the measure of how well a plugin
explains its data to an agent or to someone new) is 0 of 100: no `datasets:`
block, no `semantics.yaml`, no insights, no eval questions. Without them an
agent cannot tell that a payment is two statement lines (the amount and its
fee), that a conversion appears once on each balance, or that the activity
feed's amounts are display strings. It will add fees twice and count
conversions as money out.

Why now: the Home tab made the data worth asking questions about, and the
planned user score (how much context the account holder has added: notes,
invoices, tags) needs the fields it measures declared somewhere first.

**Plan.**
1. `datasets:` in `plugin.yaml`: a label, a type (fact, dimension, internal)
   and a description for each of the eight tables. Fact tables get a second
   paragraph of notes for agents: grain, what is safe to sum, how to join.
2. `semantics.yaml`: every column, the metrics the pages calculate with their
   formulas, and five context sections (entities, rules, glossary, sensitive,
   not in this data).
3. `user_context:` in `semantics.yaml`: the three things only the account
   holder can add (a note on a payment, an attached invoice, a tag on a
   contact), where each is added and how it is read. Declared only; the score
   built on it is the next ticket.
4. `insights.yaml`: cards for core's Insights page. They return counts,
   amounts and currencies, never a name, a reference or a note, because that
   page is outside this plugin's privacy mode.
5. `evals/questions.yaml`: questions an agent should get right, with the
   points a good answer must make.
6. `tests/test_semantics.py` keeps it complete: every created column
   described, every declared table in `datasets:`, every insight safe on an
   empty install, and each insight's SQL run as written on Postgres.

No table or page changes. One code fix found by the release checks:
`wise_analytics_home.py` could not be imported on its own since v0.4.0 (it
relied on the routes having put `src/` on the path first). The installed
plugin was not affected; the kit's smoke test was. It now adds the path
itself, as the sync and the routes do.

**Test plan.**

- [ ] `python tests/test_semantics.py` passes, including the insight SQL on
      Postgres against the Home seed and against an empty database.
- [ ] The kit's `semantic-score.py` reports 90 or more (0 before).
- [ ] The kit's `validate-manifest.py`, `smoke-test.sh` and `preflight.sh`
      pass. The other tests still pass.
- [ ] No real name, reference, amount, Wise id, email or account number in
      any new file.
- [ ] `git ls-remote --tags origin` shows `v0.5.0`; `plugin.yaml` matches.
- [ ] Operator: after Update, the plugin's page in the data catalog shows a
      description for each table.
- [ ] Operator: the Insights page lists the Wise cards. Any that fire show
      counts and amounts only.
- [ ] Operator: Home, Search, Overview and Activity load as before.

**CHANGELOG stub.** In `CHANGELOG.md` under `[0.5.0]`.

---

### v0.6.0 — Export to CSV

**Ticket.** Nothing in the plugin can be taken out of it. Home lists every
payment, receipt and conversion, searchable and filterable, but the only way
to hand that list to an accountant is to copy it off the screen 50 rows at a
time. A CSV export was asked for on this plugin and on the Float plugin
(2026-12-03): people need the data as a file, accountants especially.

What an accountant needs from a file, and what the page does not give:
- **Every row of the match**, not the first page.
- **Two views of the same money.** The page shows one row per movement: a
  payment with its fee, a conversion as one row. That is the right file for
  "what did we pay and to whom". For reconciling a currency against its
  balance it is the wrong one, because a conversion's arriving half is not a
  row. So there are two files: the movements as the page lists them, and
  every balance line with both sides of each conversion, where the amounts
  of one currency add up to the change in that balance.
- **Signed amounts, the fee in its own column, the currency on every row.**
- A file **Excel opens correctly**: UTF-8 with a byte-order mark, one
  header row, ISO dates, plain decimal amounts.

Two risks to design out:
- **Privacy mode.** With it on, the page shows aliases and hides references
  and notes. An export that ignored the switch would hand out exactly what
  the switch hides. Both files are built from the same masked rows as the
  page, so with the mode on a file holds aliases too, and its name says so.
- **Formulas.** A name, reference or note that starts with `=`, `+`, `-` or
  `@` is run as a formula by a spreadsheet when the file is opened. Text
  cells that start that way are written with a leading apostrophe.

**Plan.**
1. `src/wise_analytics_export.py`: SQL builders and the CSV writer, no SDK
   import, so they run in a test against a plain Postgres. Two exports:
   `transactions` (the Home list, same filters) and `lines` (every balance
   line for the period, both sides of a conversion, fee folded into its
   payment).
2. `src/wise_analytics_home.py`: the list's filter becomes one shared
   function, so the export cannot drift from what the page shows.
3. Route `GET /export?what=…` behind the same sign-in check as the page,
   answering `text/csv` as an attachment, never cached, capped at 100,000
   rows with a header that says when the cap was hit. It asks the same
   privacy switch as every other data route. Each export is written to the
   plugin's log (what, how many rows, whether masked), not its contents.
4. Widget: an **Export CSV** button on Home's transaction list.
5. `tests/test_export.py` against a real Postgres, privacy mode included.

**Test plan.**

- [ ] `tests/test_export.py` passes: the transaction file has exactly the
      rows the list counts, for every filter; a payment and its fee are one
      row; a conversion is one row in the first file and two in the second;
      in the second file the amounts of a currency add up to the sum of its
      statement lines; with privacy mode on neither file holds a real name,
      reference, note or description, and amounts are unchanged; a cell
      starting with `=` is neutralised; the file parses back with a CSV
      reader; an empty install gives a header row only; the row cap.
- [ ] The other test files still pass.
- [ ] The widget driven in a browser against the test database, through the
      plugin's real routes: the menu opens, each entry downloads a file with
      the expected name and rows, with privacy mode off and on, at desktop
      and phone width, with no console errors.
- [ ] `scripts/smoke-test.sh`, `validate-manifest.py` and `preflight.sh`
      pass; widget typecheck and build pass.
- [ ] No real name, reference, amount or account detail in any file.
- [ ] `git ls-remote --tags origin` shows `v0.6.0`; `plugin.yaml` matches.
- [ ] Operator: on Home, filter to "No invoice", press Export CSV → These
      transactions. The file opens in Excel or Google Sheets with one row
      per payment on screen, the same count as the list shows.
- [ ] Operator: switch privacy mode on and export again. The file shows
      "Contact …" where names were and "Hidden" for references and notes.
- [ ] Operator: no browser console errors; the rest of Home unchanged.

**CHANGELOG stub.** In `CHANGELOG.md` under `[0.6.0]`.

### Deferred — Write actions (not before the read side is trusted)

Deferred deliberately. Money-movement writes (`balance-movements`,
`transfers/{id}/payments`, `cancel`, `batch-groups`) are a different risk class
from analytics, and NousViz `actions:` buttons are pressable by anyone with
plugin access. Ships only after v0.1.0 is trusted, behind a separate
full-access-token credential field so an operator can run read-only.
