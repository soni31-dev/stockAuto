-- Migration 040: Seed high-impact NSE/global events for 2026.
--
-- These dates are scheduled at time of writing (2026-04-30). Operators
-- should review and update via the /events API as actual schedules change
-- (e.g., RBI policy dates often shift by 1-2 days).
--
-- Times in IST. NULL event_time = all-day risk.

INSERT INTO event_calendar
    (event_type, event_date, event_time, symbol, risk_level,
     confidence_adjustment, position_size_multiplier, trading_enabled, notes)
VALUES
-- RBI Monetary Policy Committee — bi-monthly
('RBI_POLICY',     '2026-02-06', '10:00', NULL, 'HIGH', -10, 0.5, TRUE, 'RBI MPC'),
('RBI_POLICY',     '2026-04-08', '10:00', NULL, 'HIGH', -10, 0.5, TRUE, 'RBI MPC'),
('RBI_POLICY',     '2026-06-05', '10:00', NULL, 'HIGH', -10, 0.5, TRUE, 'RBI MPC'),
('RBI_POLICY',     '2026-08-07', '10:00', NULL, 'HIGH', -10, 0.5, TRUE, 'RBI MPC'),
('RBI_POLICY',     '2026-10-08', '10:00', NULL, 'HIGH', -10, 0.5, TRUE, 'RBI MPC'),
('RBI_POLICY',     '2026-12-04', '10:00', NULL, 'HIGH', -10, 0.5, TRUE, 'RBI MPC'),

-- US Fed FOMC decisions (IST = 23:30 same day or 00:30 next day depending DST)
-- Stored as HIGH-impact for the IST date the announcement lands
('US_FED_DECISION','2026-01-29', '00:30', NULL, 'HIGH', -10, 0.5, TRUE, 'FOMC'),
('US_FED_DECISION','2026-03-19', '23:30', NULL, 'HIGH', -10, 0.5, TRUE, 'FOMC'),
('US_FED_DECISION','2026-04-30', '23:30', NULL, 'HIGH', -10, 0.5, TRUE, 'FOMC'),
('US_FED_DECISION','2026-06-18', '23:30', NULL, 'HIGH', -10, 0.5, TRUE, 'FOMC'),
('US_FED_DECISION','2026-07-30', '23:30', NULL, 'HIGH', -10, 0.5, TRUE, 'FOMC'),
('US_FED_DECISION','2026-09-17', '23:30', NULL, 'HIGH', -10, 0.5, TRUE, 'FOMC'),
('US_FED_DECISION','2026-10-29', '23:30', NULL, 'HIGH', -10, 0.5, TRUE, 'FOMC'),
('US_FED_DECISION','2026-12-10', '00:30', NULL, 'HIGH', -10, 0.5, TRUE, 'FOMC'),

-- Indian Union Budget — first day of February
('UNION_BUDGET',   '2026-02-01', '11:00', NULL, 'HIGH', -15, 0.0, FALSE, 'Budget speech — markets often closed/very volatile'),

-- F&O Expiry — last Thursday each month (highest-impact MEDIUM)
('FO_EXPIRY',      '2026-01-29', '15:30', NULL, 'MEDIUM', -5, 0.5, TRUE, 'Monthly F&O expiry'),
('FO_EXPIRY',      '2026-02-26', '15:30', NULL, 'MEDIUM', -5, 0.5, TRUE, 'Monthly F&O expiry'),
('FO_EXPIRY',      '2026-03-26', '15:30', NULL, 'MEDIUM', -5, 0.5, TRUE, 'Monthly F&O expiry'),
('FO_EXPIRY',      '2026-04-30', '15:30', NULL, 'MEDIUM', -5, 0.5, TRUE, 'Monthly F&O expiry'),
('FO_EXPIRY',      '2026-05-28', '15:30', NULL, 'MEDIUM', -5, 0.5, TRUE, 'Monthly F&O expiry'),
('FO_EXPIRY',      '2026-06-25', '15:30', NULL, 'MEDIUM', -5, 0.5, TRUE, 'Monthly F&O expiry'),
('FO_EXPIRY',      '2026-07-30', '15:30', NULL, 'MEDIUM', -5, 0.5, TRUE, 'Monthly F&O expiry'),
('FO_EXPIRY',      '2026-08-27', '15:30', NULL, 'MEDIUM', -5, 0.5, TRUE, 'Monthly F&O expiry'),
('FO_EXPIRY',      '2026-09-24', '15:30', NULL, 'MEDIUM', -5, 0.5, TRUE, 'Monthly F&O expiry'),
('FO_EXPIRY',      '2026-10-29', '15:30', NULL, 'MEDIUM', -5, 0.5, TRUE, 'Monthly F&O expiry'),
('FO_EXPIRY',      '2026-11-26', '15:30', NULL, 'MEDIUM', -5, 0.5, TRUE, 'Monthly F&O expiry'),
('FO_EXPIRY',      '2026-12-31', '15:30', NULL, 'MEDIUM', -5, 0.5, TRUE, 'Monthly F&O expiry')

ON CONFLICT DO NOTHING;
