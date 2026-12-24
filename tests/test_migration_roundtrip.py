"""Migrations 050+ up, down, and up again without losing anything.

Runs the real SQL and scripts/downgrade_db.sh on a throwaway database, filled
to production's size, with production's role owning the tables.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.core.charges import intraday_costs

pytestmark = [pytest.mark.database, pytest.mark.slow]

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / "database/schemas/migrations"
NEW = sorted(p.name for p in MIGRATIONS.glob("*.sql") if p.name >= "050")
DB = "migration_roundtrip_test"
TEMPLATE = "migration_template_test"
ACCOUNTS = ("aaaaaaaa-0000-4000-8000-000000000001", "aaaaaaaa-0000-4000-8000-000000000002")


def url(db):
    e = os.environ
    auth = e["DB_USER"] + (f":{e['DB_PASSWORD']}" if e.get("DB_PASSWORD") else "")
    return f"postgresql://{auth}@{e['DB_HOST']}:{e['DB_PORT']}/{db}"


def psql(sql, db=DB, check=True):
    r = subprocess.run(["psql", url(db), "-XqAt", "-v", "ON_ERROR_STOP=1"], input=sql,
                       capture_output=True, text=True)
    if check:
        assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def upgrade():
    for name in NEW:
        psql((MIGRATIONS / name).read_text())
        psql(f"INSERT INTO schema_migrations (filename) VALUES ('{name}')")


def downgrade(*args):
    return subprocess.run(
        [str(ROOT / "scripts/downgrade_db.sh"), *args], capture_output=True, text=True,
        env={**os.environ, "PSQL": f"psql {url(DB)}"})


def snapshot() -> dict:
    """Every public table's columns, row count and contents."""
    out = {}
    for table in psql("SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
                      "ORDER BY 1").split():
        columns = psql("SELECT column_name FROM information_schema.columns WHERE "
                       f"table_schema = 'public' AND table_name = '{table}' ORDER BY 1").split()
        for stamp in {"schema_migrations": ["applied_at"],
                      "system_config": ["updated_at"]}.get(table, []):   # set by a trigger
            columns.remove(stamp)
        out[table] = (columns, fingerprint(table, columns))
    return out


def fingerprint(table, columns):
    cols = ", ".join(f'"{c}"' for c in columns)
    return psql(f"SELECT count(*), md5(coalesce(string_agg(r::text, '|' ORDER BY r::text), '')) "
                f"FROM (SELECT {cols} FROM {table}) r")


