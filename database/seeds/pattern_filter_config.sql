INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('pattern_filter_enabled', 'true', 'boolean', 'pattern_filtering', NULL, NULL, 'true', 'Enable regime-based pattern filtering', TRUE),
    ('pattern_filter_ranging_allowed_types', 'reversal', 'string', 'pattern_filtering', NULL, NULL, 'reversal', 'Comma-separated pattern types allowed in RANGING regime', TRUE),
    ('pattern_filter_volatile_min_modifier', '10', 'int', 'pattern_filtering', 5, 15, '10', 'Minimum confidence modifier above baseline (60) for VOLATILE regime', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
