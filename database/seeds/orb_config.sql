-- Seed data for ORB (Opening Range Breakout) configuration parameters
-- All values match module-level defaults in backend/core/orb_detector.py
-- Category: orb
-- Idempotent: ON CONFLICT DO NOTHING for safe re-runs

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('orb_capture_enabled', 'true', 'bool', 'orb', NULL, NULL, 'true', 'Enable ORB range capture during opening window', TRUE),
    ('orb_capture_start_time', '09:15', 'string', 'orb', NULL, NULL, '09:15', 'ORB capture window start (HH:MM IST)', TRUE),
    ('orb_capture_end_time', '09:45', 'string', 'orb', NULL, NULL, '09:45', 'ORB capture window end (HH:MM IST)', TRUE),
    ('orb_min_range_pct', '0.5', 'float', 'orb', 0.1, 2.0, '0.5', 'Min range % for ORB eligibility', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
