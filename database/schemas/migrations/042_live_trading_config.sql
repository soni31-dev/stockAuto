-- Migration 042: Live trading configuration.
--
-- Live trading is OFF by default. To activate, an operator MUST flip
-- live_trading_enabled to 'true' AND must have already verified:
--   * Broker account funded
--   * Sufficient paper-trading track record (success criteria green)
--   * Kill switch in healthy state
--
-- All limits below are deliberately conservative for the first weeks of
-- live trading. Tighten or loosen via the Configuration UI as confidence
-- grows.

INSERT INTO system_config
    (parameter_name, parameter_value, data_type, category, default_value, description)
VALUES
-- Master switch — MUST be true for any real-money trade to fire.
('live_trading_enabled', 'false', 'bool', 'live_trading', 'false',
 'Master switch — when false, the scan only writes paper positions. When true, real broker orders are placed.'),

-- Confidence floor for live (stricter than paper's 50)
('live_min_confidence', '60', 'int', 'live_trading', '60',
 'Minimum 6-dim confidence score for a live trade'),

-- Per-trade position-value cap (in INR)
('live_max_position_value', '50000', 'float', 'live_trading', '50000',
 'Maximum INR notional per single live trade'),

-- Daily realised-loss cap (in INR; positive number = loss threshold)
('live_daily_loss_cap', '5000', 'float', 'live_trading', '5000',
 'Halt new live entries once today realised P&L <= -this value'),

-- Live capital reference (for sizing & % calculations)
('live_capital', '500000', 'float', 'live_trading', '500000',
 'Reference live capital base in INR'),

-- Live trading entry window (narrower than paper)
('live_entry_start', '09:30', 'string', 'live_trading', '09:30',
 'No live entries before this IST time'),

('live_entry_end', '14:45', 'string', 'live_trading', '14:45',
 'No live entries after this IST time (15 min before paper cutoff)')

ON CONFLICT (parameter_name) DO NOTHING;
