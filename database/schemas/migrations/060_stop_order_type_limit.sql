-- Migration 060: a live position records the stop-loss FYERS actually holds for it.
--
-- We send a stop-loss as SL-M (type 3, no limit). FYERS may turn it into a
-- stop-limit (type 4) with a limit about 1.5% below the trigger (seen in the
-- first live test). sl_order_type / sl_limit_price are what FYERS showed last;
-- the safety monitor re-reads them every cycle, since FYERS recomputes the limit
-- when the trigger moves. NULL = not read yet. Re-applying after a downgrade
-- brings back exactly what it archived.

BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;

ALTER TABLE positions ADD COLUMN IF NOT EXISTS sl_order_type SMALLINT;
ALTER TABLE positions ADD COLUMN IF NOT EXISTS sl_limit_price NUMERIC(12, 4);

DO $$ BEGIN
    IF to_regclass('migration_archive.m060_stop_order_type_limit') IS NOT NULL THEN
        UPDATE positions p SET sl_order_type = a.sl_order_type,
                               sl_limit_price = a.sl_limit_price
        FROM migration_archive.m060_stop_order_type_limit a WHERE p.id = a.id;
        DROP TABLE migration_archive.m060_stop_order_type_limit;
    END IF;
END $$;

COMMIT;
