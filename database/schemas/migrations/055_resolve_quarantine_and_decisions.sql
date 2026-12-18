-- Migration 055: a close the user resolved as "did not fill" keeps its slot,
-- and every Resolve and manual order is logged.
--
-- Re-applying after a downgrade brings back what it archived.

BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;

-- RESOLVED by the user as "did not fill", but FYERS' books can lag: until
-- FYERS shows that very order cancelled or rejected, or its day is over, it
-- may still be working. It keeps its position's close slot meanwhile.
ALTER TABLE order_intents ADD COLUMN quarantined BOOLEAN NOT NULL DEFAULT FALSE;

DROP INDEX one_active_close_per_position;
DROP INDEX one_active_close_per_symbol;
CREATE UNIQUE INDEX one_active_close_per_position ON order_intents (position_id)
    WHERE purpose = 'CLOSE'
      AND (status IN ('CREATED', 'SENDING', 'ACCEPTED', 'UNKNOWN') OR quarantined);
CREATE UNIQUE INDEX one_active_close_per_symbol ON order_intents (account_id, symbol)
    WHERE purpose = 'CLOSE'
      AND (status IN ('CREATED', 'SENDING', 'ACCEPTED', 'UNKNOWN') OR quarantined);

-- Who decided what, when, and what FYERS showed them at the time.
CREATE TABLE order_decisions (
    id SERIAL PRIMARY KEY,
    action VARCHAR(30) NOT NULL,        -- RESOLVE, MANUAL_CLOSE, MANUAL_STOP, TEST_ORDER
    choice VARCHAR(60) NOT NULL,
    tag VARCHAR(40),
    account_id VARCHAR(64),
    symbol VARCHAR(50),
    username VARCHAR(100) NOT NULL,
    fyers_shown JSONB,
    detail JSONB,
    decided_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_order_decisions_tag ON order_decisions (tag);

DO $$ BEGIN
    IF to_regclass('migration_archive.m055_quarantined') IS NOT NULL THEN
        UPDATE order_intents i SET quarantined = TRUE
        FROM migration_archive.m055_quarantined a WHERE i.tag = a.tag;
        DROP TABLE migration_archive.m055_quarantined;
    END IF;
    IF to_regclass('migration_archive.m055_decisions') IS NOT NULL THEN
        INSERT INTO order_decisions SELECT * FROM migration_archive.m055_decisions;
        PERFORM setval('order_decisions_id_seq',
                       GREATEST((SELECT MAX(id) FROM order_decisions), 1));
        DROP TABLE migration_archive.m055_decisions;
    END IF;
END $$;

COMMIT;
