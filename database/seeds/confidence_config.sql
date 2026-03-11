INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('confidence_pattern_single', '20', 'int', 'confidence', 0, 50, '20', 'Score for single candlestick pattern', TRUE),
    ('confidence_pattern_dual', '30', 'int', 'confidence', 0, 50, '30', 'Score for dual candlestick pattern', TRUE),
    ('confidence_pattern_triple', '40', 'int', 'confidence', 0, 50, '40', 'Score for triple candlestick pattern', TRUE),
    ('confidence_pattern_chart', '40', 'int', 'confidence', 0, 50, '40', 'Score for chart pattern', TRUE),
    ('confidence_ema_both', '20', 'int', 'confidence', 0, 30, '20', 'Score when price above both EMAs', TRUE),
    ('confidence_ema_mixed', '10', 'int', 'confidence', 0, 30, '10', 'Score when price above one EMA', TRUE),
    ('confidence_ema_none', '0', 'int', 'confidence', 0, 30, '0', 'Score when price below both EMAs', TRUE),
    ('confidence_volume_high_pct', '1.5', 'float', 'confidence', 1.0, 5.0, '1.5', 'Volume ratio threshold for high score', TRUE),
    ('confidence_volume_high_score', '10', 'int', 'confidence', 0, 20, '10', 'Score for high volume', TRUE),
    ('confidence_volume_normal_pct', '1.0', 'float', 'confidence', 0.5, 3.0, '1.0', 'Volume ratio threshold for normal score', TRUE),
    ('confidence_volume_normal_score', '5', 'int', 'confidence', 0, 20, '5', 'Score for normal volume', TRUE),
    ('confidence_volume_avg_period', '20', 'int', 'confidence', 5, 100, '20', 'Number of candles for volume average', TRUE),
    ('confidence_min_threshold', '50', 'int', 'confidence', 0, 100, '50', 'Minimum confidence to allow trade', TRUE),
    ('confidence_high_threshold', '70', 'int', 'confidence', 30, 100, '70', 'Confidence score above which position size bonus applies', TRUE),
    ('confidence_position_size_bonus', '0.20', 'float', 'confidence', 0.0, 1.0, '0.20', 'Position size bonus multiplier for high confidence trades', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
