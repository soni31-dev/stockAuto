-- ORB (Opening Range Breakout) ranges table
-- Stores captured high/low during 9:15-9:45 AM IST for each watchlist symbol
-- Consumed by Epic 11 ORB Strategy for breakout detection

CREATE TABLE IF NOT EXISTS orb_ranges (
    id SERIAL PRIMARY KEY,
    symbol VARCHAR(50) NOT NULL,
    trade_date DATE NOT NULL,
    orb_high NUMERIC(12, 4) NOT NULL,
    orb_low NUMERIC(12, 4) NOT NULL,
    range_pct NUMERIC(8, 4) NOT NULL,
    breakout_high_level NUMERIC(12, 4) NOT NULL,
    breakout_low_level NUMERIC(12, 4) NOT NULL,
    is_valid BOOLEAN NOT NULL DEFAULT FALSE,
    capture_start TIMESTAMP WITH TIME ZONE NOT NULL,
    capture_end TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(symbol, trade_date),
    CONSTRAINT valid_orb_range CHECK (orb_high >= orb_low),
    CONSTRAINT valid_range_pct CHECK (range_pct >= 0)
);

CREATE INDEX IF NOT EXISTS idx_orb_ranges_symbol_date ON orb_ranges(symbol, trade_date);
CREATE INDEX IF NOT EXISTS idx_orb_ranges_valid ON orb_ranges(is_valid) WHERE is_valid = TRUE;

-- Use existing updated_at trigger function from init_db.sql
CREATE TRIGGER update_orb_ranges_updated_at
    BEFORE UPDATE ON orb_ranges
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

COMMENT ON TABLE orb_ranges IS 'ORB range data captured during 9:15-9:45 AM IST opening window';
COMMENT ON COLUMN orb_ranges.range_pct IS '((orb_high - orb_low) / orb_low) * 100';
COMMENT ON COLUMN orb_ranges.is_valid IS 'True if range_pct >= min threshold (default 0.5%)';
