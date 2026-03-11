INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('adx_period', '14', 'int', 'adx', 2, 50, '14', 'ADX calculation period (Wilder smoothing)', TRUE),
    ('adx_trending_threshold', '25.0', 'float', 'adx', 10.0, 50.0, '25.0', 'ADX threshold above which market is classified as trending', TRUE),
    ('adx_ranging_threshold', '20.0', 'float', 'adx', 5.0, 40.0, '20.0', 'ADX threshold below which market is classified as ranging', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
