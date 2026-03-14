-- Migration 015: Add 1R profit detection config params (Story 10.2)
-- Idempotent: uses ON CONFLICT DO NOTHING

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('one_r_profit_enabled', 'true', 'bool', 'one_r_profit', NULL, NULL, 'true', 'Enable/disable 1R partial profit exit', TRUE),
    ('one_r_profit_target_r', '1.0', 'float', 'one_r_profit', 0.5, 5.0, '1.0', 'R-multiple threshold to trigger partial exit (1.0 = 1R)', TRUE),
    ('one_r_partial_exit_pct', '50.0', 'float', 'one_r_profit', 10.0, 75.0, '50.0', 'Percentage of position to exit at target (50 = 50%)', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
