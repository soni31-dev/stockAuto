-- The kill switches, saved so a restart keeps them. The app used to UPDATE a
-- row that no migration created, so nothing was ever saved.
BEGIN;

-- First put back the rows a downgrade kept, as they were (same id and dates).
DO $$
BEGIN
    IF to_regclass('migration_archive.m064_system_config') IS NOT NULL THEN
        INSERT INTO system_config SELECT * FROM migration_archive.m064_system_config
        ON CONFLICT (parameter_name) DO NOTHING;
        DROP TABLE migration_archive.m064_system_config;
    END IF;
END $$;

INSERT INTO system_config
    (parameter_name, parameter_value, data_type, category, default_value, description, is_editable)
VALUES
    ('kill_switch_global_stop', 'false', 'bool', 'risk_management', 'false',
     'Global kill switch: no new entries', false),
    ('kill_switch_stopped_accounts', '[]', 'json', 'risk_management', '[]',
     'Accounts whose kill switch is on: no new entries', false)
ON CONFLICT (parameter_name) DO NOTHING;

COMMIT;
