-- Migration 023: Add ORB risk config param (Story 11.3)
-- Idempotent: ON CONFLICT DO NOTHING
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('orb_entry_cutoff_time', '11:00', 'string', 'orb_risk', NULL, NULL, '11:00', 'Latest time (IST, HH:MM) for new ORB trade entries', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
