-- Seed: EMA gradient scoring config params (Story 9.1)
-- Category: ema_gradient (separate from base 'ema' config)

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('ema_gradient_alignment_points', '15', 'int', 'ema_gradient', 0, 25, '15', 'Points awarded for EMA alignment (fast vs slow)', TRUE),
    ('ema_gradient_steep_slope_points', '10', 'int', 'ema_gradient', 0, 15, '10', 'Points for steep EMA slope (>0.5% per candle)', TRUE),
    ('ema_gradient_moderate_slope_points', '5', 'int', 'ema_gradient', 0, 15, '5', 'Points for moderate EMA slope (0.2-0.5% per candle)', TRUE),
    ('ema_gradient_steep_threshold_pct', '0.50', 'float', 'ema_gradient', 0.10, 2.00, '0.50', 'Slope threshold (%) per candle for steep classification', TRUE),
    ('ema_gradient_moderate_threshold_pct', '0.20', 'float', 'ema_gradient', 0.05, 1.00, '0.20', 'Slope threshold (%) per candle for moderate classification', TRUE),
    ('ema_gradient_slope_lookback', '3', 'int', 'ema_gradient', 2, 10, '3', 'Number of candles to calculate EMA slope over', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
