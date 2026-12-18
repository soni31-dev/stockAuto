-- Undo migration 050: put back the confidence floor it replaced.
BEGIN;

UPDATE system_config c SET parameter_value = a.parameter_value, default_value = a.default_value
FROM migration_archive.m050_system_config a WHERE c.parameter_name = a.parameter_name;
DROP TABLE migration_archive.m050_system_config;

DELETE FROM schema_migrations WHERE filename = '050_live_min_confidence_70.sql';
COMMIT;
