-- Migration 059: audit_log records whether an event is for one account or all.
--
-- The global kill switch used to put the text "ALL" in audit_log.account_id (a
-- UUID), so its audit row could never be written. account_id is already
-- nullable; a global event now leaves it NULL and says scope = 'ALL'.
-- Re-applying after a downgrade brings back exactly the scopes it archived.

BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;

ALTER TABLE audit_log ADD COLUMN scope VARCHAR(10) NOT NULL DEFAULT 'ACCOUNT'
    CHECK (scope IN ('ALL', 'ACCOUNT'));

DO $$ BEGIN
    IF to_regclass('migration_archive.m059_audit_scope') IS NOT NULL THEN
        UPDATE audit_log l SET scope = a.scope
        FROM migration_archive.m059_audit_scope a WHERE l.id = a.id;
        DROP TABLE migration_archive.m059_audit_scope;
    END IF;
END $$;

COMMIT;
