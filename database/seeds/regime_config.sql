INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('regime_adx_trending_threshold', '25', 'int', 'regime', 15, 40, '25', 'ADX above which market is classified as TRENDING', TRUE),
    ('regime_adx_ranging_threshold', '20', 'int', 'regime', 10, 30, '20', 'ADX below which market is classified as RANGING', TRUE),
    ('regime_vwap_trending_max', '0.50', 'float', 'regime', 0.30, 0.70, '0.50', 'VWAP consistency ratio (0-1) below which market qualifies as TRENDING', TRUE),
    ('regime_vwap_ranging_min', '0.70', 'float', 'regime', 0.50, 0.90, '0.70', 'VWAP consistency ratio (0-1) above which market qualifies as RANGING', TRUE),
    ('regime_atr_trending_max_multiplier', '1.5', 'float', 'regime', 1.0, 2.0, '1.5', 'ATR/avg multiplier below which ATR qualifies for TRENDING', TRUE),
    ('regime_volatile_multiplier', '2.0', 'float', 'regime', 1.5, 3.0, '2.0', 'ATR/avg multiplier above which market is classified as VOLATILE', TRUE),
    ('regime_persistence_checks', '2', 'int', 'regime', 1, 5, '2', 'Consecutive checks before regime change is applied (anti-whipsaw)', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
