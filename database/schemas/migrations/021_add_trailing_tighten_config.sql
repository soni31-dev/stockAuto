-- Migration 021: Add trailing stop tightening config params (Story 10.8)
-- Idempotent: ON CONFLICT DO NOTHING
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('trailing_sl_tighten_r', '2.0', 'float', 'risk', 1.0, 5.0, '2.0', 'R-multiple threshold to tighten trailing SL lock percentage', TRUE),
    ('trailing_sl_tighten_lock_pct', '0.90', 'float', 'risk', 0.50, 0.99, '0.90', 'Fraction of peak profit locked when trailing tightens at tighten_r threshold', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
