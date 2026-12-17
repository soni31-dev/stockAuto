-- Undo migration 059. Nothing is lost: each row's scope goes to the
-- migration_archive schema, and re-applying 059 brings it back.
BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;
CREATE TABLE migration_archive.m059_audit_scope AS
    SELECT id, scope FROM audit_log;

ALTER TABLE audit_log DROP COLUMN scope;

DELETE FROM schema_migrations WHERE filename = '059_audit_scope.sql';
COMMIT;
