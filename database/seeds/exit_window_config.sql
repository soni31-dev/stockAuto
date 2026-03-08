INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('exit_window_5m', '15', 'int', 'exit_window', 5, 60, '15', 'Max position duration in minutes for 5M timeframe signals (3 candles)', TRUE),
    ('exit_window_15m', '60', 'int', 'exit_window', 15, 240, '60', 'Max position duration in minutes for 15M timeframe signals (4 candles)', TRUE),
    ('exit_window_1h', '240', 'int', 'exit_window', 60, 480, '240', 'Max position duration in minutes for 1H timeframe signals (4 candles)', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
