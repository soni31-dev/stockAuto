-- VWAP Pullback Detection config params (Story 9.3)
-- Category: vwap_pullback (separate from base 'vwap' config)

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('vwap_pullback_tolerance_pct', '0.003', 'float', 'vwap_pullback', 0.001, 0.010, '0.003', 'VWAP pullback zone width (±0.3% of VWAP)', TRUE),
    ('vwap_sr_confluence_tolerance_pct', '0.005', 'float', 'vwap_pullback', 0.002, 0.020, '0.005', 'S/R confluence tolerance (±0.5% of S/R level)', TRUE),
    ('vwap_pullback_points', '10', 'int', 'vwap_pullback', 0, 15, '10', 'Points awarded for VWAP pullback detection', TRUE),
    ('vwap_sr_confluence_bonus', '5', 'int', 'vwap_pullback', 0, 10, '5', 'Bonus points for S/R confluence with VWAP', TRUE),
    ('vwap_pullback_max_score', '15', 'int', 'vwap_pullback', 5, 25, '15', 'Maximum total VWAP pullback + confluence score', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
