-- Migration 020: Add max time exit config (Story 10.7)
-- Idempotent: ON CONFLICT DO NOTHING

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('exit_max_time_buffer_candles', '2', 'int', 'exit_max_time', 0, 10, '2', 'Number of extra candles to wait after max time window before forced exit', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
