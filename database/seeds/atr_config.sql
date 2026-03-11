INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('atr_period', '14', 'int', 'atr', 10, 20, '14', 'ATR calculation period (Wilder smoothing)', TRUE),
    ('atr_average_period', '20', 'int', 'atr', 15, 30, '20', 'Period for ATR simple moving average (used for level classification)', TRUE),
    ('atr_volatile_multiplier', '2.0', 'float', 'atr', 1.5, 3.0, '2.0', 'ATR/avg multiplier above which volatility is classified as HIGH', TRUE),
    ('atr_elevated_multiplier', '1.5', 'float', 'atr', 1.2, 2.0, '1.5', 'ATR/avg multiplier above which volatility is classified as ELEVATED', TRUE),
    ('atr_pct_low_threshold', '0.5', 'float', 'atr', 0.2, 1.0, '0.5', 'ATR% below which volatility class is LOW', TRUE),
    ('atr_pct_high_threshold', '2.0', 'float', 'atr', 1.0, 5.0, '2.0', 'ATR% above which volatility class is HIGH', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
