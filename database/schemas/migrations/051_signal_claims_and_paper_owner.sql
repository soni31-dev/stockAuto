-- Migration 051: one trade per signal, and explicit paper-trade ownership.

-- Re-applying after a downgrade brings back what it archived.

BEGIN;

DO $$ BEGIN
    IF to_regclass('migration_archive.signal_claims') IS NOT NULL THEN
        ALTER TABLE migration_archive.signal_claims SET SCHEMA public;
    END IF;
END $$;

-- A signal (mode + symbol + timeframe + pattern + direction + candle time) is
-- claimed here before it is traded. The primary key makes the claim atomic
-- across restarts, retries and processes.
CREATE TABLE IF NOT EXISTS signal_claims (
    signal_key TEXT PRIMARY KEY,
    claimed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- paper_positions.account_id is a legacy INTEGER always set to 1; accounts.id
-- is a UUID. Record the real account. NULL = trade predates this column.
ALTER TABLE paper_positions ADD COLUMN IF NOT EXISTS owner_account_id UUID
    REFERENCES accounts(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS idx_paper_positions_owner
    ON paper_positions (owner_account_id);

DO $$ BEGIN
    IF to_regclass('migration_archive.m051_paper_owner') IS NOT NULL THEN
        UPDATE paper_positions p SET owner_account_id = o.owner_account_id
        FROM migration_archive.m051_paper_owner o
        JOIN accounts a ON a.id = o.owner_account_id
        WHERE p.id = o.id;
        DROP TABLE migration_archive.m051_paper_owner;
    END IF;
END $$;

-- Migrations run as postgres; the app connects as trading_user.
ALTER TABLE signal_claims OWNER TO trading_user;

COMMIT;
