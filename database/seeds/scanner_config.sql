INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('scanner_timeframes', '5m,15m,1h', 'string', 'scanner', NULL, NULL, '5m,15m,1h', 'Comma-separated list of active scanning timeframes', TRUE),
    ('scanner_max_workers', '3', 'int', 'scanner', 1, 6, '3', 'Max concurrent scanning threads', TRUE),
    ('scanner_scan_timeout', '5', 'int', 'scanner', 1, 30, '5', 'Max seconds per timeframe scan batch', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
