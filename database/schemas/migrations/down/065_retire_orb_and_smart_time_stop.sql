-- Undo migration 065: the retired settings go back as they were.
BEGIN;

INSERT INTO system_config SELECT * FROM migration_archive.m065_system_config
ON CONFLICT (parameter_name) DO NOTHING;
DROP TABLE migration_archive.m065_system_config;

DELETE FROM schema_migrations WHERE filename = '065_retire_orb_and_smart_time_stop.sql';
COMMIT;