SEED = f"""
INSERT INTO accounts (id, account_name, broker, capital_amount) VALUES
  ('{ACCOUNTS[0]}', 'one', 'fyers', 100000), ('{ACCOUNTS[1]}', 'two', 'fyers', 50000);

INSERT INTO system_config (parameter_name, parameter_value, data_type, category, default_value, description)
SELECT n, v, 'int', 'live_trading', v, 'original ' || n FROM (VALUES
  ('live_min_confidence', '65'), ('paper_capital', '500000'), ('live_capital', '500'),
  ('live_daily_loss_cap', '50'), ('daily_drawdown_loss_pct', '0')) c(n, v)
ON CONFLICT (parameter_name) DO UPDATE SET
  parameter_value = EXCLUDED.parameter_value, default_value = EXCLUDED.default_value,
  description = EXCLUDED.description;

-- As many paper trades as production has; a few still open, some losers.
INSERT INTO paper_positions (account_id, symbol, timeframe, direction, quantity, entry_price,
    current_price, stop_loss, target_price, confidence_score, pattern_name, status, entry_time,
    exit_time, exit_price, exit_reason, pnl)
SELECT 1, 'NSE:S' || i % 80 || '-EQ', '15M', d, q, e, x, e * 0.99, e * 1.02, 60 + i % 40,
    'Hammer (15M)', CASE WHEN i > 2350 THEN 'OPEN' ELSE 'CLOSED' END,
    '2026-04-01 10:00+05:30'::timestamptz + i * interval '3 hours',
    CASE WHEN i <= 2350 THEN '2026-04-01 12:00+05:30'::timestamptz + i * interval '3 hours' END,
    CASE WHEN i <= 2350 THEN x END, CASE WHEN i <= 2350 THEN 'TARGET_2R' END,
    round(((x - e) * q * CASE d WHEN 'LONG' THEN 1 ELSE -1 END)::numeric, 2)
FROM (SELECT i, CASE i % 3 WHEN 0 THEN 'SHORT' ELSE 'LONG' END AS d, 1 + i % 90 AS q,
             100 + i % 700 + 0.05 AS e, (100 + i % 700) * (1 + (i % 7 - 3) / 200.0) AS x
      FROM generate_series(1, 2353) i) s;

INSERT INTO positions (account_id, symbol, timeframe, direction, entry_price, quantity, sl_price,
    sl_order_id, status, exit_price, pnl, partial_exit_qty, partial_exit_price)
SELECT ('{{{",".join(ACCOUNTS)}}}'::uuid[])[1 + i % 2], 'NSE:L' || i || '-EQ', '15M', 'LONG', 100, 10, 99,
    'SL' || i, CASE WHEN i > 38 THEN 'OPEN' ELSE 'CLOSED' END,
    CASE WHEN i <= 38 THEN 103 END, CASE WHEN i <= 38 THEN 30 END,
    CASE WHEN i % 5 = 0 THEN 5 END, CASE WHEN i % 5 = 0 THEN 102 END
FROM generate_series(1, 40) i;

-- Constraint on the older schema differs between files; only these matter here.
INSERT INTO account_config (account_id, parameter_name, parameter_value, data_type)
VALUES ('{ACCOUNTS[0]}', 'trailing_sl_lock_pct', '55', 'float');
"""

# What the new version would have written before the rollback.
USED = f"""
INSERT INTO trading_settings (account_id, mode, total_capital, max_capital_per_trade,
    min_trade_value, daily_loss_limit, max_risk_per_trade, max_open_positions,
    max_trades_per_day, min_net_profit, min_net_rr, confidence_threshold, updated_by, partial_exit_1r)
VALUES ('{ACCOUNTS[0]}', 'PAPER', 30000, 10000, 2000, 1000, 300, 3, 10, 50, 1.5, 70, 'admin', TRUE),
       ('{ACCOUNTS[0]}', 'LIVE', 5000, 1000, 100, 50, 20, 1, 2, 5, 1.5, 80, 'admin', FALSE);
INSERT INTO settings_audit (account_id, mode, field, new_value, changed_by)
VALUES ('{ACCOUNTS[0]}', 'PAPER', 'total_capital', '30000', 'admin');
INSERT INTO trading_halts (account_id, mode, halt_date, net_pnl, loss_limit, reason)
VALUES ('{ACCOUNTS[0]}', 'PAPER', '2026-12-10', -1001, 1000, 'DAILY_LOSS_LIMIT'),
       ('{ACCOUNTS[0]}', 'PAPER', '2026-12-11', NULL, NULL, 'QUOTE_OUTAGE');
INSERT INTO signal_claims (signal_key) VALUES ('PAPER|x'), ('LIVE|y');
INSERT INTO quote_outages VALUES ('{ACCOUNTS[0]}', 'LIVE', '*', '2026-12-11 11:00+05:30');
INSERT INTO symbol_halts VALUES ('{ACCOUNTS[0]}', 'LIVE', 'NSE:X-EQ', '2026-12-11', 'NO_PRICE', 2);
INSERT INTO order_intents (tag, account_id, symbol, purpose, payload)
VALUES ('SA1', '{ACCOUNTS[0]}', 'NSE:X-EQ', 'ENTRY', '{{"qty": 4}}');
INSERT INTO order_intents (tag, account_id, symbol, purpose, status, payload, position_id)
SELECT 'SB' || n, '{ACCOUNTS[0]}', 'NSE:Y' || n || '-EQ', 'CLOSE', s, '{{}}', n
FROM unnest(ARRAY['CREATED', 'SENDING', 'ACCEPTED', 'REJECTED', 'UNKNOWN', 'FILLED',
                  'CANCELLED', 'RESOLVED']) WITH ORDINALITY AS x(s, n);
UPDATE paper_positions SET owner_account_id = '{ACCOUNTS[0]}', partial_exit_1r = (id % 2 = 0)
WHERE id % 3 = 0;
UPDATE positions SET partial_exit_1r = TRUE WHERE id % 4 = 0;
UPDATE positions SET exit_fills = '[[102, 5], [103, 5]]' WHERE id % 5 = 0;
UPDATE paper_positions SET earlier_exits = '[[102, 5]]' WHERE id % 7 = 0;
UPDATE paper_positions SET charges = 1.23, net_pnl = 4.56 WHERE id = 1;  -- not the default rates
"""


