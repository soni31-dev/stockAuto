-- Default recurring market events for 2026
-- Part of Epic 5: Event-Aware Trading
-- Idempotent: uses ON CONFLICT to skip existing entries

-- F&O Expiry: Last Thursday of each month (2026)
INSERT INTO event_calendar (event_type, event_date, risk_level, confidence_adjustment, position_size_multiplier, is_recurring, recurrence_pattern, notes)
VALUES
    ('FO_EXPIRY', '2026-01-29', 'HIGH', 10, 0.70, TRUE, 'last_thursday_monthly', 'F&O Monthly Expiry - January 2026'),
    ('FO_EXPIRY', '2026-02-26', 'HIGH', 10, 0.70, TRUE, 'last_thursday_monthly', 'F&O Monthly Expiry - February 2026'),
    ('FO_EXPIRY', '2026-03-26', 'HIGH', 10, 0.70, TRUE, 'last_thursday_monthly', 'F&O Monthly Expiry - March 2026'),
    ('FO_EXPIRY', '2026-04-30', 'HIGH', 10, 0.70, TRUE, 'last_thursday_monthly', 'F&O Monthly Expiry - April 2026'),
    ('FO_EXPIRY', '2026-05-28', 'HIGH', 10, 0.70, TRUE, 'last_thursday_monthly', 'F&O Monthly Expiry - May 2026'),
    ('FO_EXPIRY', '2026-06-25', 'HIGH', 10, 0.70, TRUE, 'last_thursday_monthly', 'F&O Monthly Expiry - June 2026'),
    ('FO_EXPIRY', '2026-07-30', 'HIGH', 10, 0.70, TRUE, 'last_thursday_monthly', 'F&O Monthly Expiry - July 2026'),
    ('FO_EXPIRY', '2026-08-27', 'HIGH', 10, 0.70, TRUE, 'last_thursday_monthly', 'F&O Monthly Expiry - August 2026'),
    ('FO_EXPIRY', '2026-09-24', 'HIGH', 10, 0.70, TRUE, 'last_thursday_monthly', 'F&O Monthly Expiry - September 2026'),
    ('FO_EXPIRY', '2026-10-29', 'HIGH', 10, 0.70, TRUE, 'last_thursday_monthly', 'F&O Monthly Expiry - October 2026'),
    ('FO_EXPIRY', '2026-11-26', 'HIGH', 10, 0.70, TRUE, 'last_thursday_monthly', 'F&O Monthly Expiry - November 2026'),
    ('FO_EXPIRY', '2026-12-31', 'HIGH', 10, 0.70, TRUE, 'last_thursday_monthly', 'F&O Monthly Expiry - December 2026')
ON CONFLICT (event_type, event_date) WHERE symbol IS NULL AND is_deleted = FALSE DO NOTHING;

-- RBI Monetary Policy: Bimonthly schedule (2026)
INSERT INTO event_calendar (event_type, event_date, risk_level, confidence_adjustment, position_size_multiplier, is_recurring, recurrence_pattern, notes)
VALUES
    ('RBI_POLICY', '2026-02-06', 'HIGH', 15, 0.50, TRUE, 'bimonthly', 'RBI Monetary Policy - February 2026'),
    ('RBI_POLICY', '2026-04-08', 'HIGH', 15, 0.50, TRUE, 'bimonthly', 'RBI Monetary Policy - April 2026'),
    ('RBI_POLICY', '2026-06-05', 'HIGH', 15, 0.50, TRUE, 'bimonthly', 'RBI Monetary Policy - June 2026'),
    ('RBI_POLICY', '2026-08-07', 'HIGH', 15, 0.50, TRUE, 'bimonthly', 'RBI Monetary Policy - August 2026'),
    ('RBI_POLICY', '2026-10-02', 'HIGH', 15, 0.50, TRUE, 'bimonthly', 'RBI Monetary Policy - October 2026'),
    ('RBI_POLICY', '2026-12-04', 'HIGH', 15, 0.50, TRUE, 'bimonthly', 'RBI Monetary Policy - December 2026')
ON CONFLICT (event_type, event_date) WHERE symbol IS NULL AND is_deleted = FALSE DO NOTHING;

-- US Fed Decisions: 8 FOMC meetings per year (2026 schedule)
INSERT INTO event_calendar (event_type, event_date, event_time, risk_level, confidence_adjustment, position_size_multiplier, is_recurring, recurrence_pattern, notes)
VALUES
    ('US_FED_DECISION', '2026-01-28', '19:30:00', 'HIGH', 10, 0.80, TRUE, '8_per_year', 'FOMC Decision - January 2026'),
    ('US_FED_DECISION', '2026-03-18', '19:30:00', 'HIGH', 10, 0.80, TRUE, '8_per_year', 'FOMC Decision - March 2026'),
    ('US_FED_DECISION', '2026-05-06', '19:30:00', 'HIGH', 10, 0.80, TRUE, '8_per_year', 'FOMC Decision - May 2026'),
    ('US_FED_DECISION', '2026-06-17', '19:30:00', 'HIGH', 10, 0.80, TRUE, '8_per_year', 'FOMC Decision - June 2026'),
    ('US_FED_DECISION', '2026-07-29', '19:30:00', 'HIGH', 10, 0.80, TRUE, '8_per_year', 'FOMC Decision - July 2026'),
    ('US_FED_DECISION', '2026-09-16', '19:30:00', 'HIGH', 10, 0.80, TRUE, '8_per_year', 'FOMC Decision - September 2026'),
    ('US_FED_DECISION', '2026-11-04', '19:30:00', 'HIGH', 10, 0.80, TRUE, '8_per_year', 'FOMC Decision - November 2026'),
    ('US_FED_DECISION', '2026-12-16', '19:30:00', 'HIGH', 10, 0.80, TRUE, '8_per_year', 'FOMC Decision - December 2026')
ON CONFLICT (event_type, event_date) WHERE symbol IS NULL AND is_deleted = FALSE DO NOTHING;
