-- Per-Account Parameter Definitions in system_config
-- Story 3A.5: Per-Account Configuration System
--
-- These parameters can be overridden per-account via account_config table.
-- The per-account parameter list is defined in code (ConfigResolver.get_per_account_parameters())
-- but these seed entries ensure the parameters exist in system_config with proper metadata
-- for validation (data_type, min_value, max_value, default_value).
--
-- NOTE: Parameters below also exist in risk_config.sql with category='risk'.
-- These per_account entries are inserted only if risk_config.sql has not already
-- seeded them. The ON CONFLICT DO NOTHING ensures first-seeded values win.
-- Overlapping parameters: risk_per_trade_pct, max_open_positions,
-- daily_loss_limit_pct, max_symbol_allocation_pct, sl_atr_multiplier_5m,
-- sl_atr_multiplier_15m, sl_atr_multiplier_1h, trailing_sl_activation_r,
-- trailing_sl_lock_pct, trailing_sl_modification_threshold_pct,
-- new_trade_cutoff_time, auto_squareoff_time, auto_squareoff_warning_minutes.

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('capital_amount', '0', 'float', 'per_account', 0, 10000000, '0', 'Trading capital for this account', TRUE),
    ('risk_per_trade_pct', '1.0', 'float', 'per_account', 0.5, 2.0, '1.0', '% of capital risked per trade', TRUE),
    ('daily_loss_limit_pct', '3.0', 'float', 'per_account', 1.0, 10.0, '3.0', 'Max daily loss before halting', TRUE),
    ('max_symbol_allocation_pct', '20.0', 'float', 'per_account', 5.0, 50.0, '20.0', 'Max capital per single stock', TRUE),
    ('max_open_positions', '3', 'int', 'per_account', 1, 10, '3', 'Max concurrent positions', TRUE),
    ('sl_atr_multiplier_5m', '1.5', 'float', 'per_account', 0.5, 5.0, '1.5', 'ATR multiplier for 5-minute SL', TRUE),
    ('sl_atr_multiplier_15m', '1.5', 'float', 'per_account', 0.5, 5.0, '1.5', 'ATR multiplier for 15-minute SL', TRUE),
    ('sl_atr_multiplier_1h', '2.0', 'float', 'per_account', 0.5, 5.0, '2.0', 'ATR multiplier for 1-hour SL', TRUE),
    ('trailing_sl_activation_r', '1.0', 'float', 'per_account', 0.5, 2.0, '1.0', 'R-multiple to activate trailing SL', TRUE),
    ('trailing_sl_lock_pct', '0.80', 'float', 'per_account', 0.50, 0.95, '0.80', 'Fraction of peak profit locked', TRUE),
    ('trailing_sl_modification_threshold_pct', '0.003', 'float', 'per_account', 0.001, 0.01, '0.003', 'Min change to trigger SL modify', TRUE),
    ('new_trade_cutoff_time', '15:00', 'string', 'per_account', NULL, NULL, '15:00', 'IST time to stop new trades (HH:MM)', TRUE),
    ('auto_squareoff_time', '15:20', 'string', 'per_account', NULL, NULL, '15:20', 'IST time to auto-close positions (HH:MM)', TRUE),
    ('auto_squareoff_warning_minutes', '10', 'int', 'per_account', 5, 30, '10', 'Minutes before squareoff to warn', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
