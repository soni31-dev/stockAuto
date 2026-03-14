-- Migration 037: Create paper_positions and paper_trades tables
-- Story 17.1: Paper Trading Mode with Realistic Fills and Slippage

CREATE TABLE IF NOT EXISTS paper_positions (
    id BIGSERIAL PRIMARY KEY,
    account_id INTEGER NOT NULL DEFAULT 1,
    symbol VARCHAR(50) NOT NULL,
    timeframe VARCHAR(5) NOT NULL,
    direction VARCHAR(5) NOT NULL DEFAULT 'LONG',
    quantity INTEGER NOT NULL,
    entry_price DOUBLE PRECISION NOT NULL,
    current_price DOUBLE PRECISION,
    stop_loss DOUBLE PRECISION,
    target_price DOUBLE PRECISION,
    confidence_score DOUBLE PRECISION,
    pattern_name VARCHAR(100),
    status VARCHAR(20) NOT NULL DEFAULT 'OPEN',
    entry_time TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    exit_time TIMESTAMPTZ,
    exit_price DOUBLE PRECISION,
    exit_reason VARCHAR(50),
    pnl DOUBLE PRECISION,
    pnl_percent DOUBLE PRECISION,
    slippage_applied DOUBLE PRECISION DEFAULT 0,
    fill_latency_ms INTEGER DEFAULT 0,
    metadata JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_paper_positions_account ON paper_positions (account_id);
CREATE INDEX IF NOT EXISTS idx_paper_positions_status ON paper_positions (status);
CREATE INDEX IF NOT EXISTS idx_paper_positions_symbol ON paper_positions (symbol);

-- Add paper_trading_mode to account config if not exists
INSERT INTO system_config (key, value, description, category)
VALUES ('paper_trading_mode', 'false', 'Enable paper trading mode globally', 'trading')
ON CONFLICT (key) DO NOTHING;
