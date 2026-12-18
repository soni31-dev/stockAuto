-- Undo migration 055. Nothing is lost: the quarantine flags and the decision
-- log go to the migration_archive schema, and re-applying 055 brings them back.
BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;
CREATE TABLE migration_archive.m055_quarantined AS
    SELECT tag FROM order_intents WHERE quarantined;
CREATE TABLE migration_archive.m055_decisions AS SELECT * FROM order_decisions;

DROP TABLE order_decisions;
DROP INDEX one_active_close_per_position;
DROP INDEX one_active_close_per_symbol;
ALTER TABLE order_intents DROP COLUMN quarantined;
CREATE UNIQUE INDEX one_active_close_per_position ON order_intents (position_id)
    WHERE purpose = 'CLOSE' AND status IN ('CREATED', 'SENDING', 'ACCEPTED', 'UNKNOWN');
CREATE UNIQUE INDEX one_active_close_per_symbol ON order_intents (account_id, symbol)
    WHERE purpose = 'CLOSE' AND status IN ('CREATED', 'SENDING', 'ACCEPTED', 'UNKNOWN');

DELETE FROM schema_migrations WHERE filename = '055_resolve_quarantine_and_decisions.sql';
COMMIT;
