-- Migration 045: update live-trading risk parameters for ₹5L capital.
--
-- live_max_position_value: 30% of ₹5L = ₹1,50,000 per trade
-- live_daily_loss_cap:     5% of ₹5L = ₹25,000 max loss per day
-- live_capital:            ₹5,00,000
-- live_min_confidence:     65 (was 60; data shows 60-65 band worst net WR)
-- live_trading_enabled:    stays false — operator enables via UI toggle
UPDATE system_config SET parameter_value = '150000', default_value = '150000'
WHERE parameter_name = 'live_max_position_value';

UPDATE system_config SET parameter_value = '25000', default_value = '25000'
WHERE parameter_name = 'live_daily_loss_cap';

UPDATE system_config SET parameter_value = '500000', default_value = '500000'
WHERE parameter_name = 'live_capital';

UPDATE system_config SET parameter_value = '65', default_value = '65'
WHERE parameter_name = 'live_min_confidence';
