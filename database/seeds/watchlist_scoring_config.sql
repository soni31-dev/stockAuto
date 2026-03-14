-- Watchlist scoring configuration parameters (Story 7.5)
-- Composite scoring and daily selection settings
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('ws_final_size', '20', 'int', 'stock_selection', 10, 50, '20', 'Maximum number of stocks in daily watchlist', TRUE),
    ('ws_min_score', '25', 'int', 'stock_selection', 0, 60, '25', 'Minimum composite score to include in watchlist', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
