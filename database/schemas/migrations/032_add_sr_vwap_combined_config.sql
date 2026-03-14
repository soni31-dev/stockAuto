-- Migration 032: Add S/R + VWAP combined scoring configuration (Story 13.4)
-- Idempotent: uses ON CONFLICT DO NOTHING

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('sr_vwap_sr_tolerance_pct', '0.003', 'float', 'sr_vwap_combined', 0.001, 0.02, '0.003', 'S/R proximity tolerance percentage (0.003 = 0.3%)', TRUE),
    ('sr_vwap_vwap_tolerance_pct', '0.003', 'float', 'sr_vwap_combined', 0.001, 0.02, '0.003', 'VWAP proximity tolerance percentage (0.003 = 0.3%)', TRUE),
    ('sr_vwap_confluence_tolerance_pct', '0.005', 'float', 'sr_vwap_combined', 0.001, 0.03, '0.005', 'S/R-VWAP alignment tolerance for confluence (0.005 = 0.5%)', TRUE),
    ('sr_vwap_sr_proximity_pts', '10', 'int', 'sr_vwap_combined', 0, 15, '10', 'Points awarded when price is near S/R zone', TRUE),
    ('sr_vwap_vwap_proximity_pts', '10', 'int', 'sr_vwap_combined', 0, 15, '10', 'Points awarded when price is near VWAP', TRUE),
    ('sr_vwap_confluence_bonus_pts', '5', 'int', 'sr_vwap_combined', 0, 10, '5', 'Bonus points when S/R and VWAP are aligned', TRUE),
    ('sr_vwap_max_score', '15', 'int', 'sr_vwap_combined', 5, 25, '15', 'Maximum total score for S/R+VWAP combined dimension', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
