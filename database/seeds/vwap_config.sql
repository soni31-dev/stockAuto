INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('vwap_consistency_window', '20', 'int', 'vwap', 10, 50, '20', 'Rolling window (candles) for VWAP consistency analysis', TRUE),
    ('vwap_consistency_tolerance_pct', '0.005', 'float', 'vwap', 0.002, 0.01, '0.005', 'Price deviation tolerance from VWAP (0.5% = ranging band)', TRUE),
    ('vwap_ranging_threshold', '0.70', 'float', 'vwap', 0.6, 0.85, '0.70', 'Consistency threshold above which market is classified as ranging', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
