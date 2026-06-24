-- Migration 046: scan_universe_mode config
--
-- Controls which symbol universe the daily scan uses:
--   '80'  = Nifty 50 (50) + curated F&O mid-caps (30) — default
--   '30'  = curated F&O mid-caps only
--
-- Toggled via POST /api/v1/paper-trading/toggle-universe or the dashboard UI.

INSERT INTO system_config
    (parameter_name, parameter_value, data_type, category, default_value, description)
VALUES
('scan_universe_mode', '80', 'string', 'paper_trading', '80',
 'Stock scan universe: "80" = Nifty50 + F&O midcaps (full), "30" = F&O midcaps only')
ON CONFLICT (parameter_name) DO NOTHING;
