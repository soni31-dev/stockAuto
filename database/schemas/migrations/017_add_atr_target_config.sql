-- Migration 017: Add ATR target exit config params (Story 10.4)
-- Idempotent: uses ON CONFLICT DO NOTHING

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('exit_atr_target_multiplier_5m', '1.5', 'float', 'exit_atr_target', 0.5, 5.0, '1.5', 'ATR multiplier for 5M profit target exit', TRUE),
    ('exit_atr_target_multiplier_15m', '2.0', 'float', 'exit_atr_target', 0.5, 5.0, '2.0', 'ATR multiplier for 15M profit target exit', TRUE),
    ('exit_atr_target_multiplier_1h', '2.5', 'float', 'exit_atr_target', 0.5, 5.0, '2.5', 'ATR multiplier for 1H profit target exit', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
