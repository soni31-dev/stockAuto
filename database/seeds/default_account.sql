-- Default "primary" account for backward compatibility
-- Ensures all existing tests pass without modification
-- Part of Epic 3A: Multi-Account Foundation

INSERT INTO accounts (account_name, broker, fyers_app_id, api_key_encrypted, api_secret_encrypted, capital_amount, is_active, auth_status)
VALUES ('primary', 'fyers', '', '', '', 0, TRUE, 'disconnected')
ON CONFLICT (account_name) DO NOTHING;
