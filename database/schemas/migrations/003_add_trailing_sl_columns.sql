-- Migration: Add trailing stop-loss columns to positions table
-- Story 4.6: Trailing Stop-Loss at 80% of Peak Profit

ALTER TABLE positions ADD COLUMN IF NOT EXISTS trailing_sl_active BOOLEAN DEFAULT FALSE;
ALTER TABLE positions ADD COLUMN IF NOT EXISTS peak_profit NUMERIC(12,4) DEFAULT 0;
ALTER TABLE positions ADD COLUMN IF NOT EXISTS initial_sl_distance NUMERIC(12,4);
