-- Migration 050: raise live_min_confidence to the 70-point floor.
--
-- The floor itself is MIN_CONFIDENCE (backend/core/config.py, default 70) and
-- the live gate enforces max(MIN_CONFIDENCE, live_min_confidence). This keeps
-- the stored value — which the dashboard shows — consistent with that.
BEGIN;

-- What the downgrade puts back (down/050_live_min_confidence_70.sql).
CREATE SCHEMA IF NOT EXISTS migration_archive;
CREATE TABLE IF NOT EXISTS migration_archive.m050_system_config AS
    SELECT parameter_name, parameter_value, default_value FROM system_config
    WHERE parameter_name = 'live_min_confidence';

UPDATE system_config SET parameter_value = '70'
WHERE parameter_name = 'live_min_confidence'
  AND parameter_value ~ '^[0-9]+$' AND parameter_value::int < 70;

UPDATE system_config SET default_value = '70'
WHERE parameter_name = 'live_min_confidence';

COMMIT;
