-- Story 7.3: Add ATR volatility filter columns to stock_selection_log
ALTER TABLE stock_selection_log ADD COLUMN IF NOT EXISTS atr_pct DECIMAL(8,4);
ALTER TABLE stock_selection_log ADD COLUMN IF NOT EXISTS atr_volatility_score INTEGER NOT NULL DEFAULT 0;
