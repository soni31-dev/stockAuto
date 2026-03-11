-- Accounts Table
-- Stores broker account details for up to 5 FYERS accounts
-- Credentials encrypted with Fernet before storage
-- Part of Epic 3A: Multi-Account Foundation

CREATE TABLE IF NOT EXISTS accounts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    account_name VARCHAR(100) NOT NULL UNIQUE,
    broker TEXT NOT NULL DEFAULT 'fyers' CHECK (broker IN ('fyers')),
    fyers_app_id TEXT NOT NULL DEFAULT '',
    api_key_encrypted TEXT NOT NULL DEFAULT '',
    api_secret_encrypted TEXT NOT NULL DEFAULT '',
    refresh_token_encrypted TEXT NOT NULL DEFAULT '',
    capital_amount NUMERIC(15, 2) NOT NULL DEFAULT 0,
    is_active BOOLEAN NOT NULL DEFAULT FALSE,
    auth_status TEXT NOT NULL DEFAULT 'disconnected' CHECK (auth_status IN ('disconnected', 'connected', 'error')),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Indexes for fast lookups
CREATE INDEX IF NOT EXISTS idx_accounts_active ON accounts(is_active) WHERE is_active = TRUE;
CREATE INDEX IF NOT EXISTS idx_accounts_broker ON accounts(broker);
CREATE INDEX IF NOT EXISTS idx_accounts_auth_status ON accounts(auth_status);

-- Add comments for documentation
COMMENT ON TABLE accounts IS 'FYERS broker accounts for multi-account trading (max 5)';
COMMENT ON COLUMN accounts.account_name IS 'Unique human-readable account name (max 100 chars)';
COMMENT ON COLUMN accounts.broker IS 'Broker type (currently fyers only)';
COMMENT ON COLUMN accounts.fyers_app_id IS 'FYERS application ID for API access';
COMMENT ON COLUMN accounts.api_key_encrypted IS 'Fernet-encrypted API key';
COMMENT ON COLUMN accounts.api_secret_encrypted IS 'Fernet-encrypted API secret';
COMMENT ON COLUMN accounts.refresh_token_encrypted IS 'Fernet-encrypted FYERS refresh token for automated auth';
COMMENT ON COLUMN accounts.capital_amount IS 'Total trading capital for this account';
COMMENT ON COLUMN accounts.is_active IS 'Whether account is actively trading';
COMMENT ON COLUMN accounts.auth_status IS 'Current auth state: disconnected, connected, error';

-- Reuse existing trigger function from credentials.sql
CREATE TRIGGER update_accounts_updated_at
    BEFORE UPDATE ON accounts
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();
