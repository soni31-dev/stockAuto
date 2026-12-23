-- Undo migration 062. Nothing is lost: the snapshots go to the migration_archive
-- schema, and re-applying 062 brings them back.
BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;
CREATE TABLE migration_archive.m062_carried_in_snapshots AS SELECT * FROM carried_in_snapshots;

DROP TABLE carried_in_snapshots;

DELETE FROM schema_migrations WHERE filename = '062_carried_in_snapshots.sql';
COMMIT;
