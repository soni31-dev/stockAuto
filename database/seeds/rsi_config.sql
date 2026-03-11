INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('rsi_period', '14', 'int', 'rsi', 2, 50, '14', 'RSI calculation period (Wilder smoothing)', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
