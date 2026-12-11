-- Migration 051: one trade per signal, and explicit paper-trade ownership.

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

-- Migrations run as postgres; the app connects as trading_user.
ALTER TABLE signal_claims OWNER TO trading_user;
