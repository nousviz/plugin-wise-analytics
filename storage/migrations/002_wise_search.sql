-- 002_wise_search.sql
--
-- Adds a searchable text blob + full-text vector to the three record types a
-- payment can appear in. Columns and indexes only — no new tables — so this
-- migration does not need the nousviz_plugin GRANT that a new-table migration
-- would (a manually-applied new-table migration skips the grant and produces
-- runtime "permission denied"; column-adds are unaffected).
--
-- Why one blob per row rather than a separate search index table: the data is
-- already local and small, and an in-row column cannot drift from the record
-- it describes. A second table would need its own sync path and would go stale
-- the first time one of them failed.
--
-- `search_text` is written by the sync (deterministic, fully under our
-- control). `search_tsv` is GENERATED from it, so it is always consistent with
-- search_text and needs no trigger and no sync-side maintenance.
--
-- The two-argument `to_tsvector(regconfig, text)` form is IMMUTABLE, which is
-- what makes it legal in a generated column. The single-argument form is only
-- STABLE (it reads default_text_search_config) and would be rejected here.
--
-- 'simple' rather than 'english': no stemming. Financial text is dense with
-- proper nouns, references and codes where stemming actively hurts —
-- 'english' would index "Payoneer" as "payone" and "invoicing" as "invoic".

-- ── Activities ──────────────────────────────────────────────────────────────

ALTER TABLE wise_activities
    ADD COLUMN IF NOT EXISTS search_text TEXT;

ALTER TABLE wise_activities
    ADD COLUMN IF NOT EXISTS search_tsv tsvector
    GENERATED ALWAYS AS (to_tsvector('simple', coalesce(search_text, ''))) STORED;

CREATE INDEX IF NOT EXISTS idx_wise_activities_tsv
    ON wise_activities USING GIN (search_tsv);


-- ── Transfers ───────────────────────────────────────────────────────────────

ALTER TABLE wise_transfers
    ADD COLUMN IF NOT EXISTS search_text TEXT;

ALTER TABLE wise_transfers
    ADD COLUMN IF NOT EXISTS search_tsv tsvector
    GENERATED ALWAYS AS (to_tsvector('simple', coalesce(search_text, ''))) STORED;

CREATE INDEX IF NOT EXISTS idx_wise_transfers_tsv
    ON wise_transfers USING GIN (search_tsv);


-- ── Statement lines ─────────────────────────────────────────────────────────

ALTER TABLE wise_statement_lines
    ADD COLUMN IF NOT EXISTS search_text TEXT;

ALTER TABLE wise_statement_lines
    ADD COLUMN IF NOT EXISTS search_tsv tsvector
    GENERATED ALWAYS AS (to_tsvector('simple', coalesce(search_text, ''))) STORED;

CREATE INDEX IF NOT EXISTS idx_wise_statement_lines_tsv
    ON wise_statement_lines USING GIN (search_tsv);


-- ── Backfill ────────────────────────────────────────────────────────────────
-- On a fresh install these tables are empty and these statements are no-ops.
-- On an upgrade they matter: the sync only rewrites search_text for rows it
-- re-upserts, and the activity watermark means most historical rows are never
-- touched again. Without this backfill, everything synced before v0.2.0 would
-- be invisible to search forever.
--
-- These are one-off UPDATEs, not generated columns, so the immutability
-- restriction does not apply and timestamps can be formatted freely.

UPDATE wise_activities
   SET search_text = concat_ws(' ',
           title,
           description,
           type,
           status,
           direction,
           primary_amount_raw,
           secondary_amount_raw,
           primary_currency,
           secondary_currency,
           resource_type,
           resource_id,
           to_char(created_on AT TIME ZONE 'UTC', 'YYYY-MM-DD'),
           to_char(created_on AT TIME ZONE 'UTC', 'FMDay FMMonth YYYY')
       )
 WHERE search_text IS NULL;

UPDATE wise_transfers
   SET search_text = concat_ws(' ',
           reference,
           recipient_name,
           status,
           source_currency,
           target_currency,
           fee_currency,
           transfer_id::text,
           source_value::text,
           target_value::text,
           fee_value::text,
           to_char(created_on AT TIME ZONE 'UTC', 'YYYY-MM-DD'),
           to_char(created_on AT TIME ZONE 'UTC', 'FMDay FMMonth YYYY')
       )
 WHERE search_text IS NULL;

UPDATE wise_statement_lines
   SET search_text = concat_ws(' ',
           description,
           merchant_name,
           payment_reference,
           reference_number,
           line_type,
           detail_type,
           currency,
           amount_value::text,
           fee_value::text,
           to_char(line_date AT TIME ZONE 'UTC', 'YYYY-MM-DD'),
           to_char(line_date AT TIME ZONE 'UTC', 'FMDay FMMonth YYYY')
       )
 WHERE search_text IS NULL;
