-- Undo migration 058. Nothing is lost: each order's send moment goes to the
-- migration_archive schema, and re-applying 058 brings it back.
BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;
CREATE TABLE migration_archive.m058_send_clock AS
    SELECT tag, sent_after FROM order_intents;

ALTER TABLE order_intents DROP COLUMN sent_after;

DELETE FROM schema_migrations WHERE filename = '058_send_clock.sql';
COMMIT;
