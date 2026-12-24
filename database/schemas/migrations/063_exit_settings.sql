-- Migration 063: the exit settings behind the one paper/live exit decision.
-- The target (in units of risk) and trailing are edited in Trading Settings and
-- stamped on each position at entry, like partial_exit_1r.
BEGIN;

ALTER TABLE trading_settings
    ADD COLUMN IF NOT EXISTS target_r NUMERIC(6,2) NOT NULL DEFAULT 2,
    ADD COLUMN IF NOT EXISTS trailing_enabled BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE paper_positions
    ADD COLUMN IF NOT EXISTS target_r NUMERIC(6,2) NOT NULL DEFAULT 2,
    ADD COLUMN IF NOT EXISTS trailing_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS initial_sl_distance NUMERIC(12,4);
ALTER TABLE positions
    ADD COLUMN IF NOT EXISTS target_r NUMERIC(6,2) NOT NULL DEFAULT 2,
    ADD COLUMN IF NOT EXISTS trailing_enabled BOOLEAN NOT NULL DEFAULT TRUE;

-- Put back what an earlier downgrade archived.
CREATE SCHEMA IF NOT EXISTS migration_archive;
DO $$ BEGIN
    IF to_regclass('migration_archive.m063_trading_settings') IS NOT NULL THEN
        UPDATE trading_settings s
        SET target_r = a.target_r, trailing_enabled = a.trailing_enabled
        FROM migration_archive.m063_trading_settings a
        WHERE s.account_id = a.account_id AND s.mode = a.mode;
        DROP TABLE migration_archive.m063_trading_settings;
    END IF;
    IF to_regclass('migration_archive.m063_paper_positions') IS NOT NULL THEN
        UPDATE paper_positions p
        SET target_r = a.target_r, trailing_enabled = a.trailing_enabled,
            initial_sl_distance = a.initial_sl_distance
        FROM migration_archive.m063_paper_positions a WHERE p.id = a.id;
        DROP TABLE migration_archive.m063_paper_positions;
    END IF;
    IF to_regclass('migration_archive.m063_positions') IS NOT NULL THEN
        UPDATE positions p
        SET target_r = a.target_r, trailing_enabled = a.trailing_enabled
        FROM migration_archive.m063_positions a WHERE p.id = a.id;
        DROP TABLE migration_archive.m063_positions;
    END IF;
END $$;

COMMIT;
