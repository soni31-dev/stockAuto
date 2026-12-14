-- Migration 056: a stop-loss's trigger only ever tightens.
--
-- trigger_price      what FYERS last confirmed (NULL: the price it was placed at)
-- trigger_attempted  the most protective trigger ever sent to FYERS for it,
--                    accepted or not: no later change may be weaker
-- trigger_unknown    a change was sent and its answer lost: no further change
--                    until FYERS shows the order's trigger again
-- cancel_unconfirmed it was cancelled (to make way for a close) and FYERS hasn't
--                    shown it ended: it may still fill. In doubt like UNKNOWN:
--                    not a live stop, its symbol blocked, listed for Resolve
--
-- Re-applying after a downgrade brings back what it archived.

BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;

ALTER TABLE order_intents ADD COLUMN trigger_price NUMERIC(12, 2);
ALTER TABLE order_intents ADD COLUMN trigger_attempted NUMERIC(12, 2);
ALTER TABLE order_intents ADD COLUMN trigger_unknown BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE order_intents ADD COLUMN cancel_unconfirmed BOOLEAN NOT NULL DEFAULT FALSE;

DO $$ BEGIN
    IF to_regclass('migration_archive.m056_triggers') IS NOT NULL THEN
        UPDATE order_intents i SET trigger_price = a.trigger_price,
            trigger_attempted = a.trigger_attempted, trigger_unknown = a.trigger_unknown,
            cancel_unconfirmed = a.cancel_unconfirmed
        FROM migration_archive.m056_triggers a WHERE i.tag = a.tag;
        DROP TABLE migration_archive.m056_triggers;
    END IF;
END $$;

COMMIT;
