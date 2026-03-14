-- Migration 029: Add dimension weights config params
-- Story 13.1: 6-Dimension Integration with Final Weighting

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('dimension_weight_order_flow', '0.30', 'float', 'dimension_weights', 0.0, 1.0, '0.30', 'Weight for Order Flow dimension (OBI gradient) in 6-dimension confidence scoring', TRUE),
    ('dimension_weight_ema', '0.20', 'float', 'dimension_weights', 0.0, 1.0, '0.20', 'Weight for EMA alignment dimension in 6-dimension confidence scoring', TRUE),
    ('dimension_weight_rsi', '0.15', 'float', 'dimension_weights', 0.0, 1.0, '0.15', 'Weight for RSI momentum dimension in 6-dimension confidence scoring', TRUE),
    ('dimension_weight_macd', '0.15', 'float', 'dimension_weights', 0.0, 1.0, '0.15', 'Weight for MACD trend dimension in 6-dimension confidence scoring', TRUE),
    ('dimension_weight_sr_vwap', '0.10', 'float', 'dimension_weights', 0.0, 1.0, '0.10', 'Weight for S/R+VWAP confluence dimension in 6-dimension confidence scoring', TRUE),
    ('dimension_weight_fii_dii', '0.10', 'float', 'dimension_weights', 0.0, 1.0, '0.10', 'Weight for FII/DII institutional bias dimension in 6-dimension confidence scoring', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
