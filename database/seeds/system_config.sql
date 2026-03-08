-- Seed data for pattern detection configuration parameters
-- All values match hardcoded defaults in backend/core/pattern_detector.py
-- Category: pattern_detection
-- Idempotent: ON CONFLICT DO NOTHING for safe re-runs

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    -- Single-candle thresholds
    ('small_body_max_ratio', '0.30', 'float', 'pattern_detection', 0.05, 0.80, '0.30', 'Max body/range ratio for small body patterns (Hammer, Shooting Star)', TRUE),
    ('long_shadow_min_ratio', '2.0', 'float', 'pattern_detection', 1.0, 5.0, '2.0', 'Min shadow/body ratio for long shadow detection', TRUE),
    ('short_shadow_max_ratio', '0.10', 'float', 'pattern_detection', 0.01, 0.30, '0.10', 'Max shadow/range ratio for minimal shadow', TRUE),
    ('doji_tolerance', '0.001', 'float', 'pattern_detection', 0.0001, 0.01, '0.001', 'Max body/range ratio for Doji detection', TRUE),
    ('marubozu_body_min_ratio', '0.90', 'float', 'pattern_detection', 0.70, 0.99, '0.90', 'Min body/range ratio for Marubozu detection', TRUE),

    -- Single-candle confidence scores
    ('hammer_confidence', '55', 'int', 'pattern_detection', 0, 100, '55', 'Base confidence score for Hammer pattern', TRUE),
    ('shooting_star_confidence', '55', 'int', 'pattern_detection', 0, 100, '55', 'Base confidence score for Shooting Star pattern', TRUE),
    ('doji_confidence', '40', 'int', 'pattern_detection', 0, 100, '40', 'Base confidence score for Doji pattern', TRUE),
    ('marubozu_confidence', '60', 'int', 'pattern_detection', 0, 100, '60', 'Base confidence score for Marubozu pattern', TRUE),

    -- Dual-candle confidence scores
    ('bullish_engulfing_confidence', '65', 'int', 'pattern_detection', 0, 100, '65', 'Base confidence score for Bullish Engulfing pattern', TRUE),
    ('bearish_engulfing_confidence', '65', 'int', 'pattern_detection', 0, 100, '65', 'Base confidence score for Bearish Engulfing pattern', TRUE),
    ('piercing_pattern_confidence', '65', 'int', 'pattern_detection', 0, 100, '65', 'Base confidence score for Piercing Pattern', TRUE),
    ('dark_cloud_cover_confidence', '65', 'int', 'pattern_detection', 0, 100, '65', 'Base confidence score for Dark Cloud Cover pattern', TRUE),

    -- Dual-candle thresholds
    ('piercing_penetration_ratio', '0.5', 'float', 'pattern_detection', 0.3, 0.8, '0.5', 'Min penetration ratio into prior body for Piercing/Dark Cloud', TRUE),

    -- Triple-candle confidence scores
    ('morning_star_confidence', '75', 'int', 'pattern_detection', 0, 100, '75', 'Base confidence score for Morning Star pattern', TRUE),
    ('evening_star_confidence', '75', 'int', 'pattern_detection', 0, 100, '75', 'Base confidence score for Evening Star pattern', TRUE),
    ('three_white_soldiers_confidence', '75', 'int', 'pattern_detection', 0, 100, '75', 'Base confidence score for Three White Soldiers pattern', TRUE),
    ('three_black_crows_confidence', '75', 'int', 'pattern_detection', 0, 100, '75', 'Base confidence score for Three Black Crows pattern', TRUE),

    -- Triple-candle thresholds
    ('star_first_body_min_ratio', '0.50', 'float', 'pattern_detection', 0.30, 0.80, '0.50', 'Min body/range ratio for 1st candle in star patterns', TRUE),
    ('star_small_body_ratio', '0.30', 'float', 'pattern_detection', 0.10, 0.50, '0.30', 'Max body/range ratio for 2nd candle (doji-like) in star patterns', TRUE),
    ('star_penetration_ratio', '0.5', 'float', 'pattern_detection', 0.3, 0.8, '0.5', 'Min penetration ratio for 3rd candle into 1st body in star patterns', TRUE),
    ('soldiers_min_body_ratio', '0.50', 'float', 'pattern_detection', 0.30, 0.80, '0.50', 'Min body/range ratio for each candle in Soldiers/Crows patterns', TRUE),

    -- Chart pattern confidence scores
    ('double_top_confidence', '80', 'int', 'pattern_detection', 0, 100, '80', 'Base confidence score for Double Top pattern', TRUE),
    ('double_bottom_confidence', '80', 'int', 'pattern_detection', 0, 100, '80', 'Base confidence score for Double Bottom pattern', TRUE),
    ('head_and_shoulders_confidence', '80', 'int', 'pattern_detection', 0, 100, '80', 'Base confidence score for Head & Shoulders pattern', TRUE),
    ('triangle_breakout_confidence', '80', 'int', 'pattern_detection', 0, 100, '80', 'Base confidence score for Triangle Breakout pattern', TRUE),

    -- Chart pattern thresholds
    ('swing_window_size', '5', 'int', 'pattern_detection', 2, 10, '5', 'Candles on each side for swing high/low detection', TRUE),
    ('price_similarity_tolerance', '0.015', 'float', 'pattern_detection', 0.005, 0.05, '0.015', 'Percentage tolerance for similar price matching (1.5%)', TRUE),
    ('shoulder_height_tolerance', '0.02', 'float', 'pattern_detection', 0.005, 0.05, '0.02', 'Percentage tolerance for H&S shoulder height matching (2%)', TRUE),
    ('min_chart_pattern_candles', '20', 'int', 'pattern_detection', 10, 30, '20', 'Minimum candles required for chart pattern analysis', TRUE),
    ('max_chart_pattern_candles', '50', 'int', 'pattern_detection', 30, 100, '50', 'Maximum candles to analyze for chart patterns', TRUE),
    ('triangle_min_touch_points', '4', 'int', 'pattern_detection', 3, 8, '4', 'Minimum swing points for triangle detection (highs + lows)', TRUE),

    -- Fake breakout confidence and thresholds
    ('fake_breakout_confidence', '85', 'int', 'pattern_detection', 0, 100, '85', 'Base confidence score for Fake Breakout Reversal (highest tier)', TRUE),
    ('fake_breakout_tolerance', '0.002', 'float', 'pattern_detection', 0.001, 0.01, '0.002', 'Tolerance for closing back within level (0.2%)', TRUE)

ON CONFLICT (parameter_name) DO NOTHING;
