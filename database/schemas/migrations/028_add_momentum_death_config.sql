-- Migration 028: Add momentum death exit config params
-- Story 12.5: Momentum Death Exit (RSI Extreme + Volume Delta Flip)

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('momentum_death_rsi_long_threshold', '75.0', 'float', 'momentum_death', 60.0, 90.0, '75.0', 'RSI threshold for LONG momentum death (exit when RSI exceeds this AND volume delta flips negative)', TRUE),
    ('momentum_death_rsi_short_threshold', '25.0', 'float', 'momentum_death', 10.0, 40.0, '25.0', 'RSI threshold for SHORT momentum death (exit when RSI drops below this AND volume delta flips positive)', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
