-- Migration 022: Add ORB breakout detection config params (Story 11.2)
-- Idempotent: ON CONFLICT DO NOTHING
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('orb_breakout_volume_pct', '1.2', 'float', 'orb_breakout', 0.5, 5.0, '1.2', 'Minimum volume ratio vs 5-candle average for breakout confirmation (1.2 = 120%)', TRUE),
    ('orb_breakout_volume_lookback', '5', 'int', 'orb_breakout', 1, 20, '5', 'Number of prior candles for volume average calculation', TRUE),
    ('orb_breakout_nifty_required', 'true', 'bool', 'orb_breakout', NULL, NULL, 'true', 'Require Nifty 50 directional alignment for breakout confirmation', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
