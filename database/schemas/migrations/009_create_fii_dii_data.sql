-- Migration 009: Create fii_dii_data table
-- Story 8.1: NSE FII/DII Data Scraper
-- Idempotent: safe to run multiple times

CREATE TABLE IF NOT EXISTS fii_dii_data (
    id SERIAL PRIMARY KEY,
    data_date DATE NOT NULL,
    fii_buy_cr NUMERIC(14, 2),
    fii_sell_cr NUMERIC(14, 2),
    fii_net_cr NUMERIC(14, 2),
    dii_buy_cr NUMERIC(14, 2),
    dii_sell_cr NUMERIC(14, 2),
    dii_net_cr NUMERIC(14, 2),
    data_source VARCHAR(100) DEFAULT 'nse_api',
    fetched_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(data_date)
);

CREATE INDEX IF NOT EXISTS idx_fii_dii_data_date ON fii_dii_data(data_date);
