-- Migration 058: when an order entered SENDING, on the DATABASE's clock.
--
-- sent_after  how long after created_at (both from the database's NOW()) the
--             order entered SENDING: set in the same statement that writes
--             SENDING. created_at + sent_after is the moment of the send
--             attempt. The "never arrived" wait is measured from it, by the
--             database, so neither the app's clock nor the gap between
--             recording an order and sending it can shorten it.
--
-- Orders that already passed SENDING get updated_at - created_at: that is never
-- earlier than the real send, so an old row can only wait longer. Re-applying
-- after a downgrade brings back exactly what it archived instead.

BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;

ALTER TABLE order_intents ADD COLUMN sent_after INTERVAL;

DO $$ BEGIN
    IF to_regclass('migration_archive.m058_send_clock') IS NOT NULL THEN
        UPDATE order_intents i SET sent_after = a.sent_after
        FROM migration_archive.m058_send_clock a WHERE i.tag = a.tag;
        DROP TABLE migration_archive.m058_send_clock;
    ELSE
        UPDATE order_intents SET sent_after = updated_at - created_at WHERE status <> 'CREATED';
    END IF;
END $$;

COMMIT;
