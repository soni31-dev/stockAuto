-- Migration 026: Add OBI scoring config params (Story 12.3)
-- Idempotent: ON CONFLICT DO NOTHING
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('obi_scoring_strong_threshold', '0.3', 'float', 'obi_scoring', 0.1, 0.9, '0.3', 'OBI threshold for base scoring (direction match)', TRUE),
    ('obi_scoring_extreme_threshold', '0.6', 'float', 'obi_scoring', 0.3, 1.0, '0.6', 'OBI threshold for extreme bonus', TRUE),
    ('obi_scoring_base_points', '15', 'integer', 'obi_scoring', 0, 30, '15', 'Points awarded for OBI direction match', TRUE),
    ('obi_scoring_gradient_points', '10', 'integer', 'obi_scoring', 0, 20, '10', 'Points awarded for confirming OBI gradient', TRUE),
    ('obi_scoring_extreme_points', '5', 'integer', 'obi_scoring', 0, 10, '5', 'Bonus points for extreme OBI', TRUE),
    ('obi_scoring_max_score', '30', 'integer', 'obi_scoring', 10, 50, '30', 'Maximum total OBI gradient score', TRUE),
    ('obi_scoring_gradient_lookback_seconds', '5', 'integer', 'obi_scoring', 1, 30, '5', 'Seconds of OBI history for gradient calculation', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
