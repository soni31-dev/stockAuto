-- Undo migration 063. Nothing is lost: the saved values go to the
-- migration_archive schema.
BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;
CREATE TABLE migration_archive.m063_trading_settings AS
    SELECT account_id, mode, target_r, trailing_enabled FROM trading_settings;
CREATE TABLE migration_archive.m063_paper_positions AS
    SELECT id, target_r, trailing_enabled, initial_sl_distance FROM paper_positions;
CREATE TABLE migration_archive.m063_positions AS
    SELECT id, target_r, trailing_enabled FROM positions;

ALTER TABLE trading_settings DROP COLUMN target_r, DROP COLUMN trailing_enabled;
ALTER TABLE paper_positions
    DROP COLUMN target_r, DROP COLUMN trailing_enabled, DROP COLUMN initial_sl_distance;
ALTER TABLE positions DROP COLUMN target_r, DROP COLUMN trailing_enabled;

DELETE FROM schema_migrations WHERE filename = '063_exit_settings.sql';
COMMIT;
