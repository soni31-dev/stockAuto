-- Migration 038: Create deployment_phases table for gradual capital deployment
-- Story 17.3: Gradual Capital Deployment (20%->40%->70%->100%)

CREATE TABLE IF NOT EXISTS deployment_phases (
    id SERIAL PRIMARY KEY,
    account_id INTEGER NOT NULL UNIQUE,
    current_phase INTEGER NOT NULL DEFAULT 1,
    capital_pct DOUBLE PRECISION NOT NULL DEFAULT 20.0,
    max_positions INTEGER NOT NULL DEFAULT 1,
    phase_start_date DATE NOT NULL DEFAULT CURRENT_DATE,
    phase_pnl DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    is_profitable BOOLEAN NOT NULL DEFAULT FALSE,
    approved_by VARCHAR(100),
    approved_at TIMESTAMPTZ,
    auto_revert BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Seed default deployment phase configs
INSERT INTO system_config (key, value, description, category)
VALUES
    ('deployment_phase_1_capital_pct', '20', 'Phase 1: Capital allocation %', 'deployment'),
    ('deployment_phase_1_max_positions', '1', 'Phase 1: Max concurrent positions', 'deployment'),
    ('deployment_phase_2_capital_pct', '40', 'Phase 2: Capital allocation %', 'deployment'),
    ('deployment_phase_2_max_positions', '2', 'Phase 2: Max concurrent positions', 'deployment'),
    ('deployment_phase_3_capital_pct', '70', 'Phase 3: Capital allocation %', 'deployment'),
    ('deployment_phase_3_max_positions', '3', 'Phase 3: Max concurrent positions', 'deployment'),
    ('deployment_phase_4_capital_pct', '100', 'Phase 4: Capital allocation %', 'deployment'),
    ('deployment_phase_4_max_positions', '3', 'Phase 4: Max concurrent positions', 'deployment')
ON CONFLICT (key) DO NOTHING;
