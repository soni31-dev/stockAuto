-- Migration 062: what each live account carried into the trading day.
--
-- FYERS' positions can trail its trade book by a moment after a fill, so "what is held"
-- is worked out from what we know exactly: the net positions FYERS showed when the day
-- began (a snapshot, one row per account and IST day) plus today's net fills from the
-- trade book. The positions row is only a cross-check.
--
-- `positions` is a JSON object {symbol: signed net quantity}; an account that was flat at
-- the open has {} (the row itself says the snapshot was taken). `late` is true when it was
-- taken after trading had begun (a restart mid-day): then it is the positions minus that
-- day's trades so far. The same snapshot is written to the order journal (CARRIED line),
-- which is what is read when the database can't be.
--
-- Re-applying after a downgrade brings back exactly the snapshots it archived.

BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;

CREATE TABLE IF NOT EXISTS carried_in_snapshots (
    account_id UUID        NOT NULL,
    trade_date DATE        NOT NULL,
    positions  JSONB       NOT NULL DEFAULT '{}'::jsonb,
    late       BOOLEAN     NOT NULL DEFAULT FALSE,
    taken_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (account_id, trade_date)
);

DO $$ BEGIN
    IF to_regclass('migration_archive.m062_carried_in_snapshots') IS NOT NULL THEN
        INSERT INTO carried_in_snapshots (account_id, trade_date, positions, late, taken_at)
        SELECT account_id, trade_date, positions, late, taken_at
        FROM migration_archive.m062_carried_in_snapshots
        ON CONFLICT DO NOTHING;
        DROP TABLE migration_archive.m062_carried_in_snapshots;
    END IF;
END $$;

COMMIT;
