-- Migration 027: Add large order detection config params
-- Story 12.4: Large Order Detection (>5× Avg Size, +5pts Bonus)

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('large_order_threshold_multiplier', '5.0', 'float', 'large_order', 2.0, 20.0, '5.0', 'Multiplier for average trade size to flag as large order', TRUE),
    ('large_order_window_seconds', '300', 'integer', 'large_order', 60, 900, '300', 'Rolling window in seconds for average trade size calculation', TRUE),
    ('large_order_bonus_points', '5', 'integer', 'large_order', 0, 15, '5', 'Confidence bonus points when large order aligns with signal direction', TRUE),
    ('large_order_min_samples', '10', 'integer', 'large_order', 5, 50, '10', 'Minimum trades in window before large order detection activates', TRUE),
    ('large_order_max_recent', '50', 'integer', 'large_order', 10, 200, '50', 'Maximum recent large orders to retain per symbol for dashboard display', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
