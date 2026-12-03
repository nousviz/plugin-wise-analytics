# Wise Analytics — NousViz plugin

Search any payment in a Wise business account, plus multi-currency balances,
cashflow, FX exposure and fee spend.

- **Slug:** `wise-analytics`
- **Repo:** https://github.com/nousviz/plugin-wise-analytics
- **Auth:** Wise Personal API Token (Bearer)
- **API:** Wise Platform API, calendar-versioned (`2026Q3` at time of writing)
- **Direction:** read-only — no route or sync call in this plugin moves money

---

## Home

The landing tab: where the money is and what moved.

- The total across all balances in your reporting currency, with money in,
  money out, conversions and fees for the last 30 days.
- A card per balance: its last 90 days, its share of the total, its last
  movement.
- Money in and out by month for the last 12 months.
- **Needs attention** — payments with no invoice attached, payments with no
  note, balances that have not moved, what conversions cost. Each one filters
  the list below.
- **Transactions** — one row per payment (a payment and its fee, or the two
  sides of a conversion, are one row). Search by name, reference, note, amount
  or currency; filter by direction, currency and paperwork; click a row for
  the detail.

Notes and attachments come from Wise: write the note or attach the file on the
transaction in Wise, and it shows here after the next sync. The file itself is
not available through the API; the page shows that one exists.

Amounts in other currencies use the latest synced rate. Home needs balance
statements; where Wise does not provide them (see SCA below) it shows balances
only and says why.

## What the data means

The plugin describes its own data, so the data catalog, the Insights page and
any agent working on your instance read it correctly.

- `plugin.yaml`, `datasets:` — what each of the eight tables is, what one row
  is, what is safe to add up and how it joins.
- `semantics.yaml` — every column, the metrics the pages calculate, and the
  rules that stop wrong answers: a payment and its fee are two statement
  lines, a conversion appears once on each balance, the activity feed's
  amounts are display text, never add across currencies.
- `insights.yaml` — cards for the Insights page: payments with no invoice,
  payments with no note, idle money, costly conversions, a jump in spending,
  statements Wise is holding back, a sync that has stopped. They show counts,
  amounts and currencies only.
- `evals/questions.yaml` — questions an agent should get right, with the
  points a good answer makes.

`semantics.yaml` also lists, under `user_context`, what only you can add: a
note on a payment saying what it was for, an attached invoice, and (planned)
a tag on each contact. A payment with a note such as "commission for the
March referral programme" can be found and totalled later; one without
cannot.

## Privacy mode

For showing the plugin to someone else without showing who you pay. Switch it
on from the top of **Home**, or with **Privacy mode on / off** on the
**Settings** tab.

| With it on | You see |
|---|---|
| Names of people and companies | `Contact 7F3A` — the same contact on every page, so totals per recipient and filters still make sense |
| References and notes | `Hidden` |
| Wise transaction numbers | the kind with the digits blanked (`TRANSFER-••••`) |
| Link to the transaction on wise.com | removed |
| Profile and jar names, Wise's balance and profile numbers | generic or removed |
| Amounts, dates, currencies, fees, rates | unchanged |

The masking is done on the server, so with the mode on the real names are not
sent to the browser. Searching Home's transactions for a real name finds
nothing; searching for `Contact 7F3A` finds that contact. On the Search tab
the text box is not applied while the mode is on.

What it does not do:

- It covers this plugin's pages (Home, Search, Overview, Activity) and the
  CSV files exported from Home. The stored
  data is unchanged, so anything else that reads the tables — a custom
  dashboard, SQL, another tool's export, an AI agent — still sees the real names.
- It is not access control. Anyone who can open the plugin can switch it off.
- It does not hide amounts or balances.

## Export to CSV

**Export CSV** on Home's transaction list downloads a file a spreadsheet
opens directly. There are two, because they answer different questions.

