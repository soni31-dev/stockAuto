-- Seed: FII/DII bias classification config params (Story 8.2)
-- Category: fii_dii (shared with Story 8.1 scraper config)

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('fii_bias_lookback_days', '5', 'int', 'fii_dii', 3, 10, '5', 'Number of trading days to analyze for bias classification', TRUE),
    ('fii_bias_strong_consecutive_days', '5', 'int', 'fii_dii', 3, 10, '5', 'Consecutive days for STRONG bias classification', TRUE),
    ('fii_bias_strong_cumulative_cr', '5000.0', 'float', 'fii_dii', 3000.0, 10000.0, '5000.0', 'Cumulative net threshold (Crores) for STRONG bias', TRUE),
    ('fii_bias_persistence_days', '2', 'int', 'fii_dii', 1, 5, '2', 'Days bias must hold before confirmed (anti-whipsaw)', TRUE),
    ('fii_bias_choppy_divergence_pct', '0.60', 'float', 'fii_dii', 0.30, 0.90, '0.60', 'Fraction of lookback days with FII/DII divergence for CHOPPY', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
