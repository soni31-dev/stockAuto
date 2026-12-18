-- Undo migration 061. Nothing is lost: the holds go to the migration_archive
-- schema, and re-applying 061 brings them back.
BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;
CREATE TABLE migration_archive.m061_symbol_holds AS SELECT * FROM symbol_holds;

DROP TABLE symbol_holds;

DELETE FROM schema_migrations WHERE filename = '061_symbol_holds.sql';
COMMIT;
