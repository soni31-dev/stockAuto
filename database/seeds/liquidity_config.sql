INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('liq_lookback_days', '5', 'int', 'stock_selection', 3, 10, '5', 'Trading days for liquidity turnover averaging', TRUE),
    ('liq_min_turnover_cr', '50.0', 'float', 'stock_selection', 20.0, 200.0, '50.0', 'Minimum avg daily turnover in Crores to include stock', TRUE),
    ('liq_scoring_thresholds', '{"high": 100.0, "medium": 50.0}', 'json', 'stock_selection', NULL, NULL, '{"high": 100.0, "medium": 50.0}', 'Liquidity scoring thresholds in Crores', TRUE),
    ('liq_scoring_points', '{"high": 15, "medium": 10}', 'json', 'stock_selection', NULL, NULL, '{"high": 15, "medium": 10}', 'Points awarded per liquidity scoring tier', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
