CREATE TABLE IF NOT EXISTS stock_selection_log (
    id SERIAL PRIMARY KEY,
    symbol VARCHAR(50) NOT NULL,
    selection_date DATE NOT NULL,
    rs_value DECIMAL(10,4),
    rs_score INTEGER NOT NULL DEFAULT 0,
    rs_rank INTEGER,
    liquidity_turnover_cr DECIMAL(12,4),
    liquidity_score INTEGER NOT NULL DEFAULT 0,
    atr_pct DECIMAL(8,4),
    atr_volatility_score INTEGER NOT NULL DEFAULT 0,
    market_cap_cr DECIMAL(14,2),
    market_cap_category VARCHAR(20),
    market_cap_score INTEGER NOT NULL DEFAULT 0,
    is_excluded BOOLEAN NOT NULL DEFAULT FALSE,
    exclusion_reason VARCHAR(100),
    calculated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_stock_selection_log_date ON stock_selection_log(selection_date);
CREATE UNIQUE INDEX IF NOT EXISTS idx_stock_selection_log_unique_symbol_date ON stock_selection_log(symbol, selection_date);
