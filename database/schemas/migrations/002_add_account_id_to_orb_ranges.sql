-- Migration 002: Add account_id to orb_ranges table
-- Story 3A.4: Account-Scoped Database Schema Migration
-- Prerequisite: accounts table must exist (Story 3A.1)
--
-- ORB ranges are shared market observations (captured from shared market data WS).
-- account_id is added for future per-account flexibility but all rows
-- default to the primary account.
--
-- This migration is idempotent — safe to re-run.

-- Step 1: Add nullable account_id column (if not exists)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = 'orb_ranges'
          AND column_name = 'account_id'
    ) THEN
        ALTER TABLE orb_ranges ADD COLUMN account_id UUID;
    END IF;
END $$;

-- Step 2: Backfill existing rows with default "primary" account
UPDATE orb_ranges
SET account_id = (SELECT id FROM accounts WHERE account_name = 'primary' LIMIT 1)
WHERE account_id IS NULL;

-- Step 3: Add FK constraint (if not exists)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.table_constraints
        WHERE table_schema = current_schema()
          AND constraint_name = 'fk_orb_ranges_account'
          AND table_name = 'orb_ranges'
    ) THEN
        ALTER TABLE orb_ranges
            ADD CONSTRAINT fk_orb_ranges_account
            FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE SET NULL;
    END IF;
END $$;

-- Step 4: Add index for query performance (if not exists)
CREATE INDEX IF NOT EXISTS idx_orb_ranges_account_id ON orb_ranges(account_id);

-- Note: The existing UNIQUE(symbol, trade_date) constraint is NOT changed.
-- ORB ranges are market observations shared across accounts.
-- If per-account ORB tracking is needed in the future, the constraint
-- can be updated to UNIQUE(account_id, symbol, trade_date).
