-- Seed: FII/DII confidence adjustment config params (Story 8.3)
-- Category: fii_dii (shared with Stories 8.1 scraper and 8.2 bias classifier)

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('fii_confidence_bullish_strong', '10', 'int', 'fii_dii', 0, 15, '10', 'Confidence points for aligned LONG + BULLISH_STRONG bias', TRUE),
    ('fii_confidence_bullish', '7', 'int', 'fii_dii', 0, 15, '7', 'Confidence points for aligned LONG + BULLISH bias', TRUE),
    ('fii_confidence_bearish_strong', '10', 'int', 'fii_dii', 0, 15, '10', 'Confidence points for aligned SHORT + BEARISH_STRONG bias', TRUE),
    ('fii_confidence_bearish', '7', 'int', 'fii_dii', 0, 15, '7', 'Confidence points for aligned SHORT + BEARISH bias', TRUE),
    ('fii_confidence_counter_penalty', '-5', 'int', 'fii_dii', -10, 0, '-5', 'Penalty for counter-institutional trades', TRUE),
    ('fii_confidence_choppy_penalty', '-3', 'int', 'fii_dii', -10, 0, '-3', 'Penalty during CHOPPY bias for all trades', TRUE),
    ('fii_choppy_position_size_multiplier', '0.80', 'float', 'fii_dii', 0.50, 1.00, '0.80', 'Position size multiplier during CHOPPY bias', TRUE),
    ('fii_confidence_override_enabled', 'false', 'bool', 'fii_dii', NULL, NULL, 'false', 'Dashboard override: Ignore FII/DII Bias checkbox', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
