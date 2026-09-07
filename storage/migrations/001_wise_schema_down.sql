-- 001_wise_schema_down.sql
--
-- Down companion to 001_wise_schema.sql. Core runs every *_down.sql in
-- REVERSE lexicographic order on "Uninstall with Remove data".
--
-- The filename convention is load-bearing: this MUST be
-- <NNN>_<base>_down.sql where <NNN>_<base>.sql is the up migration. Core
-- strips `_down.sql` to match `schema_migrations.filename`. A file named
-- bare `down.sql` is treated as a FORWARD migration and will drop these
-- tables at install time.
--
-- Drops mirror the creates in reverse order. Postgres would CASCADE the
-- indexes with DROP TABLE; they are listed explicitly so a partially
-- applied migration can still be unwound.

DROP TABLE IF EXISTS wise_sync_state;

DROP INDEX IF EXISTS idx_wise_rates_date;
DROP TABLE IF EXISTS wise_rates;

DROP INDEX IF EXISTS idx_wise_statement_lines_balance;
DROP INDEX IF EXISTS idx_wise_statement_lines_date;
DROP INDEX IF EXISTS uq_wise_statement_lines_ref;
DROP TABLE IF EXISTS wise_statement_lines;

DROP INDEX IF EXISTS idx_wise_transfers_status;
DROP INDEX IF EXISTS idx_wise_transfers_created;
DROP INDEX IF EXISTS idx_wise_transfers_profile;
DROP TABLE IF EXISTS wise_transfers;

DROP INDEX IF EXISTS idx_wise_activities_resource;
DROP INDEX IF EXISTS idx_wise_activities_currency;
DROP INDEX IF EXISTS idx_wise_activities_status;
DROP INDEX IF EXISTS idx_wise_activities_type;
DROP INDEX IF EXISTS idx_wise_activities_created;
DROP INDEX IF EXISTS idx_wise_activities_profile_created;
DROP TABLE IF EXISTS wise_activities;

DROP INDEX IF EXISTS idx_wise_balance_history_currency_date;
DROP INDEX IF EXISTS idx_wise_balance_history_date;
DROP TABLE IF EXISTS wise_balance_history;

DROP INDEX IF EXISTS idx_wise_balances_currency;
DROP INDEX IF EXISTS idx_wise_balances_profile;
DROP TABLE IF EXISTS wise_balances;

DROP INDEX IF EXISTS idx_wise_profiles_type;
DROP TABLE IF EXISTS wise_profiles;
