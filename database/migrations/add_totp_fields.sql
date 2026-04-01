-- Add TOTP auto-login fields to accounts table
ALTER TABLE accounts ADD COLUMN IF NOT EXISTS fyers_id VARCHAR(20) NOT NULL DEFAULT '';
ALTER TABLE accounts ADD COLUMN IF NOT EXISTS totp_secret_encrypted TEXT NOT NULL DEFAULT '';
ALTER TABLE accounts ADD COLUMN IF NOT EXISTS pin_encrypted TEXT NOT NULL DEFAULT '';
