-- Undo migration 060. Nothing is lost: each row's stop-loss type and limit go to
-- the migration_archive schema, and re-applying 060 brings them back.
BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;
CREATE TABLE migration_archive.m060_stop_order_type_limit AS
    SELECT id, sl_order_type, sl_limit_price FROM positions;

ALTER TABLE positions DROP COLUMN IF EXISTS sl_order_type;
ALTER TABLE positions DROP COLUMN IF EXISTS sl_limit_price;

DELETE FROM schema_migrations WHERE filename = '060_stop_order_type_limit.sql';
COMMIT;
