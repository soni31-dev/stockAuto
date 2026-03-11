-- Story 7.2: Add liquidity filter columns to stock_selection_log
ALTER TABLE stock_selection_log ADD COLUMN IF NOT EXISTS liquidity_turnover_cr DECIMAL(12,4);
ALTER TABLE stock_selection_log ADD COLUMN IF NOT EXISTS liquidity_score INTEGER NOT NULL DEFAULT 0;
