-- Migration 007: Add market cap columns to stock_selection_log (Story 7.4)
ALTER TABLE stock_selection_log ADD COLUMN IF NOT EXISTS market_cap_cr DECIMAL(14,2);
ALTER TABLE stock_selection_log ADD COLUMN IF NOT EXISTS market_cap_category VARCHAR(20);
ALTER TABLE stock_selection_log ADD COLUMN IF NOT EXISTS market_cap_score INTEGER NOT NULL DEFAULT 0;
