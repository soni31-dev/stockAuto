-- Risk Management Configuration Parameters
-- Story 4.1: Position Sizing with 1% Risk Per Trade
-- Story 4.2: Daily Loss Limit Enforcement (3% Max)
--
-- These are system-level risk parameters stored in system_config.
-- Per-account overrides for risk_per_trade_pct, max_symbol_allocation_pct,
-- max_open_positions, and daily_loss_limit_pct are handled via account_config
-- table (Story 3A.5).
--
-- Percentage values stored as percentage numbers (1.0 = 1%, 20.0 = 20%).
-- Code converts to decimal fractions (0.01, 0.20) via RiskConfig.from_dict().

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('risk_per_trade_pct', '1.0', 'float', 'risk', 0.5, 2.0, '1.0', '% of capital risked per trade (1% = 1.0)', FALSE),
    ('max_symbol_allocation_pct', '20.0', 'float', 'risk', 5.0, 50.0, '20.0', 'Max % of capital per single stock (20% = 20.0)', TRUE),
    ('max_open_positions', '3', 'int', 'risk', 1, 10, '3', 'Max concurrent open positions', TRUE),
    ('sl_min_distance_pct', '0.5', 'float', 'risk', 0.1, 2.0, '0.5', 'Min SL distance as % of entry price (0.5% = 0.5)', TRUE),
    ('sl_max_distance_pct', '5.0', 'float', 'risk', 2.0, 15.0, '5.0', 'Max SL distance as % of entry price (5% = 5.0)', TRUE),
    ('max_quantity_sanity', '10000', 'int', 'risk', 1000, 100000, '10000', 'Max shares per position (sanity check)', TRUE),
    ('daily_loss_limit_pct', '3.0', 'float', 'risk', 1.0, 10.0, '3.0', 'Max daily loss before halting trading (3% = 3.0)', FALSE),
    ('daily_loss_alert_threshold_pct', '2.0', 'float', 'risk', 0.5, 2.9, '2.0', 'Daily loss warning threshold (2% = 2.0)', TRUE),
    ('sl_atr_multiplier_5m', '1.5', 'float', 'risk', 0.5, 5.0, '1.5', 'ATR multiplier for 5-minute SL calculation', TRUE),
    ('sl_atr_multiplier_15m', '1.5', 'float', 'risk', 0.5, 5.0, '1.5', 'ATR multiplier for 15-minute SL calculation', TRUE),
    ('sl_atr_multiplier_1h', '2.0', 'float', 'risk', 0.5, 5.0, '2.0', 'ATR multiplier for 1-hour SL calculation', TRUE),
    ('trailing_sl_activation_r', '1.0', 'float', 'risk', 0.5, 2.0, '1.0', 'R-multiple threshold to activate trailing SL (1.0 = 1R)', TRUE),
    ('trailing_sl_lock_pct', '0.80', 'float', 'risk', 0.50, 0.95, '0.80', 'Fraction of peak profit locked by trailing SL (0.80 = 80%)', TRUE),
    ('trailing_sl_modification_threshold_pct', '0.003', 'float', 'risk', 0.001, 0.01, '0.003', 'Min price change as fraction of entry to trigger SL modification', TRUE),
    ('new_trade_cutoff_time', '15:00', 'string', 'risk', NULL, NULL, '15:00', 'IST time to stop accepting new trade signals (HH:MM)', TRUE),
    ('auto_squareoff_time', '15:20', 'string', 'risk', NULL, NULL, '15:20', 'IST time to auto-close all positions (HH:MM)', TRUE),
    ('auto_squareoff_warning_minutes', '10', 'int', 'risk', 5, 30, '10', 'Minutes before squareoff to send warning alerts', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
