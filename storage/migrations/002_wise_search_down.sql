-- 002_wise_search_down.sql
--
-- Down companion to 002_wise_search.sql. Core runs *_down.sql files in
-- REVERSE lexicographic order on "Uninstall with Remove data", so this runs
-- before 001_wise_schema_down.sql drops the tables outright.
--
-- Dropping the generated tsvector column before its source column: Postgres
-- would refuse to drop search_text while a generated column depends on it.

DROP INDEX IF EXISTS idx_wise_statement_lines_tsv;
ALTER TABLE IF EXISTS wise_statement_lines DROP COLUMN IF EXISTS search_tsv;
ALTER TABLE IF EXISTS wise_statement_lines DROP COLUMN IF EXISTS search_text;

DROP INDEX IF EXISTS idx_wise_transfers_tsv;
ALTER TABLE IF EXISTS wise_transfers DROP COLUMN IF EXISTS search_tsv;
ALTER TABLE IF EXISTS wise_transfers DROP COLUMN IF EXISTS search_text;

DROP INDEX IF EXISTS idx_wise_activities_tsv;
ALTER TABLE IF EXISTS wise_activities DROP COLUMN IF EXISTS search_tsv;
ALTER TABLE IF EXISTS wise_activities DROP COLUMN IF EXISTS search_text;
