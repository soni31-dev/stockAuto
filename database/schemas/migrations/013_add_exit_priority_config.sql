-- Migration 013: Add exit priority framework config params (Story 10.1)
-- Idempotent: uses ON CONFLICT DO NOTHING

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('exit_priority_enabled', 'true', 'bool', 'exit_priority', NULL, NULL, 'true', 'Enable/disable 6-level exit priority framework', TRUE),
    ('exit_priority_levels', '6', 'int', 'exit_priority', 1, 6, '6', 'Number of exit priority levels to evaluate', TRUE),
    ('exit_check_interval_seconds', '5', 'int', 'exit_priority', 1, 60, '5', 'Interval between exit condition checks (seconds)', TRUE),
    ('exit_audit_enabled', 'true', 'bool', 'exit_priority', NULL, NULL, 'true', 'Enable audit logging for all exit decisions', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
