INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('timeframe_priority_1h', '3', 'int', 'timeframe_priority', 1, 10, '3', 'Priority level for 1H timeframe (highest)', TRUE),
    ('timeframe_priority_15m', '2', 'int', 'timeframe_priority', 1, 10, '2', 'Priority level for 15M timeframe', TRUE),
    ('timeframe_priority_5m', '1', 'int', 'timeframe_priority', 1, 10, '1', 'Priority level for 5M timeframe (lowest)', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
