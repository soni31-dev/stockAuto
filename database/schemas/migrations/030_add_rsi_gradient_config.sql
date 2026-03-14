-- Migration 030: Add RSI gradient scoring configuration (Story 13.2)
-- Idempotent: uses ON CONFLICT DO NOTHING

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('rsi_gradient_optimal_min', '50', 'int', 'rsi_gradient', 30, 70, '50', 'Minimum RSI value for optimal zone scoring', TRUE),
    ('rsi_gradient_optimal_max', '60', 'int', 'rsi_gradient', 40, 80, '60', 'Maximum RSI value for optimal zone scoring', TRUE),
    ('rsi_gradient_optimal_pts', '15', 'int', 'rsi_gradient', 0, 25, '15', 'Points awarded for RSI in optimal zone (50-60)', TRUE),
    ('rsi_gradient_acceptable_pts', '10', 'int', 'rsi_gradient', 0, 20, '10', 'Points awarded for RSI in acceptable zone (40-50 or 60-70)', TRUE),
    ('rsi_gradient_intermediate_pts', '7', 'int', 'rsi_gradient', 0, 15, '7', 'Points awarded for RSI in intermediate zone (30-40)', TRUE),
    ('rsi_gradient_extreme_pts', '5', 'int', 'rsi_gradient', 0, 15, '5', 'Points awarded for RSI in extreme zone (<30 or >70)', TRUE),
    ('rsi_gradient_bonus_pts', '5', 'int', 'rsi_gradient', 0, 10, '5', 'Bonus points when RSI gradient aligns with trade direction', TRUE),
    ('rsi_gradient_lookback', '3', 'int', 'rsi_gradient', 1, 10, '3', 'Number of prior RSI values to use for gradient calculation', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
