-- Migration 014: Add partial exit columns to positions table (Story 10.2)
-- Idempotent: uses IF NOT EXISTS column check

ALTER TABLE positions ADD COLUMN IF NOT EXISTS partial_exit_qty INTEGER;
ALTER TABLE positions ADD COLUMN IF NOT EXISTS partial_exit_price NUMERIC(12,4);
ALTER TABLE positions ADD COLUMN IF NOT EXISTS partial_exit_time TIMESTAMPTZ;
