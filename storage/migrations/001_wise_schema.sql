-- 001_wise_schema.sql
--
-- Schema for the Wise plugin. Eight tables, all `wise_` prefixed to match
-- `databases.postgres.table_prefix` in plugin.yaml.
--
-- Shape notes that are load-bearing:
--
--   * Wise IDs are int64 (profile 14575282, balance 200001, transfer ids).
--     BIGINT, not INTEGER.
--   * Activity IDs are opaque base64 strings, not numbers — TEXT.
--   * The activity feed returns amounts as DISPLAY STRINGS ("150 JPY"),
--     not structured numerics. The sync splits them; both the parsed
--     numeric and the original string are kept so a parse failure is
--     debuggable rather than silent.
--   * Money is NUMERIC(20,6). Wise settles some currencies to more than
--     2dp and applies fractional rates; FLOAT would drift.
--   * Every table keeps `raw_data JSONB` so a Wise response-field addition
--     (which Wise ships mid-version, without a version bump) is never lost
--     just because this schema didn't anticipate it.
--
-- Every CREATE here has a matching DROP in 001_wise_schema_down.sql.

-- ── Profiles ────────────────────────────────────────────────────────────────
-- One row per Wise profile the token can see. A business account commonly
-- exposes both a PERSONAL and one or more BUSINESS profiles.

