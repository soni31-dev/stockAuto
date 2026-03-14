-- Seed: Volume Delta config params (Story 12.2)
-- Category: volume_delta
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('volume_delta_window_seconds', '60', 'int', 'volume_delta', 30, 300, '60', 'Rolling window size in seconds for volume delta calculation', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
