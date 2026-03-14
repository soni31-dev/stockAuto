-- Migration 009: Create backtest_jobs table
-- Story 14.7: Backtesting UI with Job Configuration and Results

CREATE TABLE IF NOT EXISTS backtest_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(200) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    config JSONB NOT NULL,
    results JSONB,
    error_message TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    completed_at TIMESTAMPTZ
);

-- Index on status for filtering active/completed jobs
CREATE INDEX IF NOT EXISTS idx_backtest_jobs_status ON backtest_jobs (status);

-- Index on created_at for ordering
CREATE INDEX IF NOT EXISTS idx_backtest_jobs_created_at ON backtest_jobs (created_at DESC);

-- Check constraint on status values
ALTER TABLE backtest_jobs ADD CONSTRAINT chk_backtest_job_status
    CHECK (status IN ('PENDING', 'RUNNING', 'COMPLETED', 'FAILED'));
