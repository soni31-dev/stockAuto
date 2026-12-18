"""Migrations 060 and 061 keep their data through a downgrade and the next upgrade.

Uses the round-trip suite's throwaway database and helpers (tests/test_migration_roundtrip.py),
and adds what that suite's data never holds: a symbol hold, and a stop-loss's type and limit.
"""

import pytest

from tests.test_migration_roundtrip import (  # noqa: F401  (fixtures)
    ACCOUNTS, MIGRATIONS, database, downgrade, psql, template, upgrade, upgraded)

pytestmark = [pytest.mark.database, pytest.mark.slow]

HOLDS = f"""
INSERT INTO symbol_holds (account_id, symbol, state, stop_order_id, stop_quantity,
                          held_quantity, why)
VALUES ('{ACCOUNTS[0]}', 'NSE:A-EQ', 'NO_STOP', 'O1', 10, 5, 'its stop was cancelled'),
       ('{ACCOUNTS[1]}', 'NSE:B-EQ', 'REVERSED', 'O2', 8, NULL, 'it filled while cancelled');
UPDATE positions SET sl_order_type = 4, sl_limit_price = 96.53 WHERE id % 3 = 0;
"""


def hold_rows():
    return psql("SELECT account_id, symbol, state, stop_order_id, stop_quantity, held_quantity, "
                "why FROM symbol_holds ORDER BY symbol")


def stop_columns():
    return psql("SELECT count(*), md5(string_agg(id || ':' || coalesce(sl_order_type::text, '-') "
                "|| ':' || coalesce(sl_limit_price::text, '-'), '|' ORDER BY id)) FROM positions")


def test_holds_and_stop_types_survive_down_and_up(upgraded):
    psql(HOLDS)
    holds, stops = hold_rows(), stop_columns()
    assert holds.count("\n") == 1 and "NO_STOP" in holds and "REVERSED" in holds
    assert psql("SELECT count(*) FROM positions WHERE sl_order_type = 4") != "0"

    result = downgrade("059", "--yes")
    assert result.returncode == 0, result.stderr
    assert psql("SELECT to_regclass('symbol_holds')") == ""
    assert psql("SELECT count(*) FROM migration_archive.m061_symbol_holds") == "2"
    assert psql("SELECT count(*) FROM information_schema.columns WHERE table_name = 'positions' "
                "AND column_name IN ('sl_order_type', 'sl_limit_price')") == "0"

    for name in ("060_stop_order_type_limit.sql", "061_symbol_holds.sql"):
        psql((MIGRATIONS / name).read_text())
        psql(f"INSERT INTO schema_migrations (filename) VALUES ('{name}')")
    assert hold_rows() == holds
    assert stop_columns() == stops
    assert psql("SELECT to_regclass('migration_archive.m061_symbol_holds')") == ""


def test_a_hold_may_only_be_one_of_three_states(upgraded):
    bad = psql(f"INSERT INTO symbol_holds (account_id, symbol, state, why) VALUES "
               f"('{ACCOUNTS[0]}', 'NSE:C-EQ', 'WHATEVER', 'x')", check=False)
    assert psql("SELECT count(*) FROM symbol_holds") == "0" and bad == ""
