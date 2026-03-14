-- Migration 008: Create daily_watchlist table (Story 7.5)
-- This table stores the daily ranked watchlist produced by the composite scoring engine.

CREATE TABLE IF NOT EXISTS daily_watchlist (
    id SERIAL PRIMARY KEY,
    selection_date DATE NOT NULL,
    symbol VARCHAR(50) NOT NULL,
    rs_score INTEGER NOT NULL DEFAULT 0,
    liquidity_score INTEGER NOT NULL DEFAULT 0,
    atr_volatility_score INTEGER NOT NULL DEFAULT 0,
    market_cap_score INTEGER NOT NULL DEFAULT 0,
    market_cap_category VARCHAR(20),
    confidence_threshold_adjustment INTEGER NOT NULL DEFAULT 0,
    position_size_pct INTEGER NOT NULL DEFAULT 100,
    composite_score INTEGER NOT NULL DEFAULT 0,
    rank INTEGER NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(selection_date, symbol)
);

CREATE INDEX IF NOT EXISTS idx_daily_watchlist_date ON daily_watchlist(selection_date);
CREATE INDEX IF NOT EXISTS idx_daily_watchlist_symbol ON daily_watchlist(symbol);
CREATE INDEX IF NOT EXISTS idx_daily_watchlist_active ON daily_watchlist(selection_date, is_active);
