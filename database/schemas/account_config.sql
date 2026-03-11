-- Per-Account Configuration Override Table
-- Story 3A.5: Per-Account Configuration System
-- Stores per-account overrides for parameters that can vary between accounts
-- Resolution: account_config overrides > system_config defaults (for per-account params only)

CREATE TABLE IF NOT EXISTS account_config (
    id SERIAL PRIMARY KEY,
    account_id UUID NOT NULL,
    parameter_name TEXT NOT NULL,
    parameter_value TEXT NOT NULL,
    data_type VARCHAR(20) NOT NULL CHECK (data_type IN ('int', 'float', 'bool', 'string', 'json')),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(account_id, parameter_name),
    FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE CASCADE
);

-- Index for fast lookups by account
CREATE INDEX IF NOT EXISTS idx_account_config_account_id ON account_config(account_id);

-- Add comments for documentation
COMMENT ON TABLE account_config IS 'Per-account configuration overrides for risk and capital parameters';
COMMENT ON COLUMN account_config.account_id IS 'FK to accounts.id — config has no value without its account';
COMMENT ON COLUMN account_config.parameter_name IS 'Must match a per-account parameter from system_config';
COMMENT ON COLUMN account_config.parameter_value IS 'Override value as string (cast based on data_type)';
COMMENT ON COLUMN account_config.data_type IS 'Type for casting: int, float, bool, string, json';

-- Create updated_at trigger (reuses existing trigger function)
CREATE TRIGGER update_account_config_updated_at
    BEFORE UPDATE ON account_config
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();
