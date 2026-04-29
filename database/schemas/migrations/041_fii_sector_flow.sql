-- Migration 041: Per-sector FII flow tracking.
--
-- The aggregate fii_dii_data table only captures market-wide flow.
-- Per-sector data lets the trading scan check whether a candidate trade
-- aligns with institutional sector rotation. NSE publishes sectoral
-- flows nightly (with delay); operators populate this table via the
-- enhanced scraper or via API.

CREATE TABLE IF NOT EXISTS fii_sector_flow (
    id SERIAL PRIMARY KEY,
    flow_date DATE NOT NULL,
    sector VARCHAR(40) NOT NULL,
    fii_net_cr NUMERIC(14, 2) NOT NULL DEFAULT 0,
    fii_buy_cr NUMERIC(14, 2),
    fii_sell_cr NUMERIC(14, 2),
    confidence INTEGER NOT NULL DEFAULT 50 CHECK (confidence BETWEEN 0 AND 100),
    data_source VARCHAR(60) NOT NULL DEFAULT 'manual',
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (flow_date, sector)
);

CREATE INDEX IF NOT EXISTS idx_fii_sector_flow_date ON fii_sector_flow(flow_date DESC);
CREATE INDEX IF NOT EXISTS idx_fii_sector_flow_sector ON fii_sector_flow(sector);

COMMENT ON TABLE fii_sector_flow IS 'Daily per-sector FII net flow';
COMMENT ON COLUMN fii_sector_flow.fii_net_cr IS 'Net FII flow in crores (+ buying, - selling)';
COMMENT ON COLUMN fii_sector_flow.confidence IS 'Source quality 0-100; affects gate strictness';
