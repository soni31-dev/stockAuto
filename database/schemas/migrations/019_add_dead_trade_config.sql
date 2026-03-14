-- Story 10.6: Dead Trade Exit configuration
-- Idempotent: ON CONFLICT DO NOTHING

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('exit_dead_trade_confidence_threshold', '40', 'int', 'exit_dead_trade', 0, 100, '40', 'Minimum confidence to keep position alive at halfway point', TRUE),
    ('exit_dead_trade_halfway_pct', '0.5', 'float', 'exit_dead_trade', 0.1, 0.9, '0.5', 'Fraction of max time window to evaluate dead trade (0.5 = halfway)', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
