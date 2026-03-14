-- Broker Credentials Table
-- Stores encrypted API credentials for FYERS and Zerodha brokers
-- All sensitive data must be encrypted before storage using Fernet

CREATE TABLE IF NOT EXISTS credentials (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    broker_name TEXT NOT NULL CHECK (broker_name IN ('FYERS', 'ZERODHA')),
    api_key_encrypted TEXT NOT NULL,
    api_secret_encrypted TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    is_active BOOLEAN DEFAULT TRUE
);

-- Ensure only one active credential per broker (partial unique index)
CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_active_broker ON credentials(broker_name) WHERE is_active = TRUE;

-- Index for fast broker lookups
CREATE INDEX IF NOT EXISTS idx_credentials_broker ON credentials(broker_name);
CREATE INDEX IF NOT EXISTS idx_credentials_active ON credentials(is_active) WHERE is_active = TRUE;

-- Add comments for documentation
COMMENT ON TABLE credentials IS 'Encrypted broker API credentials for FYERS and Zerodha';
COMMENT ON COLUMN credentials.api_key_encrypted IS 'Fernet-encrypted API key';
COMMENT ON COLUMN credentials.api_secret_encrypted IS 'Fernet-encrypted API secret';
COMMENT ON COLUMN credentials.is_active IS 'Only one active credential per broker allowed';

-- Create updated_at trigger
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER update_credentials_updated_at
    BEFORE UPDATE ON credentials
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();
