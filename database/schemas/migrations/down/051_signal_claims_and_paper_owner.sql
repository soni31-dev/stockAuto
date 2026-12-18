-- Undo migration 051. Trades are untouched; signal claims and each paper
-- trade's owner move to migration_archive, and re-applying 051 brings them back.
BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;
ALTER TABLE signal_claims SET SCHEMA migration_archive;
CREATE TABLE migration_archive.m051_paper_owner AS
    SELECT id, owner_account_id FROM paper_positions WHERE owner_account_id IS NOT NULL;
ALTER TABLE paper_positions DROP COLUMN owner_account_id;

DELETE FROM schema_migrations WHERE filename = '051_signal_claims_and_paper_owner.sql';
COMMIT;
