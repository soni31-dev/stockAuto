-- ORB and the smart time-stop are gone from the code; take their settings out
-- of the settings editor. The orb_ranges table and its rows stay. The removed
-- settings are kept (as 050 and 052 do) so a downgrade can put them back.
BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;
CREATE TABLE IF NOT EXISTS migration_archive.m065_system_config AS
SELECT * FROM system_config
 WHERE category IN ('orb', 'orb_breakout', 'orb_risk')
    OR parameter_name LIKE 'orb\_%'
    OR parameter_name LIKE 'smart\_time\_stop\_%';

DELETE FROM system_config c USING migration_archive.m065_system_config a
 WHERE c.parameter_name = a.parameter_name;

COMMIT;
