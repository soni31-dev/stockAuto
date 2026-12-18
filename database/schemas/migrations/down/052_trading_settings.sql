-- Undo migration 052. Trades are untouched; settings, their history, halts and
-- each trade's charges/net P&L move to migration_archive, and re-applying 052
-- brings them back.
BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;
ALTER TABLE trading_settings SET SCHEMA migration_archive;
ALTER TABLE settings_audit SET SCHEMA migration_archive;   -- its sequence follows
ALTER TABLE trading_halts SET SCHEMA migration_archive;

CREATE TABLE migration_archive.m052_paper_costs AS
    SELECT id, charges, net_pnl FROM paper_positions
    WHERE charges IS NOT NULL OR net_pnl IS NOT NULL;
CREATE TABLE migration_archive.m052_live_costs AS
    SELECT id, charges, net_pnl FROM positions
    WHERE charges IS NOT NULL OR net_pnl IS NOT NULL;
ALTER TABLE paper_positions DROP COLUMN charges, DROP COLUMN net_pnl;
ALTER TABLE positions DROP COLUMN charges, DROP COLUMN net_pnl;

-- The old config page needs these editable again.
UPDATE system_config c SET is_editable = a.is_editable, description = a.description
FROM migration_archive.m052_system_config a WHERE c.parameter_name = a.parameter_name;
DROP TABLE migration_archive.m052_system_config;

DELETE FROM schema_migrations WHERE filename = '052_trading_settings.sql';
COMMIT;