@pytest.fixture(scope="module")
def template():
    """A filled database at 049, as production is before the merge."""
    if not shutil.which("psql"):
        pytest.skip("psql is not installed")
    if psql("SELECT rolsuper FROM pg_roles WHERE rolname = current_user", "postgres") != "t":
        pytest.skip("needs a local superuser, to create a database and production's role")
    if not psql("SELECT 1 FROM pg_roles WHERE rolname = 'trading_user'", "postgres"):
        psql("CREATE ROLE trading_user LOGIN", "postgres")
    for db in (DB, TEMPLATE):
        psql(f"DROP DATABASE IF EXISTS {db}", "postgres")
    psql(f"CREATE DATABASE {DB}", "postgres")
    try:
        subprocess.run([str(ROOT / "scripts/create_test_db.sh")], check=True, capture_output=True,
                       env={**os.environ, "TEST_DATABASE_URL": url(DB)})
        psql("CREATE TABLE schema_migrations (filename TEXT PRIMARY KEY, "
             "applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW())")
        psql("".join(f"INSERT INTO schema_migrations (filename) VALUES ('{p.name}');"
                     for p in MIGRATIONS.glob("*.sql")))
        # The script above applies everything; start from production: 049.
        result = downgrade("049", "--yes")
        assert result.returncode == 0, result.stderr
        psql("DROP SCHEMA migration_archive CASCADE")
        psql(SEED)
        psql(f"ALTER DATABASE {DB} RENAME TO {TEMPLATE}", "postgres")
        yield
    finally:
        for db in (DB, TEMPLATE):
            psql(f"DROP DATABASE IF EXISTS {db}", "postgres")


@pytest.fixture
def database(template):
    """A copy of it, for one test."""
    psql(f"DROP DATABASE IF EXISTS {DB}", "postgres")
    psql(f"CREATE DATABASE {DB} TEMPLATE {TEMPLATE}", "postgres")


@pytest.fixture
def upgraded(database):
    upgrade()


