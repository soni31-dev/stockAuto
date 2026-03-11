-- Positions table for tracking open positions with stop-loss orders
-- Story 4.5: Stop-Loss Calculation and Order Placement
-- Story 4.6: Trailing Stop-Loss at 80% of Peak Profit
-- Story 4.7: Time-Based Exit and Auto Square-Off

CREATE TABLE IF NOT EXISTS positions (
    id SERIAL PRIMARY KEY,
    account_id UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    symbol VARCHAR(50) NOT NULL,
    timeframe VARCHAR(10) NOT NULL,
    direction VARCHAR(10) NOT NULL CHECK (direction IN ('LONG', 'SHORT')),
    entry_price NUMERIC(12,4) NOT NULL CHECK (entry_price > 0),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    sl_price NUMERIC(12,4) NOT NULL CHECK (sl_price > 0),
    sl_order_id VARCHAR(100),
    status VARCHAR(20) DEFAULT 'OPEN',
    opened_at TIMESTAMPTZ DEFAULT NOW(),
    closed_at TIMESTAMPTZ,
    trailing_sl_active BOOLEAN DEFAULT FALSE,
    peak_profit NUMERIC(12,4) DEFAULT 0,
    initial_sl_distance NUMERIC(12,4),
    exit_price NUMERIC(12,4),
    exit_reason VARCHAR(50)
);

CREATE INDEX IF NOT EXISTS idx_positions_account_id ON positions(account_id);
CREATE INDEX IF NOT EXISTS idx_positions_symbol ON positions(symbol);
CREATE INDEX IF NOT EXISTS idx_positions_status ON positions(status);
