-- Migration 052: user-editable trading settings, loss-limit halts, net P&L.

-- Re-applying after a downgrade brings back what it archived.

BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;
DO $$
DECLARE t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY['trading_settings', 'settings_audit', 'trading_halts'] LOOP
        IF to_regclass('migration_archive.' || t) IS NOT NULL THEN
            EXECUTE format('ALTER TABLE migration_archive.%I SET SCHEMA public', t);
        END IF;
    END LOOP;
END $$;

-- One profile per account and mode. Deliberately not seeded: an account with
-- no saved profile opens no new trades.
CREATE TABLE IF NOT EXISTS trading_settings (
    account_id            UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    mode                  TEXT NOT NULL CHECK (mode IN ('PAPER', 'LIVE')),
    total_capital         NUMERIC(14,2) NOT NULL CHECK (total_capital > 0),
    max_capital_per_trade NUMERIC(14,2) NOT NULL CHECK (max_capital_per_trade > 0),
    min_trade_value       NUMERIC(14,2) NOT NULL CHECK (min_trade_value > 0),
    daily_loss_limit      NUMERIC(14,2) NOT NULL CHECK (daily_loss_limit > 0),
    max_risk_per_trade    NUMERIC(14,2) NOT NULL CHECK (max_risk_per_trade > 0),
    max_open_positions    INTEGER NOT NULL CHECK (max_open_positions > 0),
    max_trades_per_day    INTEGER NOT NULL CHECK (max_trades_per_day > 0),
    min_net_profit        NUMERIC(14,2) NOT NULL CHECK (min_net_profit > 0),
    min_net_rr            NUMERIC(6,2)  NOT NULL CHECK (min_net_rr > 0),
    confidence_threshold  INTEGER NOT NULL CHECK (confidence_threshold BETWEEN 0 AND 100),
    updated_by            TEXT NOT NULL,
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (account_id, mode),
    CHECK (max_capital_per_trade <= total_capital),
    CHECK (min_trade_value <= max_capital_per_trade),
    CHECK (daily_loss_limit < total_capital),
    CHECK (max_risk_per_trade <= daily_loss_limit)
);

-- Append-only. No FK: the trail outlives a deleted account.
CREATE TABLE IF NOT EXISTS settings_audit (
    id          BIGSERIAL PRIMARY KEY,
    account_id  UUID NOT NULL,
    mode        TEXT NOT NULL,
    field       TEXT NOT NULL,
    old_value   TEXT,               -- NULL on the first save
    new_value   TEXT NOT NULL,
    changed_by  TEXT NOT NULL,
    changed_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_settings_audit_account
    ON settings_audit (account_id, changed_at DESC);

-- "Trading stopped for today". Keyed by IST date, so it expires by itself.
CREATE TABLE IF NOT EXISTS trading_halts (
    account_id  UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    mode        TEXT NOT NULL CHECK (mode IN ('PAPER', 'LIVE')),
    halt_date   DATE NOT NULL,
    net_pnl     NUMERIC(14,2) NOT NULL,
    loss_limit  NUMERIC(14,2) NOT NULL,
    halted_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (account_id, mode, halt_date)
);

ALTER TABLE paper_positions ADD COLUMN IF NOT EXISTS charges DOUBLE PRECISION;
ALTER TABLE paper_positions ADD COLUMN IF NOT EXISTS net_pnl DOUBLE PRECISION;
ALTER TABLE positions ADD COLUMN IF NOT EXISTS charges NUMERIC(12,2);
ALTER TABLE positions ADD COLUMN IF NOT EXISTS net_pnl NUMERIC(12,2);

DO $$ BEGIN
    IF to_regclass('migration_archive.m052_paper_costs') IS NOT NULL THEN
        UPDATE paper_positions p SET charges = c.charges, net_pnl = c.net_pnl
        FROM migration_archive.m052_paper_costs c WHERE p.id = c.id;
        UPDATE positions p SET charges = c.charges, net_pnl = c.net_pnl
        FROM migration_archive.m052_live_costs c WHERE p.id = c.id;
        DROP TABLE migration_archive.m052_paper_costs, migration_archive.m052_live_costs;
    END IF;
END $$;

-- Backfill past trades at the default rates (backend/core/charges.py).
UPDATE paper_positions SET charges = c.charges, net_pnl = ROUND((pnl - c.charges)::numeric, 2)
FROM (
    SELECT id, ROUND((1.18 * (LEAST(20, buy * 0.0003) + LEAST(20, sell * 0.0003)
                              + (buy + sell) * 0.0000297)
                      + sell * 0.00025 + (buy + sell) * 0.000001 + buy * 0.00003)::numeric, 2) AS charges
    FROM (SELECT id,
                 quantity * CASE WHEN direction = 'LONG' THEN entry_price ELSE exit_price END AS buy,
                 quantity * CASE WHEN direction = 'LONG' THEN exit_price ELSE entry_price END AS sell
          FROM paper_positions WHERE status = 'CLOSED' AND exit_price IS NOT NULL) legs
) c
WHERE paper_positions.id = c.id AND paper_positions.pnl IS NOT NULL
  AND paper_positions.charges IS NULL;

UPDATE positions SET charges = c.charges, net_pnl = ROUND((pnl - c.charges)::numeric, 2)
FROM (
    SELECT id, ROUND((1.18 * (LEAST(20, buy * 0.0003) + LEAST(20, sell * 0.0003)
                              + (buy + sell) * 0.0000297)
                      + sell * 0.00025 + (buy + sell) * 0.000001 + buy * 0.00003)::numeric, 2) AS charges
    FROM (SELECT id,
                 quantity * CASE WHEN direction = 'LONG' THEN entry_price ELSE exit_price END AS buy,
                 quantity * CASE WHEN direction = 'LONG' THEN exit_price ELSE entry_price END AS sell
          FROM positions WHERE status = 'CLOSED' AND exit_price IS NOT NULL) legs
) c
WHERE positions.id = c.id AND positions.pnl IS NOT NULL AND positions.charges IS NULL;

-- These no longer do anything; stop the config page from offering them.
CREATE TABLE IF NOT EXISTS migration_archive.m052_system_config AS
    SELECT parameter_name, is_editable, description FROM system_config
    WHERE parameter_name IN (
        'paper_capital', 'live_capital', 'live_max_position_value', 'live_daily_loss_cap',
        'live_min_confidence', 'daily_drawdown_enabled', 'daily_drawdown_loss_pct',
        'daily_drawdown_warning_pct');
UPDATE system_config
SET is_editable = FALSE, description = 'No longer used: see Trading Settings'
WHERE parameter_name IN (
    'paper_capital', 'live_capital', 'live_max_position_value', 'live_daily_loss_cap',
    'live_min_confidence', 'daily_drawdown_enabled', 'daily_drawdown_loss_pct',
    'daily_drawdown_warning_pct');

ALTER TABLE trading_settings OWNER TO trading_user;
ALTER TABLE settings_audit OWNER TO trading_user;
ALTER TABLE trading_halts OWNER TO trading_user;

COMMIT;
