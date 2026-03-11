-- Migration 001: Add account_id to audit_log table
-- Story 3A.4: Account-Scoped Database Schema Migration
-- Prerequisite: accounts table must exist (Story 3A.1)
--
-- This migration is idempotent — safe to re-run.

-- Step 1: Add nullable account_id column (if not exists)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = 'audit_log'
          AND column_name = 'account_id'
    ) THEN
        ALTER TABLE audit_log ADD COLUMN account_id UUID;
    END IF;
END $$;

-- Step 2: Backfill existing rows with default "primary" account
UPDATE audit_log
SET account_id = (SELECT id FROM accounts WHERE account_name = 'primary' LIMIT 1)
WHERE account_id IS NULL;

-- Step 3: Add FK constraint (if not exists)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.table_constraints
        WHERE table_schema = current_schema()
          AND constraint_name = 'fk_audit_log_account'
          AND table_name = 'audit_log'
    ) THEN
        ALTER TABLE audit_log
            ADD CONSTRAINT fk_audit_log_account
            FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE SET NULL;
    END IF;
END $$;

-- Step 4: Add index for query performance (if not exists)
CREATE INDEX IF NOT EXISTS idx_audit_log_account_id ON audit_log(account_id);
