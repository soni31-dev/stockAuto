-- Migration 047: Add exit_time and pnl columns to positions table
-- Required for Task 1: Live position exits via FYERS close orders

ALTER TABLE positions
    ADD COLUMN IF NOT EXISTS exit_time TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS pnl NUMERIC(12, 4);

-- Backfill exit_time from closed_at for existing rows
UPDATE positions
SET exit_time = closed_at
WHERE exit_time IS NULL AND closed_at IS NOT NULL;
