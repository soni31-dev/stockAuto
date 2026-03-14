-- Migration 031: Add MACD histogram acceleration scoring configuration (Story 13.3)
-- Idempotent: uses ON CONFLICT DO NOTHING

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('macd_histogram_increasing_pts', '15', 'int', 'macd_histogram', 0, 25, '15', 'Points awarded for increasing MACD histogram (accelerating momentum)', TRUE),
    ('macd_histogram_flat_pts', '10', 'int', 'macd_histogram', 0, 20, '10', 'Points awarded for positive but flat MACD histogram', TRUE),
    ('macd_histogram_decreasing_pts', '5', 'int', 'macd_histogram', 0, 15, '5', 'Points awarded for negative or decreasing MACD histogram', TRUE),
    ('macd_histogram_crossover_bonus_pts', '5', 'int', 'macd_histogram', 0, 10, '5', 'Bonus points when MACD histogram crosses in trade direction', TRUE),
    ('macd_histogram_lookback', '3', 'int', 'macd_histogram', 1, 10, '3', 'Number of prior histogram values for acceleration calculation', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
