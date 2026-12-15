-- Undo migration 057. Nothing is lost: which orders were being watched goes to
-- the migration_archive schema, and re-applying 057 brings it back.
BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;
CREATE TABLE migration_archive.m057_lost_watch AS
    SELECT tag FROM order_intents WHERE lost_watch;

ALTER TABLE order_intents DROP COLUMN lost_watch;

DELETE FROM schema_migrations WHERE filename = '057_lost_order_watch.sql';
COMMIT;
