-- Undo migration 054. Orders are kept; their new statuses go to the
-- migration_archive schema, and re-applying 054 brings them back.
BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;
CREATE TABLE migration_archive.m054_intents AS
    SELECT tag, status, position_id FROM order_intents;

DROP INDEX one_active_close_per_position;
DROP INDEX one_active_close_per_symbol;
DROP INDEX idx_order_intents_open;
ALTER TABLE order_intents DROP CONSTRAINT order_intents_status_check;

ALTER TABLE order_intents ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0;
UPDATE order_intents SET
    attempts = CASE WHEN status = 'CREATED' THEN 0 ELSE 1 END,
    status = CASE status
        WHEN 'CREATED' THEN 'PENDING'
        WHEN 'SENDING' THEN 'UNKNOWN'
        WHEN 'ACCEPTED' THEN 'PLACED'
        WHEN 'CANCELLED' THEN 'DONE'
        WHEN 'FILLED' THEN 'DONE'
        WHEN 'RESOLVED' THEN 'DONE'
        ELSE status END;

ALTER TABLE order_intents DROP COLUMN position_id;
ALTER TABLE order_intents ALTER COLUMN status SET DEFAULT 'PENDING';
ALTER TABLE order_intents ADD CONSTRAINT order_intents_status_check CHECK (status IN (
    'PENDING', 'PLACED', 'REJECTED', 'NOT_PLACED', 'UNKNOWN', 'DONE'));
CREATE INDEX idx_order_intents_open ON order_intents (account_id, symbol)
    WHERE status IN ('PENDING', 'UNKNOWN', 'PLACED');

DELETE FROM schema_migrations WHERE filename = '054_order_state_machine.sql';
COMMIT;
