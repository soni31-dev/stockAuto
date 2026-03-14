-- Migration 016: Add breakeven after partial exit config params (Story 10.3)
-- Idempotent: uses ON CONFLICT DO NOTHING

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('breakeven_after_partial_enabled', 'true', 'bool', 'breakeven', NULL, NULL, 'true', 'Enable automatic SL move to breakeven after 1R partial exit', TRUE),
    ('breakeven_buffer_pct', '0.0', 'float', 'breakeven', 0.0, 0.01, '0.0', 'Buffer above/below entry price for breakeven SL (0.0 = exact entry)', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