| Entry | What is in the file | Use it for |
|---|---|---|
| These transactions | Exactly what the search, direction, currency, filters and period on screen match. One row per movement, as the page shows it: a payment with its fee, a conversion as one row. | What was paid, received and converted, and to whom. |
| Every balance line | Every line of every balance for the period, as Wise's statement has it: a fee is a row of its own and a conversion is two rows, one leaving a balance and one arriving in another. | Reconciling: the amounts of one currency add up to the change in that balance. |

- One header row, ISO dates (UTC), plain decimal amounts, signed: money in
  is positive, money out is negative. The fee has its own column.
- Every row names its currency. Total per currency, never across.
- The transaction file has a "Net in reporting currency" column, worked out
  as the page's net is (a conversion counts as zero), so it adds up to the
  figure under the list.
- **Privacy mode applies.** With it on, a file holds the same aliases as the
  page, references and notes read "Hidden", Wise's transaction numbers have
  their digits blanked, and the file's name ends in `-privacy`.
- A text cell that a spreadsheet would run as a formula (one that starts
  with `=`, `+`, `-` or `@`) is written with a leading apostrophe.
- A file stops at 100,000 rows and says so; narrow the period to get the
  rest.
- Each export is noted in the plugin's log (what, how many rows, whether
  masked), never its contents.

## Search

One box across every transaction, transfer and statement line — the same
payment is findable by its activity title, its transfer reference or its
statement merchant name.

| You type | It finds |
|---|---|
| `amazon` | anything mentioning Amazon, including partial words (`amaz`) |
| `"Amazon Web Services"` | that exact phrase only |
| `payment -amazon` | payments, excluding Amazon |
| `INV-2291` | that reference, across all three record types |
| `2026-03-14` or `March 2026` | records on that day or in that month |
| `1204.55` | records with that amount |

Plus filters for date range, amount range (matched on absolute value, so `500`
finds an outgoing `-500`), currency and direction.

Built on Postgres full-text (`websearch_to_tsquery`, `'simple'` config — no
stemming, because financial text is full of proper nouns and reference codes)
running alongside an ILIKE for partial words. Malformed input never errors.

## What it collects

| Table | Grain | Wise source |
|---|---|---|
| `wise_profiles` | one per profile | `GET /profiles` |
| `wise_balances` | one per balance (incl. Jars) | `GET /profiles/{id}/balances` |
| `wise_balance_history` | one per balance per day | accumulated locally |
| `wise_activities` | one per activity | `GET /profiles/{id}/activities` |
| `wise_transfers` | one per transfer | `GET /transfers/{id}` |
| `wise_statement_lines` | one per statement line | `statement.json` (SCA-gated) |
| `wise_rates` | one per pair per day | `GET /rates` |
| `wise_sync_state` | watermarks + SCA status | internal |

Activities, transfers and statement lines each carry a `search_text` column and
a generated `search_tsv` with a GIN index.

Sync runs every 6 hours, incrementally, in the jobs-worker.

## Setup

1. Install via **Install from Git** using the repository URL above.
2. In Wise: **Your Account → Connect and manage apps → API tokens → Add new
   token**. Complete 2-step verification. Copy the token — Wise shows it once.
3. NousViz **Settings** tab → paste the token → Save. The save hook probes the
   token immediately and names the profiles it can see.
4. **Test connection** → **Run sync**.

### Settings

| Field | Default | Notes |
|---|---|---|
| Personal API token | — | Secret. Encrypted at rest. |
| API base URL | `https://api.wise.com` | Sandbox is `https://api.wise-sandbox.com`. |
| API version | `2026Q3` | Wise bumps quarterly; breaking changes only at a bump. |
| First-sync backfill window (days) | `365` | Later syncs are incremental. |
| Statement line format | `FLAT` | `FLAT` puts fees on their own line; `COMPACT` folds them in. |
| Reporting currency | `USD` | Used for total funds and FX exposure. |

---

## Two things worth knowing before you install

### 1. Statements need SCA outside six countries

Wise protects `GET /balance-statements/.../statement.json` with Strong
Customer Authentication and exempts profiles registered in the **US, Canada,
Australia, New Zealand, Singapore and Malaysia**. A profile registered
elsewhere gets `403`, and that 403 cannot be satisfied with a personal API
token — the One Time Token / SCA-over-API flow Wise documents for it is a
partner-integration feature.

