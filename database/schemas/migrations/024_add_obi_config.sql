-- Migration 024: Add OBI config params (Story 12.1)
-- Idempotent: ON CONFLICT DO NOTHING
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('obi_strong_threshold', '0.3', 'float', 'obi', 0.1, 0.9, '0.3', 'OBI threshold for strong buy/sell pressure signal', TRUE),
    ('obi_cache_ttl_seconds', '1', 'int', 'obi', 1, 10, '1', 'Seconds to cache OBI result per symbol before recalculating', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
