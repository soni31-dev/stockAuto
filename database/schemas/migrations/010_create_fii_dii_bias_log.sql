-- Migration 010: Create fii_dii_bias_log table (Story 8.2)
-- Idempotent: safe to run multiple times

CREATE TABLE IF NOT EXISTS fii_dii_bias_log (
    id SERIAL PRIMARY KEY,
    bias_date DATE NOT NULL,
    fii_bias VARCHAR(20) NOT NULL,
    dii_bias VARCHAR(20) NOT NULL,
    combined_bias VARCHAR(20) NOT NULL,
    effective_bias VARCHAR(20) NOT NULL,
    fii_consecutive_days INTEGER NOT NULL DEFAULT 0,
    fii_cumulative_net_cr NUMERIC(14, 2),
    dii_consecutive_days INTEGER NOT NULL DEFAULT 0,
    dii_cumulative_net_cr NUMERIC(14, 2),
    is_confirmed BOOLEAN NOT NULL DEFAULT FALSE,
    error_reason VARCHAR(100),
    logged_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(bias_date)
);

CREATE INDEX IF NOT EXISTS idx_fii_dii_bias_log_date ON fii_dii_bias_log(bias_date);
