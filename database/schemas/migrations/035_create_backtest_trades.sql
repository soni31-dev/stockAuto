-- Migration 035: Create backtest_trades table for simulated trade storage
-- Story 15.2: Frozen Logic Engine with Zero Lookahead Bias

CREATE TABLE IF NOT EXISTS backtest_trades (
    id BIGSERIAL PRIMARY KEY,
    job_id UUID NOT NULL REFERENCES backtest_jobs(id) ON DELETE CASCADE,
    symbol VARCHAR(50) NOT NULL,
    timeframe VARCHAR(5) NOT NULL,
    direction VARCHAR(5) NOT NULL DEFAULT 'LONG',
    pattern_name VARCHAR(100),
    entry_price DOUBLE PRECISION NOT NULL,
    exit_price DOUBLE PRECISION,
    stop_loss DOUBLE PRECISION,
    quantity INTEGER NOT NULL DEFAULT 1,
    confidence_score DOUBLE PRECISION,
    entry_time TIMESTAMPTZ NOT NULL,
    exit_time TIMESTAMPTZ,
    exit_reason VARCHAR(50),
    pnl DOUBLE PRECISION,
    pnl_percent DOUBLE PRECISION,
    metadata JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_backtest_trades_job ON backtest_trades (job_id);
CREATE INDEX IF NOT EXISTS idx_backtest_trades_symbol ON backtest_trades (symbol);
CREATE INDEX IF NOT EXISTS idx_backtest_trades_pattern ON backtest_trades (pattern_name);
