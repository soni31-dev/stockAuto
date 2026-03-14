-- Migration 033: Add volume profile scoring configuration (Story 13.5)
-- Idempotent: uses ON CONFLICT DO NOTHING

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('volume_profile_lookback_days', '20', 'int', 'volume_profile', 5, 60, '20', 'Number of days for volume profile lookback window', TRUE),
    ('volume_profile_recency_weight_recent', '2.0', 'float', 'volume_profile', 1.0, 5.0, '2.0', 'Weight multiplier for most recent days (days 1-5)', TRUE),
    ('volume_profile_recency_weight_mid', '1.5', 'float', 'volume_profile', 1.0, 3.0, '1.5', 'Weight multiplier for mid-range days (days 6-10)', TRUE),
    ('volume_profile_recency_weight_old', '1.0', 'float', 'volume_profile', 0.5, 2.0, '1.0', 'Weight multiplier for older days (days 11-20)', TRUE),
    ('volume_profile_recent_days', '5', 'int', 'volume_profile', 1, 10, '5', 'Number of most recent days for highest weight tier', TRUE),
    ('volume_profile_mid_days', '10', 'int', 'volume_profile', 5, 15, '10', 'Boundary day for mid weight tier (days up to this get mid weight)', TRUE),
    ('volume_profile_hvn_threshold_pct', '1.5', 'float', 'volume_profile', 1.1, 3.0, '1.5', 'HVN threshold as multiple of average volume (1.5 = 150%)', TRUE),
    ('volume_profile_lvn_threshold_pct', '0.5', 'float', 'volume_profile', 0.1, 0.9, '0.5', 'LVN threshold as multiple of average volume (0.5 = 50%)', TRUE),
    ('volume_profile_hvn_bonus_pts', '5', 'int', 'volume_profile', 0, 10, '5', 'Bonus points when price is near a High-Volume Node', TRUE),
    ('volume_profile_hvn_tolerance_pct', '0.003', 'float', 'volume_profile', 0.001, 0.01, '0.003', 'HVN proximity tolerance percentage (0.003 = 0.3%)', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