def test_up_down_up(database):
    before = snapshot()
    assert before["paper_positions"][1].startswith("2353|")
    assert "charges" not in before["paper_positions"][0]

    def old_data_unchanged(*ignore):
        for table, (columns, contents) in before.items():
            if table not in ("schema_migrations", "system_config", *ignore):
                assert fingerprint(table, columns) == contents, table

    # 049 -> newest. Nothing that existed changes, except the intended config.
    upgrade()
    old_data_unchanged()
    assert psql("SELECT parameter_value FROM system_config "
                "WHERE parameter_name = 'live_min_confidence'") == "70"
    assert psql("SELECT count(*) FROM paper_positions WHERE status = 'CLOSED' "
                "AND (charges IS NULL OR net_pnl IS NULL)") == "0"
    for row in psql("SELECT entry_price, exit_price, quantity, direction, charges FROM "
                    "paper_positions WHERE status = 'CLOSED' ORDER BY id LIMIT 200").split("\n"):
        entry, exit_, qty, direction, charges = row.split("|")
        assert float(charges) == pytest.approx(
            float(intraday_costs(entry, exit_, int(qty), direction).charges), abs=0.011)
    owners = psql("SELECT DISTINCT tableowner FROM pg_tables WHERE tablename IN "
                  "('signal_claims', 'trading_settings', 'settings_audit', 'trading_halts', "
                  "'order_intents', 'quote_outages', 'symbol_halts')")
    assert owners == "trading_user"

    psql(USED)
    in_use = snapshot()

    # newest -> 049: exactly what was there before, schema and contents.
    result = downgrade("049", "--yes")
    assert result.returncode == 0, result.stderr
    assert snapshot() == before

    # ...and back: everything the new version stored has returned.
    upgrade()
    assert snapshot() == in_use
    assert psql("SELECT count(*) FROM pg_tables WHERE schemaname = 'migration_archive' "
                "AND tablename NOT IN ('m050_system_config', 'm052_system_config', "
                "'m065_system_config')") == "0"
    # So has the rule of one active close per position.
    for position, symbol in (("3", "NSE:NEW-EQ"), ("NULL", "NSE:Y3-EQ")):
        result = subprocess.run(
            ["psql", url(DB), "-XqAt", "-v", "ON_ERROR_STOP=1"], capture_output=True, text=True,
            input="INSERT INTO order_intents (tag, account_id, symbol, purpose, payload, "
                  f"position_id) VALUES ('DUP', '{ACCOUNTS[0]}', '{symbol}', 'CLOSE', '{{}}', "
                  f"{position})")
        assert "one_active_close" in result.stderr
    # The audit log's counter came back with it.
    psql(f"INSERT INTO settings_audit (account_id, mode, field, new_value, changed_by) "
         f"VALUES ('{ACCOUNTS[0]}', 'PAPER', 'x', '1', 'admin')")
    assert psql("SELECT max(id) FROM settings_audit") == "2"


def test_trades_made_while_rolled_back_survive(database):
    upgrade()
    assert downgrade("049", "--yes").returncode == 0
    count = int(psql("SELECT count(*) FROM paper_positions"))
    psql("INSERT INTO paper_positions (account_id, symbol, timeframe, direction, quantity, "
         "entry_price, exit_price, status, pnl) VALUES (1, 'NSE:NEW-EQ', '15M', 'LONG', 10, 100, 104, 'CLOSED', 40)")
    upgrade()
    assert int(psql("SELECT count(*) FROM paper_positions")) == count + 1
    assert psql("SELECT charges > 0 FROM paper_positions WHERE symbol = 'NSE:NEW-EQ'") == "t"


def test_one_step_at_a_time(upgraded):
    assert downgrade("053", "--yes").returncode == 0
    assert "position_id" not in snapshot()["order_intents"][0]
    for target, gone in (("052", "order_intents"), ("051", "trading_settings"),
                         ("050", "signal_claims")):
        count = psql("SELECT count(*) FROM paper_positions")
        assert downgrade(target, "--yes").returncode == 0
        assert psql(f"SELECT to_regclass('public.{gone}') IS NULL") == "t"
        assert psql("SELECT count(*) FROM paper_positions") == count
    assert downgrade("049", "--yes").returncode == 0
    upgrade()


def test_without_yes_it_only_says_what_it_would_do(upgraded):
    state = snapshot()
    result = downgrade("049")
    assert result.returncode == 0 and "will undo: 053" in result.stdout
    assert snapshot() == state
    assert "Nothing to undo" in downgrade(NEW[-1][:3]).stdout


def test_a_failing_downgrade_changes_nothing(upgraded):
    psql("ALTER TABLE audit_log RENAME TO hidden")      # (the newest step, 059, needs it)
    state = snapshot()
    assert downgrade("049", "--yes").returncode != 0
    assert snapshot() == state


def test_every_new_migration_has_a_downgrade():
    assert {p.name for p in (MIGRATIONS / "down").glob("*.sql")} == set(NEW)
