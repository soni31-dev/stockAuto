-- Migration 061: a symbol whose working stop-loss does not match its position.
--
-- The safety monitor (stop_watchdog) finds a stop-loss at FYERS LARGER than the
-- position FYERS shows held: if it triggered it would open the opposite position.
-- It cancels that stop (confirmed at FYERS first) and holds the symbol: no entry or
-- close is sent in it, and a stop-loss only as the state allows. The hold is a row
-- so it survives a restart and is in force before any order path runs; it is
-- cleared only on FYERS' word that the working stops cover exactly what is held,
-- and it lapses with the trading day (like an order in doubt).
--
--   OVERSIZED  detected; the cancel is not yet confirmed (a stop-loss is not sent)
--   NO_STOP    the oversized stop is confirmed cancelled; a stop-loss no larger
--              than held_quantity may be placed
--   REVERSED   the stop FILLED while it was being cancelled: the position may
--              now be the other way round; nothing at all is sent
--
-- Re-applying after a downgrade brings back exactly the holds it archived.

BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;

CREATE TABLE IF NOT EXISTS symbol_holds (
    account_id    UUID         NOT NULL,
    symbol        VARCHAR(50)  NOT NULL,
    state         VARCHAR(10)  NOT NULL CHECK (state IN ('OVERSIZED', 'NO_STOP', 'REVERSED')),
    stop_order_id VARCHAR(100),
    stop_quantity INTEGER,
    held_quantity INTEGER,
    why           TEXT         NOT NULL,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    PRIMARY KEY (account_id, symbol)
);

DO $$ BEGIN
    IF to_regclass('migration_archive.m061_symbol_holds') IS NOT NULL THEN
        INSERT INTO symbol_holds
            (account_id, symbol, state, stop_order_id, stop_quantity, held_quantity, why,
             created_at, updated_at)
        SELECT account_id, symbol, state, stop_order_id, stop_quantity, held_quantity, why,
               created_at, updated_at
        FROM migration_archive.m061_symbol_holds
        ON CONFLICT DO NOTHING;
        DROP TABLE migration_archive.m061_symbol_holds;
    END IF;
END $$;

COMMIT;
