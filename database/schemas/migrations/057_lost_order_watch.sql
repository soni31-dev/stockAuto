-- Migration 057: an order resolved as "never arrived" stays watched.
--
-- lost_watch  the user resolved this order as never arrived, and a stop-loss was
--             then placed on their word (after the wait, a clean FYERS read and a
--             second confirmation). It no longer holds the close slot, but it is
--             looked for at FYERS on every pass, for good: if it ever turns up
--             that is a CRITICAL alert, and the stop placed beside it is cancelled.
--
-- Re-applying after a downgrade brings back what it archived.

BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;

ALTER TABLE order_intents ADD COLUMN lost_watch BOOLEAN NOT NULL DEFAULT FALSE;

DO $$ BEGIN
    IF to_regclass('migration_archive.m057_lost_watch') IS NOT NULL THEN
        UPDATE order_intents i SET lost_watch = TRUE
        FROM migration_archive.m057_lost_watch a WHERE i.tag = a.tag;
        DROP TABLE migration_archive.m057_lost_watch;
    END IF;
END $$;

COMMIT;
