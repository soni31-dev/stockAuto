INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('rs_lookback_days', '5', 'int', 'stock_selection', 3, 10, '5', 'Number of trading days for relative strength calculation', TRUE),
    ('rs_exclude_threshold', '-5.0', 'float', 'stock_selection', -20.0, 0.0, '-5.0', 'RS below this percentage excludes stock from watchlist', TRUE),
    ('rs_scoring_thresholds', '{"high": 5.0, "medium": 3.0, "low": 1.0}', 'json', 'stock_selection', NULL, NULL, '{"high": 5.0, "medium": 3.0, "low": 1.0}', 'RS scoring threshold percentages by tier', TRUE),
    ('rs_scoring_points', '{"high": 30, "medium": 25, "low": 20, "minimal": 10}', 'json', 'stock_selection', NULL, NULL, '{"high": 30, "medium": 25, "low": 20, "minimal": 10}', 'Points awarded per RS scoring tier', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
