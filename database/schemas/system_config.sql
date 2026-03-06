-- System Configuration Table
-- Stores 150+ runtime configuration parameters
-- Enables hot-reload without code deployment

CREATE TABLE IF NOT EXISTS system_config (
    id SERIAL PRIMARY KEY,
    parameter_name TEXT NOT NULL UNIQUE,
    parameter_value TEXT NOT NULL,
    data_type TEXT NOT NULL CHECK (data_type IN ('int', 'float', 'bool', 'string', 'json')),
    category TEXT NOT NULL,  -- e.g., 'risk_management', 'pattern_detection', 'timeframes'
    min_value NUMERIC,
    max_value NUMERIC,
    default_value TEXT NOT NULL,
    description TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    is_editable BOOLEAN DEFAULT TRUE,  -- Some params should not be changed at runtime

    -- Validation constraints
    CONSTRAINT valid_numeric_range CHECK (
        (min_value IS NULL AND max_value IS NULL) OR
        (min_value IS NOT NULL AND max_value IS NOT NULL AND min_value <= max_value)
    )
);

-- Indexes for fast lookups
CREATE INDEX IF NOT EXISTS idx_system_config_category ON system_config(category);
CREATE INDEX IF NOT EXISTS idx_system_config_name ON system_config(parameter_name);
CREATE INDEX IF NOT EXISTS idx_system_config_editable ON system_config(is_editable) WHERE is_editable = TRUE;

-- Add comments for documentation
COMMENT ON TABLE system_config IS '150+ runtime configuration parameters for system behavior';
COMMENT ON COLUMN system_config.parameter_name IS 'Unique parameter identifier (e.g., max_daily_loss_pct)';
COMMENT ON COLUMN system_config.parameter_value IS 'Current value as string (cast based on data_type)';
COMMENT ON COLUMN system_config.data_type IS 'Type for casting: int, float, bool, string, json';
COMMENT ON COLUMN system_config.category IS 'Grouping for UI and logical organization';
COMMENT ON COLUMN system_config.min_value IS 'Minimum allowed value (for numeric types)';
COMMENT ON COLUMN system_config.max_value IS 'Maximum allowed value (for numeric types)';
COMMENT ON COLUMN system_config.default_value IS 'Factory default value (for reset functionality)';
COMMENT ON COLUMN system_config.is_editable IS 'If false, parameter cannot be changed at runtime';

-- Create updated_at trigger
CREATE TRIGGER update_system_config_updated_at
    BEFORE UPDATE ON system_config
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- Insert example configuration parameters (will be expanded in later stories)
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('max_daily_loss_pct', '3.0', 'float', 'risk_management', 1.0, 10.0, '3.0', 'Maximum daily loss as % of capital', TRUE),
    ('risk_per_trade_pct', '1.0', 'float', 'risk_management', 0.5, 2.0, '1.0', 'Risk per trade as % of capital', TRUE),
    ('max_open_positions', '3', 'int', 'risk_management', 1, 10, '3', 'Maximum concurrent open positions', TRUE),
    ('per_stock_allocation_pct', '20.0', 'float', 'risk_management', 5.0, 50.0, '20.0', 'Maximum % of capital per stock', TRUE),
    ('environment', 'development', 'string', 'system', NULL, NULL, 'development', 'Runtime environment: development, paper_trading, production', FALSE)
ON CONFLICT (parameter_name) DO NOTHING;
