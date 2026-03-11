CREATE TABLE IF NOT EXISTS stock_selection_log (
    id SERIAL PRIMARY KEY,
    symbol VARCHAR(50) NOT NULL,
    selection_date DATE NOT NULL,
    rs_value DECIMAL(10,4),
    rs_score INTEGER NOT NULL DEFAULT 0,
    rs_rank INTEGER,
    liquidity_turnover_cr DECIMAL(12,4),
    liquidity_score INTEGER NOT NULL DEFAULT 0,
    is_excluded BOOLEAN NOT NULL DEFAULT FALSE,
    exclusion_reason VARCHAR(100),
    calculated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
CREATE INDEX idx_stock_selection_log_symbol ON stock_selection_log(symbol);
CREATE INDEX idx_stock_selection_log_date ON stock_selection_log(selection_date);
CREATE INDEX idx_stock_selection_log_symbol_date ON stock_selection_log(symbol, selection_date);
