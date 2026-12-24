-- Undo migration 064. The switch state goes to the migration_archive schema,
-- and re-applying 064 brings it back. CHECK the switches before trading on the
-- older code: it does not keep them over a restart.
BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;
CREATE TABLE migration_archive.m064_system_config AS
SELECT * FROM system_config
 WHERE parameter_name IN ('kill_switch_global_stop', 'kill_switch_stopped_accounts');

DELETE FROM system_config
 WHERE parameter_name IN ('kill_switch_global_stop', 'kill_switch_stopped_accounts');

DELETE FROM schema_migrations WHERE filename = '064_kill_switch_state.sql';
COMMIT;