The plugin treats this as an expected state, not a failure:

- The sync completes green and records `SCA_REQUIRED` in `wise_sync_state`.
- **Test connection** says so in its toast.
- The Overview tab's "Balance statement access" panel names the affected
  profile and explains why.
- Every other dataset is built from the activity feed, which has no such
  restriction.

So: in an exempt country you get accounting-grade statement lines with fees,
running balances and exchange rates. Outside one, you get everything except
those lines.

### 2. Balance history starts the day you install

Wise exposes no historical-balance endpoint. The plugin snapshots balances on
every sync into `wise_balance_history`, so the balance-trend chart is empty on
day one and fills in from there. Transactions, by contrast, backfill to the
window you set.

---

## Scope: what a personal token can and cannot reach

Verified against Wise's per-endpoint security annotations, not the prose guide
— the two disagree, and the endpoint pages are authoritative. Full table in
[PLAN.md](PLAN.md).

**Reachable and used:** profiles, activities, balances, total funds, balance
capacity, balance statements (SCA permitting), transfer detail, transfer
payments, rates, currencies.

**Marked `UserToken` only, so unavailable:** recipient accounts (`/accounts`),
quotes, multi-currency-account details. Note this contradicts Wise's own
personal-token guide, which claims recipients and quotes are available.
Worth re-testing against a live token — if they do work, they are a
future addition.

**Partner-only (OAuth 2.0 + partnership agreement + mTLS), permanently out of
scope:** cards, card transactions, spend limits and controls, disputes, KYC
review, webhooks, simulations, payins, bulk settlement, direct debit, GPI
tracking.

**Write endpoints a personal token *can* reach but this plugin deliberately
does not call:** `POST /balance-movements` (currency conversion), `POST
/transfers/{id}/payments` (fund a transfer), `PUT /transfers/{id}/cancel`,
`POST /batch-groups`. See "Write actions" below.

---

## Write actions

Not implemented, on purpose. NousViz `actions:` buttons are pressable by
anyone with plugin access, and money movement is a different risk class from
analytics. If write support is wanted it ships as v0.3.0 behind a separate
full-access-token field, so an operator can keep running read-only.

---

## Development

```bash
# Widgets
cd widget && npm install && npm run typecheck && ./build.sh

# Bundle hygiene (all three must hold)
grep -c ReactCurrentDispatcher widget/dist/*.js    # 0
grep -c "/api/widget-runtime/" widget/dist/*.js    # >= 2 each
grep -Eoc 'from\s*"react"' widget/dist/*.js        # 0

# Release gates (scripts ship with the nousviz-plugin-authoring guide)
/path/to/nousviz-plugin-authoring/scripts/smoke-test.sh
/path/to/nousviz-plugin-authoring/scripts/preflight.sh
```

### Testing the search SQL

`src/wise_analytics_search.py` is a pure `(filters) -> (sql, params)` function, so the
riskiest SQL in the plugin runs against a throwaway Postgres with no
credentials, no NousViz runtime and no Wise account:

```bash
docker run -d --name wise_selftest -e POSTGRES_PASSWORD=test \
  -e POSTGRES_DB=wisetest -p 55433:5432 postgres:16
docker exec -i wise_selftest psql -U postgres -d wisetest \
  < storage/migrations/001_wise_schema.sql
docker exec -i wise_selftest psql -U postgres -d wisetest \
  < storage/migrations/002_wise_search.sql
# then seed rows and drive build_search_query() against it
```

Vendored Wise API reference (gitignored) lives in `docs-wise-api/`, harvested
from `docs.wise.com` — the rendered docs site truncates under most fetchers,
so the raw pages were scraped to text. `docs-wise-api/scan_wise.py` regenerates
the token-scope table.

Tag before installing: NousViz pins to the latest semver tag, not to `main`.

## License

MIT — see [LICENSE](LICENSE).
