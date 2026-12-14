-- Undo migration 056. Nothing is lost: the trigger state goes to the
-- migration_archive schema, and re-applying 056 brings it back.
BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;
CREATE TABLE migration_archive.m056_triggers AS
    SELECT tag, trigger_price, trigger_attempted, trigger_unknown, cancel_unconfirmed
    FROM order_intents WHERE trigger_price IS NOT NULL OR trigger_attempted IS NOT NULL
        OR trigger_unknown OR cancel_unconfirmed;

ALTER TABLE order_intents DROP COLUMN trigger_price;
ALTER TABLE order_intents DROP COLUMN trigger_attempted;
ALTER TABLE order_intents DROP COLUMN trigger_unknown;
ALTER TABLE order_intents DROP COLUMN cancel_unconfirmed;

DELETE FROM schema_migrations WHERE filename = '056_stop_trigger_state.sql';
COMMIT;
