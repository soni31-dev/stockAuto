-- Migration 018: Add S/R zone exit config params (Story 10.5)
-- Idempotent: uses ON CONFLICT DO NOTHING

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('exit_sr_zone_tolerance_pct', '0.003', 'float', 'exit_sr_zone', 0.0001, 0.1, '0.003', 'Price distance tolerance for S/R zone exit (0.3% default)', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
