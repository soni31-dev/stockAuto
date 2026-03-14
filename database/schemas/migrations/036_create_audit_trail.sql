-- Migration 036: Create audit_trail table with immutability enforcement
-- Story 16.1: 5-Year Audit Trail with Immutable Logs

CREATE TABLE IF NOT EXISTS audit_trail (
    id BIGSERIAL PRIMARY KEY,
    timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    event_type VARCHAR(100) NOT NULL,
    symbol VARCHAR(50),
    account_id INTEGER,
    actor VARCHAR(100) NOT NULL DEFAULT 'system',
    decision_data JSONB NOT NULL DEFAULT '{}',
    metadata JSONB
);

-- Indexes for query filtering
CREATE INDEX IF NOT EXISTS idx_audit_trail_timestamp ON audit_trail (timestamp);
CREATE INDEX IF NOT EXISTS idx_audit_trail_event_type ON audit_trail (event_type);
CREATE INDEX IF NOT EXISTS idx_audit_trail_symbol ON audit_trail (symbol);
CREATE INDEX IF NOT EXISTS idx_audit_trail_account ON audit_trail (account_id);
CREATE INDEX IF NOT EXISTS idx_audit_trail_composite
    ON audit_trail (timestamp, event_type, symbol);

-- Immutability trigger: prevent UPDATE and DELETE on audit_trail
CREATE OR REPLACE FUNCTION prevent_audit_trail_modification()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Audit trail records are immutable. UPDATE and DELETE operations are not permitted.';
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_audit_trail_immutable_update ON audit_trail;
CREATE TRIGGER trg_audit_trail_immutable_update
    BEFORE UPDATE ON audit_trail
    FOR EACH ROW
    EXECUTE FUNCTION prevent_audit_trail_modification();

DROP TRIGGER IF EXISTS trg_audit_trail_immutable_delete ON audit_trail;
CREATE TRIGGER trg_audit_trail_immutable_delete
    BEFORE DELETE ON audit_trail
    FOR EACH ROW
    EXECUTE FUNCTION prevent_audit_trail_modification();
