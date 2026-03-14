INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('mc_large_cap_threshold_cr', '20000.0', 'float', 'stock_selection', 10000.0, 50000.0, '20000.0', 'Market cap threshold for Large Cap classification (in Crores)', TRUE),
    ('mc_mid_cap_threshold_cr', '5000.0', 'float', 'stock_selection', 2000.0, 10000.0, '5000.0', 'Market cap threshold for Mid Cap classification (in Crores)', TRUE),
    ('mc_scoring_points', '{"large_cap": 5, "mid_cap": 0, "small_cap": -100}', 'json', 'stock_selection', NULL, NULL, '{"large_cap": 5, "mid_cap": 0, "small_cap": -100}', 'Market cap scoring adjustment points per category', TRUE),
    ('mc_allow_small_cap', 'false', 'bool', 'stock_selection', NULL, NULL, 'false', 'Allow Small Cap stocks in watchlist (NOT recommended)', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
