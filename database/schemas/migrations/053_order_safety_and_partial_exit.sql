-- Migration 053: order tracking, quote outages, and the partial-exit setting.
--
-- Re-applying after a downgrade brings back what it archived.

BEGIN;

CREATE SCHEMA IF NOT EXISTS migration_archive;
DO $$
DECLARE t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY['order_intents', 'quote_outages', 'symbol_halts'] LOOP
        IF to_regclass('migration_archive.' || t) IS NOT NULL THEN
            EXECUTE format('ALTER TABLE migration_archive.%I SET SCHEMA public', t);
        END IF;
    END LOOP;
END $$;

-- Every broker order, written BEFORE it is sent. "tag" goes to FYERS with the
-- order, so after a timeout or a crash the order book can be asked whether it
-- arrived. No foreign key: this outlives a deleted account.
CREATE TABLE IF NOT EXISTS order_intents (
    tag         TEXT PRIMARY KEY,
    account_id  TEXT NOT NULL,
    symbol      TEXT NOT NULL,
    purpose     TEXT NOT NULL CHECK (purpose IN ('ENTRY', 'STOP_LOSS', 'CLOSE')),
    status      TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN
                    ('PENDING', 'PLACED', 'REJECTED', 'NOT_PLACED', 'UNKNOWN', 'DONE')),
    parent_tag  TEXT,                -- the entry this order protects or undoes
    payload     JSONB NOT NULL,      -- what was sent
    request     JSONB,               -- entries: what is needed to protect a fill
    order_id    TEXT,
    message     TEXT,
    attempts    INTEGER NOT NULL DEFAULT 0,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_order_intents_open
    ON order_intents (account_id, symbol) WHERE status IN ('PENDING', 'UNKNOWN', 'PLACED');

-- Since when a held stock has had no live price; symbol '*' is the price feed
-- as a whole. In the database so that a restart doesn't start the clock again.
CREATE TABLE IF NOT EXISTS quote_outages (
    account_id  UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    mode        TEXT NOT NULL CHECK (mode IN ('PAPER', 'LIVE')),
    symbol      TEXT NOT NULL,
    since       TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (account_id, mode, symbol)
);

-- "No more trades in this stock today".
CREATE TABLE IF NOT EXISTS symbol_halts (
    account_id     UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    mode           TEXT NOT NULL CHECK (mode IN ('PAPER', 'LIVE')),
    symbol         TEXT NOT NULL,
    halt_date      DATE NOT NULL,
    reason         TEXT NOT NULL,
    close_attempts INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account_id, mode, symbol, halt_date)
);

-- Sell half at 1R? The positions' copy is the setting when they were opened.
ALTER TABLE trading_settings ADD COLUMN IF NOT EXISTS partial_exit_1r BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE paper_positions ADD COLUMN IF NOT EXISTS partial_exit_1r BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE positions ADD COLUMN IF NOT EXISTS partial_exit_1r BOOLEAN NOT NULL DEFAULT FALSE;

-- Every exit order of a trade as [[price, quantity], ...], for exact charges.
-- A live trade is one row and lists them all. A paper trade's half sold at 1R
-- is a row of its own, so the other row lists that half as an earlier exit.
ALTER TABLE positions ADD COLUMN IF NOT EXISTS exit_fills JSONB;
ALTER TABLE paper_positions ADD COLUMN IF NOT EXISTS earlier_exits JSONB;

-- A halt can now come from a quote outage, when the P&L isn't known.
ALTER TABLE trading_halts ADD COLUMN IF NOT EXISTS reason TEXT NOT NULL DEFAULT 'DAILY_LOSS_LIMIT';
ALTER TABLE trading_halts ALTER COLUMN net_pnl DROP NOT NULL;
ALTER TABLE trading_halts ALTER COLUMN loss_limit DROP NOT NULL;

DO $$ BEGIN
    IF to_regclass('migration_archive.m053_settings') IS NOT NULL THEN
        UPDATE trading_settings s SET partial_exit_1r = TRUE
        FROM migration_archive.m053_settings a
        WHERE (s.account_id, s.mode) = (a.account_id, a.mode);
        UPDATE paper_positions p
        SET partial_exit_1r = a.partial_exit_1r, earlier_exits = a.earlier_exits
        FROM migration_archive.m053_paper a WHERE p.id = a.id;
        UPDATE positions p
        SET partial_exit_1r = a.partial_exit_1r, exit_fills = a.exit_fills
        FROM migration_archive.m053_live a WHERE p.id = a.id;
        UPDATE trading_halts h
        SET reason = a.reason, net_pnl = a.net_pnl, loss_limit = a.loss_limit
        FROM migration_archive.m053_halts a
        WHERE (h.account_id, h.mode, h.halt_date) = (a.account_id, a.mode, a.halt_date);
        DROP TABLE migration_archive.m053_settings, migration_archive.m053_paper,
                   migration_archive.m053_live, migration_archive.m053_halts;
    END IF;
END $$;

-- Migrations run as postgres; the app connects as trading_user.
ALTER TABLE order_intents OWNER TO trading_user;
ALTER TABLE quote_outages OWNER TO trading_user;
ALTER TABLE symbol_halts OWNER TO trading_user;

COMMIT;