CREATE TABLE IF NOT EXISTS wise_profiles (
    profile_id      BIGINT PRIMARY KEY,
    public_id       TEXT,
    user_id         BIGINT,
    type            TEXT,                          -- PERSONAL | BUSINESS
    full_name       TEXT,
    business_name   TEXT,
    email           TEXT,
    country_code    TEXT,                          -- drives the SCA-exemption check
    current_state   TEXT,                          -- HIDDEN | VISIBLE | DEACTIVATED
    created_on      TIMESTAMPTZ,
    raw_data        JSONB NOT NULL DEFAULT '{}'::jsonb,
    synced_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_wise_profiles_type ON wise_profiles (type);


-- ── Balances (current snapshot) ─────────────────────────────────────────────
-- One row per balance account. STANDARD = the spendable balance, one per
-- currency. SAVINGS = a Jar; several allowed per currency, so currency is
-- NOT unique here.

CREATE TABLE IF NOT EXISTS wise_balances (
    balance_id          BIGINT PRIMARY KEY,
    profile_id          BIGINT NOT NULL,
    currency            TEXT NOT NULL,
    type                TEXT,                      -- STANDARD | SAVINGS
    name                TEXT,                      -- set for Jars
    investment_state    TEXT,                      -- NOT_INVESTED | INVESTED | ...
    amount_value        NUMERIC(20, 6),            -- available to spend
    reserved_value      NUMERIC(20, 6),
    cash_value          NUMERIC(20, 6),
    total_worth_value   NUMERIC(20, 6),
    visible             BOOLEAN NOT NULL DEFAULT true,
    creation_time       TIMESTAMPTZ,
    modification_time   TIMESTAMPTZ,
    raw_data            JSONB NOT NULL DEFAULT '{}'::jsonb,
    synced_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_wise_balances_profile ON wise_balances (profile_id);
CREATE INDEX IF NOT EXISTS idx_wise_balances_currency ON wise_balances (currency);


-- ── Balance history ─────────────────────────────────────────────────────────
-- Wise exposes no historical-balance endpoint, so history is accumulated:
-- one row per balance per UTC day, written on every sync. PK on
-- (balance_id, as_of_date) makes repeated syncs on the same day an update,
-- not a duplicate — the last sync of the day wins.

CREATE TABLE IF NOT EXISTS wise_balance_history (
    balance_id          BIGINT NOT NULL,
    as_of_date          DATE NOT NULL,
    profile_id          BIGINT NOT NULL,
    currency            TEXT NOT NULL,
    type                TEXT,
    amount_value        NUMERIC(20, 6),
    total_worth_value   NUMERIC(20, 6),
    recorded_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (balance_id, as_of_date)
);

CREATE INDEX IF NOT EXISTS idx_wise_balance_history_date
    ON wise_balance_history (as_of_date);
CREATE INDEX IF NOT EXISTS idx_wise_balance_history_currency_date
    ON wise_balance_history (currency, as_of_date);


-- ── Activities ──────────────────────────────────────────────────────────────
-- The money-movement feed: GET /profiles/{id}/activities. This is the only
-- way to enumerate transfers — Wise ships no "list transfers" endpoint in
-- 2026Q3, Preview 2026Q4 or Legacy.
--
-- primary_amount_raw keeps Wise's own display string ("150 JPY"); the
-- parsed value and currency sit beside it. `direction` is derived by the
-- sync from the sign of the parsed amount.

CREATE TABLE IF NOT EXISTS wise_activities (
    activity_id             TEXT PRIMARY KEY,      -- opaque base64, not numeric
    profile_id              BIGINT NOT NULL,
    type                    TEXT,                  -- CARD_PAYMENT | TRANSFER | ...
    status                  TEXT,                  -- COMPLETED | IN_PROGRESS | ...
    title                   TEXT,                  -- HTML stripped by the sync
    description             TEXT,                  -- HTML stripped by the sync
    primary_amount_raw      TEXT,
    primary_amount          NUMERIC(20, 6),
    primary_currency        TEXT,
    secondary_amount_raw    TEXT,
    secondary_amount        NUMERIC(20, 6),
    secondary_currency      TEXT,
    direction               TEXT,                  -- IN | OUT | NEUTRAL
    resource_type           TEXT,
    resource_id             TEXT,                  -- transfer id when type=TRANSFER
    created_on              TIMESTAMPTZ,
    updated_on              TIMESTAMPTZ,
    raw_data                JSONB NOT NULL DEFAULT '{}'::jsonb,
    synced_at               TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_wise_activities_profile_created
    ON wise_activities (profile_id, created_on DESC);
CREATE INDEX IF NOT EXISTS idx_wise_activities_created ON wise_activities (created_on);
CREATE INDEX IF NOT EXISTS idx_wise_activities_type ON wise_activities (type);
CREATE INDEX IF NOT EXISTS idx_wise_activities_status ON wise_activities (status);
CREATE INDEX IF NOT EXISTS idx_wise_activities_currency ON wise_activities (primary_currency);
CREATE INDEX IF NOT EXISTS idx_wise_activities_resource
    ON wise_activities (resource_type, resource_id);


-- ── Transfers ───────────────────────────────────────────────────────────────
-- Detail for transfers discovered via the activity feed, fetched one at a
-- time from GET /transfers/{id}. This is where the real fee and rate live —
-- the activity feed does not carry them.

CREATE TABLE IF NOT EXISTS wise_transfers (
    transfer_id             BIGINT PRIMARY KEY,
    profile_id              BIGINT,
    status                  TEXT,
    reference               TEXT,
    source_currency         TEXT,
    source_value            NUMERIC(20, 6),
    target_currency         TEXT,
    target_value            NUMERIC(20, 6),
    rate                    NUMERIC(20, 10),
    fee_value               NUMERIC(20, 6),
    fee_currency            TEXT,
    target_account_id       BIGINT,
    recipient_name          TEXT,
    quote_id                TEXT,
    created_on              TIMESTAMPTZ,
    finished_on             TIMESTAMPTZ,
    raw_data                JSONB NOT NULL DEFAULT '{}'::jsonb,
    synced_at               TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_wise_transfers_profile ON wise_transfers (profile_id);
CREATE INDEX IF NOT EXISTS idx_wise_transfers_created ON wise_transfers (created_on);
CREATE INDEX IF NOT EXISTS idx_wise_transfers_status ON wise_transfers (status);


-- ── Statement lines ─────────────────────────────────────────────────────────
-- Accounting-grade lines from
-- GET /profiles/{id}/balance-statements/{balanceId}/statement.json
--
-- SCA-protected: profiles registered outside US/CA/AU/NZ/SG/MY get 403 and
-- this table stays empty. That is an expected state, not a failure — see
-- wise_sync_state.sca_status.
--
-- reference_number is Wise's own per-line identifier and is the natural key,
-- but it is not guaranteed present on every line type, so the PK is a
-- surrogate with a UNIQUE constraint on the natural key where it exists.

CREATE TABLE IF NOT EXISTS wise_statement_lines (
    id                      BIGSERIAL PRIMARY KEY,
    reference_number        TEXT,
    balance_id              BIGINT NOT NULL,
    profile_id              BIGINT NOT NULL,
    currency                TEXT NOT NULL,
    line_type               TEXT,                  -- CREDIT | DEBIT
    line_date               TIMESTAMPTZ,
    amount_value            NUMERIC(20, 6),
    amount_currency         TEXT,
    fee_value               NUMERIC(20, 6),
    fee_currency            TEXT,
    running_balance_value   NUMERIC(20, 6),
    exchange_rate           NUMERIC(20, 10),
    detail_type             TEXT,
    description             TEXT,
    merchant_name           TEXT,
    payment_reference       TEXT,
    raw_data                JSONB NOT NULL DEFAULT '{}'::jsonb,
    synced_at               TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_wise_statement_lines_ref
    ON wise_statement_lines (balance_id, reference_number)
    WHERE reference_number IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_wise_statement_lines_date
    ON wise_statement_lines (line_date);
CREATE INDEX IF NOT EXISTS idx_wise_statement_lines_balance
    ON wise_statement_lines (balance_id, line_date DESC);


-- ── Rates ───────────────────────────────────────────────────────────────────
-- Daily close rate per pair, from GET /rates. Used to express multi-currency
-- holdings in one reporting currency.

CREATE TABLE IF NOT EXISTS wise_rates (
    source_currency     TEXT NOT NULL,
    target_currency     TEXT NOT NULL,
    rate_date           DATE NOT NULL,
    rate                NUMERIC(20, 10) NOT NULL,
    fetched_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (source_currency, target_currency, rate_date)
);

CREATE INDEX IF NOT EXISTS idx_wise_rates_date ON wise_rates (rate_date);


-- ── Sync state ──────────────────────────────────────────────────────────────
-- Watermarks and per-profile SCA status. Schema-less by design.
--
-- Keys the sync writes:
--   last_sync                      {"rows_written": N, "finished_at": "..."}
--   activities:<profile_id>        {"watermark": "2026-09-01T00:00:00Z"}
--   statement:<balance_id>         {"watermark": "...", "status": "OK|SCA_REQUIRED"}
--   sca:<profile_id>               {"status": "OK|SCA_REQUIRED", "checked_at": "..."}

CREATE TABLE IF NOT EXISTS wise_sync_state (
    key         TEXT PRIMARY KEY,
    value       JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
