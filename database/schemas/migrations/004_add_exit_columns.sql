-- Migration 004: Add exit tracking columns to positions table
-- Story 4.7: Time-Based Exit and Auto Square-Off

ALTER TABLE positions ADD COLUMN IF NOT EXISTS exit_price NUMERIC(12,4);
ALTER TABLE positions ADD COLUMN IF NOT EXISTS exit_reason VARCHAR(50);
