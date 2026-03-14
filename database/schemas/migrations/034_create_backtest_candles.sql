-- Migration 034: Create backtest_candles table for historical data caching
-- Story 15.1: Historical Data Loader with Candle Reconstruction

CREATE TABLE IF NOT EXISTS backtest_candles (
    id BIGSERIAL PRIMARY KEY,
    symbol VARCHAR(50) NOT NULL,
    timeframe VARCHAR(5) NOT NULL DEFAULT '5M',
    timestamp TIMESTAMPTZ NOT NULL,
    open DOUBLE PRECISION NOT NULL,
    high DOUBLE PRECISION NOT NULL,
    low DOUBLE PRECISION NOT NULL,
    close DOUBLE PRECISION NOT NULL,
    volume BIGINT NOT NULL DEFAULT 0,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Unique constraint to prevent duplicate candles
CREATE UNIQUE INDEX IF NOT EXISTS idx_backtest_candles_unique
    ON backtest_candles (symbol, timeframe, timestamp);

-- Index for fast lookups by symbol and date range
CREATE INDEX IF NOT EXISTS idx_backtest_candles_symbol_ts
    ON backtest_candles (symbol, timestamp);

-- Index for cache check queries
CREATE INDEX IF NOT EXISTS idx_backtest_candles_symbol_tf_ts
    ON backtest_candles (symbol, timeframe, timestamp);
