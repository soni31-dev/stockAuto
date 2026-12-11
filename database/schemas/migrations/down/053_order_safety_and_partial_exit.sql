-- Undo migration 053. Trades are untouched; everything 053 stored moves to
-- the migration_archive schema, and re-applying 053 brings it back.
BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;
ALTER TABLE order_intents SET SCHEMA migration_archive;
ALTER TABLE quote_outages SET SCHEMA migration_archive;
ALTER TABLE symbol_halts SET SCHEMA migration_archive;

CREATE TABLE migration_archive.m053_settings AS
    SELECT account_id, mode FROM trading_settings WHERE partial_exit_1r;
CREATE TABLE migration_archive.m053_paper AS
    SELECT id, partial_exit_1r, earlier_exits FROM paper_positions
    WHERE partial_exit_1r OR earlier_exits IS NOT NULL;
CREATE TABLE migration_archive.m053_live AS
    SELECT id, partial_exit_1r, exit_fills FROM positions
    WHERE partial_exit_1r OR exit_fills IS NOT NULL;
CREATE TABLE migration_archive.m053_halts AS
    SELECT account_id, mode, halt_date, reason, net_pnl, loss_limit FROM trading_halts;

ALTER TABLE trading_settings DROP COLUMN partial_exit_1r;
ALTER TABLE paper_positions DROP COLUMN partial_exit_1r, DROP COLUMN earlier_exits;
ALTER TABLE positions DROP COLUMN partial_exit_1r, DROP COLUMN exit_fills;

-- 052 requires both numbers. Keep the halt (it must still stop trading) and
-- fill the unknown ones with 0; the archive has the truth.
UPDATE trading_halts SET net_pnl = COALESCE(net_pnl, 0), loss_limit = COALESCE(loss_limit, 0);
ALTER TABLE trading_halts ALTER COLUMN net_pnl SET NOT NULL;
ALTER TABLE trading_halts ALTER COLUMN loss_limit SET NOT NULL;
ALTER TABLE trading_halts DROP COLUMN reason;

DELETE FROM schema_migrations WHERE filename = '053_order_safety_and_partial_exit.sql';
COMMIT;
