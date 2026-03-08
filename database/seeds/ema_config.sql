INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('ema_5m_fast', '20', 'int', 'ema', 5, 100, '20', 'Fast EMA period for 5M timeframe', TRUE),
    ('ema_5m_slow', '50', 'int', 'ema', 10, 200, '50', 'Slow EMA period for 5M timeframe', TRUE),
    ('ema_15m_fast', '13', 'int', 'ema', 5, 100, '13', 'Fast EMA period for 15M timeframe', TRUE),
    ('ema_15m_slow', '26', 'int', 'ema', 10, 200, '26', 'Slow EMA period for 15M timeframe', TRUE),
    ('ema_1h_fast', '9', 'int', 'ema', 5, 100, '9', 'Fast EMA period for 1H timeframe', TRUE),
    ('ema_1h_slow', '21', 'int', 'ema', 10, 200, '21', 'Slow EMA period for 1H timeframe', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
