CREATE TABLE IF NOT EXISTS market_regime_log (
    id SERIAL PRIMARY KEY,
    symbol VARCHAR(50) NOT NULL,
    regime VARCHAR(20) NOT NULL,
    adx_value DECIMAL(10,4),
    vwap_consistency_pct DECIMAL(10,4),
    atr_value DECIMAL(10,4),
    atr_avg DECIMAL(10,4),
    logged_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_market_regime_log_symbol ON market_regime_log(symbol);
CREATE INDEX IF NOT EXISTS idx_market_regime_log_logged_at ON market_regime_log(logged_at);
