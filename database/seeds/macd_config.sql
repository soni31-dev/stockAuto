INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('macd_fast_period', '12', 'int', 'macd', 2, 50, '12', 'MACD fast EMA period', TRUE),
    ('macd_slow_period', '26', 'int', 'macd', 5, 100, '26', 'MACD slow EMA period', TRUE),
    ('macd_signal_period', '9', 'int', 'macd', 2, 50, '9', 'MACD signal line EMA period', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
