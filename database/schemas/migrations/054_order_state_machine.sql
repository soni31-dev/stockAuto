-- Migration 054: forward-only order statuses, and one active close per position.
--
-- Re-applying after a downgrade brings back what it archived.

BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;

ALTER TABLE order_intents DROP CONSTRAINT order_intents_status_check;
DROP INDEX idx_order_intents_open;
ALTER TABLE order_intents ALTER COLUMN status SET DEFAULT 'CREATED';

-- The position a close is for. (Closes of positions we have no row for, and
-- emergency exits, have none.)
ALTER TABLE order_intents ADD COLUMN position_id INTEGER
    REFERENCES positions(id) ON DELETE SET NULL;

-- Orders from before: anything unfinished may or may not exist at FYERS.
UPDATE order_intents SET status = CASE status
    WHEN 'PENDING' THEN 'UNKNOWN'
    WHEN 'PLACED' THEN 'ACCEPTED'
    WHEN 'NOT_PLACED' THEN 'CANCELLED'
    WHEN 'DONE' THEN 'RESOLVED'
    ELSE status END;
DO $$ BEGIN
    IF to_regclass('migration_archive.m054_intents') IS NOT NULL THEN
        UPDATE order_intents i SET status = a.status, position_id = p.id
        FROM migration_archive.m054_intents a LEFT JOIN positions p ON p.id = a.position_id
        WHERE i.tag = a.tag;
        DROP TABLE migration_archive.m054_intents;
    END IF;
END $$;

ALTER TABLE order_intents ADD CONSTRAINT order_intents_status_check CHECK (status IN (
    'CREATED', 'SENDING', 'ACCEPTED', 'REJECTED', 'UNKNOWN', 'FILLED', 'CANCELLED', 'RESOLVED'));
CREATE INDEX idx_order_intents_open ON order_intents (account_id, symbol)
    WHERE status IN ('CREATED', 'SENDING', 'ACCEPTED', 'UNKNOWN');

-- An order is never sent twice, so this counter is 0 or 1 at most; it is not
-- used any more.
ALTER TABLE order_intents DROP COLUMN attempts;

-- While one close is unfinished there can't be another: the second one would
-- sell shares that aren't there any more, i.e. open a position the other way.
CREATE UNIQUE INDEX one_active_close_per_position ON order_intents (position_id)
    WHERE purpose = 'CLOSE' AND status IN ('CREATED', 'SENDING', 'ACCEPTED', 'UNKNOWN');
-- The same for closes without a position row.
CREATE UNIQUE INDEX one_active_close_per_symbol ON order_intents (account_id, symbol)
    WHERE purpose = 'CLOSE' AND status IN ('CREATED', 'SENDING', 'ACCEPTED', 'UNKNOWN');

COMMIT;
