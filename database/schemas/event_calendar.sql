-- Event Calendar Table
-- Stores market events for event-aware trading adjustments
-- Part of Epic 5: Event-Aware Trading

CREATE TABLE IF NOT EXISTS event_calendar (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    event_type VARCHAR(30) NOT NULL CHECK (event_type IN (
        'RBI_POLICY', 'FO_EXPIRY', 'UNION_BUDGET', 'ELECTION_RESULTS',
        'US_FED_DECISION', 'EARNINGS_SEASON', 'QUARTERLY_RESULTS',
        'CORPORATE_ACTION', 'CUSTOM'
    )),
    event_date DATE NOT NULL,
    event_time TIME WITHOUT TIME ZONE,
    symbol VARCHAR(20),
    risk_level VARCHAR(10) NOT NULL DEFAULT 'MEDIUM' CHECK (risk_level IN ('HIGH', 'MEDIUM', 'LOW')),
    confidence_adjustment INTEGER NOT NULL DEFAULT 0 CHECK (confidence_adjustment BETWEEN -20 AND 20),
    position_size_multiplier NUMERIC(3, 2) NOT NULL DEFAULT 1.0 CHECK (position_size_multiplier >= 0.0 AND position_size_multiplier <= 1.0),
    trading_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    notes TEXT,
    is_recurring BOOLEAN NOT NULL DEFAULT FALSE,
    recurrence_pattern VARCHAR(50),
    is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Indexes for fast lookups
CREATE INDEX IF NOT EXISTS idx_event_calendar_date ON event_calendar(event_date);
CREATE INDEX IF NOT EXISTS idx_event_calendar_type ON event_calendar(event_type);
CREATE INDEX IF NOT EXISTS idx_event_calendar_active ON event_calendar(is_deleted) WHERE is_deleted = FALSE;
CREATE INDEX IF NOT EXISTS idx_event_calendar_symbol ON event_calendar(symbol) WHERE symbol IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_event_calendar_unique_global ON event_calendar(event_type, event_date) WHERE symbol IS NULL AND is_deleted = FALSE;

-- Add comments for documentation
COMMENT ON TABLE event_calendar IS 'Market events calendar for event-aware trading adjustments';
COMMENT ON COLUMN event_calendar.event_type IS 'Type of market event (RBI_POLICY, FO_EXPIRY, etc.)';
COMMENT ON COLUMN event_calendar.event_date IS 'Date of the event';
COMMENT ON COLUMN event_calendar.event_time IS 'Optional time of the event (NULL if all-day)';
COMMENT ON COLUMN event_calendar.symbol IS 'Affected symbol (NULL means ALL symbols)';
COMMENT ON COLUMN event_calendar.risk_level IS 'Impact level: HIGH, MEDIUM, LOW';
COMMENT ON COLUMN event_calendar.confidence_adjustment IS 'Points to add to confidence threshold (-20 to +20)';
COMMENT ON COLUMN event_calendar.position_size_multiplier IS 'Position size multiplier (0.0 to 1.0, e.g., 0.5 = 50% size)';
COMMENT ON COLUMN event_calendar.trading_enabled IS 'If FALSE, no trading allowed on this event day';
COMMENT ON COLUMN event_calendar.is_recurring IS 'Whether this event repeats on a schedule';
COMMENT ON COLUMN event_calendar.recurrence_pattern IS 'Recurrence rule (e.g., last_thursday_monthly, quarterly)';
COMMENT ON COLUMN event_calendar.is_deleted IS 'Soft-delete flag (TRUE = archived)';

-- Reuse existing trigger function
CREATE TRIGGER update_event_calendar_updated_at
    BEFORE UPDATE ON event_calendar
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();
