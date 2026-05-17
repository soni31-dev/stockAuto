-- Migration 043: paper_capital as a config-driven value.
--
-- Previously hardcoded to ₹5,00,000 in backend/api/routes/paper_trading.py.
-- Making it a system_config row lets operators rescale paper trading
-- without a code deploy.
--
-- Default is ₹1,00,000 — matches the latest operator decision to size
-- paper trading down so the dashboard P&L pace matches the actual capital
-- the client will deposit for the live trial.

INSERT INTO system_config
    (parameter_name, parameter_value, data_type, category, default_value, description)
VALUES
('paper_capital',  '100000', 'float', 'paper_trading', '100000',
 'Paper trading capital base in INR — drives sizing, drawdown, and dashboard P&L %')
ON CONFLICT (parameter_name) DO NOTHING;
