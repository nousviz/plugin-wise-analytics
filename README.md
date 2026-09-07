# Wise — NousViz plugin

Multi-currency balances, cashflow, FX exposure and fee spend from a Wise
business account.

- **Slug:** `wise`
- **Repo:** `git@github.com:statsdroneadmin/plugin-wise.git`
- **Auth:** Wise Personal API Token (Bearer)
- **API:** Wise Platform API, calendar-versioned (`2026Q3` at time of writing)
- **Direction:** read-only — no route or sync call in this plugin moves money

---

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

Sync runs every 6 hours, incrementally, in the jobs-worker.

## Setup

1. Install via **Install from Git** using the SSH URL above.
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
Worth re-testing against a live token — if they do work, they are a v0.2.0
addition.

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
analytics. If write support is wanted it ships as v0.2.0 behind a separate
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

Vendored Wise API reference (gitignored) lives in `docs-wise-api/`, harvested
from `docs.wise.com` — the rendered docs site truncates under most fetchers,
so the raw pages were scraped to text. `docs-wise-api/scan_wise.py` regenerates
the token-scope table.

Tag before installing: NousViz pins to the latest semver tag, not to `main`.
