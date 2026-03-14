-- Seed data for FII/DII scraper configuration
-- Story 8.1: NSE FII/DII Data Scraper
-- Category: fii_dii (separate from stock_selection)

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('fii_scraper_enabled', 'true', 'bool', 'fii_dii', NULL, NULL, 'true', 'Enable automated FII/DII data scraping from NSE', TRUE),
    ('fii_scraper_time', '19:00', 'string', 'fii_dii', NULL, NULL, '19:00', 'Daily scrape time in HH:MM IST (after NSE publishes)', TRUE),
    ('fii_scraper_timeout_seconds', '30', 'int', 'fii_dii', 10, 120, '30', 'HTTP request timeout in seconds for NSE API', TRUE),
    ('fii_scraper_retry_attempts', '3', 'int', 'fii_dii', 1, 10, '3', 'Max retry attempts on fetch failure', TRUE),
    ('fii_scraper_data_source_url', 'https://www.nseindia.com/api/fiidiiTradeReact', 'string', 'fii_dii', NULL, NULL, 'https://www.nseindia.com/api/fiidiiTradeReact', 'NSE API endpoint for FII/DII data', FALSE)
ON CONFLICT (parameter_name) DO NOTHING;
