-- Migration 048: Create audit_log table
--
-- The audit_log table was created ad-hoc on the production server and never
-- captured in a schema file — migration 001 only ALTERs it to add account_id.
-- Fresh environments therefore came up without it. This migration creates the
-- table in its current production shape (account_id included, so 001 is a
-- no-op afterwards) and is safe to re-run on servers that already have it.

CREATE TABLE IF NOT EXISTS audit_log (
    id                   SERIAL PRIMARY KEY,
    account_id           UUID REFERENCES accounts(id) ON DELETE SET NULL,
    event_type           VARCHAR(100) NOT NULL,
    event_description    TEXT NOT NULL,
    decision_reasoning   TEXT,
    pattern_detected     VARCHAR(100),
    confidence_score     INTEGER,
    all_dimension_scores JSONB,
    trade_executed       BOOLEAN DEFAULT FALSE,
    symbol               VARCHAR(50),
    timeframe            VARCHAR(10),
    logged_at            TIMESTAMPTZ DEFAULT NOW()
);

-- Run as a superuser and the app role would be locked out of its own table,
-- so pin ownership explicitly rather than relying on the invoking role.
ALTER TABLE audit_log OWNER TO trading_user;
ALTER SEQUENCE audit_log_id_seq OWNER TO trading_user;

CREATE INDEX IF NOT EXISTS idx_audit_log_account_id ON audit_log (account_id);
CREATE INDEX IF NOT EXISTS idx_audit_log_event_type ON audit_log (event_type);
CREATE INDEX IF NOT EXISTS idx_audit_log_symbol     ON audit_log (symbol);
CREATE INDEX IF NOT EXISTS idx_audit_log_logged_at  ON audit_log (logged_at);
