INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('atr_vol_period_days', '14', 'int', 'stock_selection', 10, 20, '14', 'ATR period for stock selection volatility filter', TRUE),
    ('atr_vol_min_pct', '0.5', 'float', 'stock_selection', 0.2, 1.0, '0.5', 'Minimum ATR% to include stock (below = excluded)', TRUE),
    ('atr_vol_max_pct', '5.0', 'float', 'stock_selection', 3.0, 10.0, '5.0', 'Maximum ATR% to include stock (above = excluded)', TRUE),
    ('atr_vol_scoring_thresholds', '{"high": 1.5, "medium": 1.0, "low": 0.5}', 'json', 'stock_selection', NULL, NULL, '{"high": 1.5, "medium": 1.0, "low": 0.5}', 'ATR% scoring thresholds for stock selection', TRUE),
    ('atr_vol_scoring_points', '{"high": 15, "medium": 10, "low": 5}', 'json', 'stock_selection', NULL, NULL, '{"high": 15, "medium": 10, "low": 5}', 'Points awarded per ATR% scoring tier', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
