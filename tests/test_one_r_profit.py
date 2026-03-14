"""Tests for 1R Profit Detection and Partial Exit (Story 10.2).

Covers: OneRProfitConfig, OneRProfitResult, OneRProfitChecker
"""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.core.one_r_profit import (
    OneRProfitChecker,
    OneRProfitConfig,
    OneRProfitResult,
    _DEFAULT_ONE_R_ENABLED,
    _DEFAULT_ONE_R_PARTIAL_EXIT_PCT,
    _DEFAULT_ONE_R_TARGET_R,
    _ONE_R_PROFIT_DB_PARAM_MAP,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_position(
    symbol="TEST",
    account_id="acc-1",
    direction="LONG",
    entry_price=Decimal("1000"),
    sl_price=Decimal("980"),
    quantity=100,
    status="OPEN",
    partial_exit_qty=None,
    partial_exit_price=None,
    partial_exit_time=None,
    timeframe="5m",
):
    return SimpleNamespace(
        symbol=symbol,
        account_id=account_id,
        direction=direction,
        entry_price=entry_price,
        sl_price=sl_price,
        quantity=quantity,
        status=status,
        partial_exit_qty=partial_exit_qty,
        partial_exit_price=partial_exit_price,
        partial_exit_time=partial_exit_time,
        timeframe=timeframe,
    )


# ===========================================================================
# 6.1 — OneRProfitConfig tests
# ===========================================================================


class TestOneRProfitConfig:
    """Config tests: defaults, from_database, partial DB values, frozen."""

    def test_defaults(self):
        """defaults() returns expected default values."""
        cfg = OneRProfitConfig.defaults()
        assert cfg.enabled is True
        assert cfg.target_r == 1.0
        assert cfg.partial_exit_pct == 50.0

    def test_module_level_defaults(self):
        """Module-level default constants match dataclass defaults."""
        assert _DEFAULT_ONE_R_ENABLED is True
        assert _DEFAULT_ONE_R_TARGET_R == 1.0
        assert _DEFAULT_ONE_R_PARTIAL_EXIT_PCT == 50.0

    def test_db_param_map_keys(self):
        """DB param map has expected keys."""
        assert "one_r_profit_enabled" in _ONE_R_PROFIT_DB_PARAM_MAP
        assert "one_r_profit_target_r" in _ONE_R_PROFIT_DB_PARAM_MAP
        assert "one_r_partial_exit_pct" in _ONE_R_PROFIT_DB_PARAM_MAP

    def test_frozen_immutability(self):
        """Config is frozen — cannot assign attributes."""
        cfg = OneRProfitConfig.defaults()
        with pytest.raises(AttributeError):
            cfg.enabled = False  # type: ignore[misc]

    def test_from_database_full(self):
        """from_database loads all params from DB rows."""
        rows = [
            SimpleNamespace(parameter_name="one_r_profit_enabled", parameter_value="false"),
            SimpleNamespace(parameter_name="one_r_profit_target_r", parameter_value="1.5"),
            SimpleNamespace(parameter_name="one_r_partial_exit_pct", parameter_value="25.0"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = rows
        cfg = OneRProfitConfig.from_database(session)
        assert cfg.enabled is False
        assert cfg.target_r == 1.5
        assert cfg.partial_exit_pct == 25.0

    def test_from_database_partial(self):
        """from_database with partial rows uses defaults for missing params."""
        rows = [
            SimpleNamespace(parameter_name="one_r_profit_target_r", parameter_value="2.0"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = rows
        cfg = OneRProfitConfig.from_database(session)
        assert cfg.enabled is True  # default
        assert cfg.target_r == 2.0
        assert cfg.partial_exit_pct == 50.0  # default

    def test_from_database_empty_result(self):
        """from_database with no rows returns defaults."""
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = []
        cfg = OneRProfitConfig.from_database(session)
        assert cfg.enabled is True
        assert cfg.target_r == 1.0
        assert cfg.partial_exit_pct == 50.0

    def test_from_database_error_fallback(self):
        """from_database falls back to defaults on DB error."""
        session = MagicMock()
        session.execute.side_effect = Exception("DB down")
        cfg = OneRProfitConfig.from_database(session)
        assert cfg.enabled is True
        assert cfg.target_r == 1.0

    def test_from_database_invalid_value(self):
        """from_database handles invalid param values gracefully."""
        rows = [
            SimpleNamespace(parameter_name="one_r_profit_target_r", parameter_value="not_a_number"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = rows
        cfg = OneRProfitConfig.from_database(session)
        assert cfg.target_r == 1.0  # falls back to default

    def test_from_database_per_account_override(self):
        """from_database applies per-account overrides."""
        system_rows = [
            SimpleNamespace(parameter_name="one_r_profit_target_r", parameter_value="1.0"),
        ]
        account_rows = [
            SimpleNamespace(config_key="one_r_profit_target_r", config_value="2.0"),
        ]
        session = MagicMock()
        # First call: system_config, second call: account_config
        session.execute.return_value.fetchall.side_effect = [system_rows, account_rows]
        cfg = OneRProfitConfig.from_database(session, account_id="acc-1")
        assert cfg.target_r == 2.0  # overridden by account config


# ===========================================================================
# 6.2 — OneRProfitResult tests
# ===========================================================================


class TestOneRProfitResult:
    """Result tests: creation, no_exit factory, frozen immutability."""

    def test_creation(self):
        """OneRProfitResult can be created with all fields."""
        result = OneRProfitResult(
            symbol="TEST",
            account_id="acc-1",
            should_exit=True,
            exit_quantity=50,
            remaining_quantity=50,
            exit_price=Decimal("1020"),
            r_multiple=Decimal("1.0"),
            unrealized_pnl=Decimal("20"),
            details="1R reached",
        )
        assert result.should_exit is True
        assert result.exit_quantity == 50
        assert result.remaining_quantity == 50
        assert result.exit_price == Decimal("1020")

    def test_no_exit_factory(self):
        """no_exit() returns non-exit result with zeroed fields."""
        result = OneRProfitResult.no_exit("SYM", "acc-1")
        assert result.should_exit is False
        assert result.exit_quantity == 0
        assert result.remaining_quantity == 0
        assert result.exit_price is None
        assert result.r_multiple == Decimal("0")
        assert result.unrealized_pnl == Decimal("0")

    def test_frozen_immutability(self):
        """Result is frozen — cannot assign attributes."""
        result = OneRProfitResult.no_exit("SYM", "acc-1")
        with pytest.raises(AttributeError):
            result.should_exit = True  # type: ignore[misc]


# ===========================================================================
# 6.3 — LONG 1R detection tests
# ===========================================================================


class TestOneRProfitLong:
    """1R detection for LONG positions."""

    def test_long_exactly_at_1r(self):
        """LONG: price at exactly 1R → trigger partial exit."""
        checker = OneRProfitChecker()
        pos = _make_position(entry_price=Decimal("1000"), sl_price=Decimal("980"))
        # 1R = 20, target = 1020
        result = checker.check(pos, Decimal("1020"))
        assert result.should_exit is True
        assert result.r_multiple == Decimal("1")
        assert result.exit_quantity == 50
        assert result.remaining_quantity == 50
        assert result.exit_price == Decimal("1020")

    def test_long_above_1r(self):
        """LONG: price above 1R → trigger partial exit."""
        checker = OneRProfitChecker()
        pos = _make_position(entry_price=Decimal("1000"), sl_price=Decimal("980"))
        result = checker.check(pos, Decimal("1040"))
        assert result.should_exit is True
        assert result.r_multiple == Decimal("2")

    def test_long_below_1r(self):
        """LONG: price below 1R → no exit."""
        checker = OneRProfitChecker()
        pos = _make_position(entry_price=Decimal("1000"), sl_price=Decimal("980"))
        result = checker.check(pos, Decimal("1010"))
        assert result.should_exit is False
        assert result.r_multiple == Decimal("0.5")


# ===========================================================================
# 6.4 — SHORT 1R detection tests
# ===========================================================================


class TestOneRProfitShort:
    """1R detection for SHORT positions."""

    def test_short_exactly_at_1r(self):
        """SHORT: price at exactly 1R → trigger partial exit."""
        checker = OneRProfitChecker()
        pos = _make_position(
            direction="SHORT", entry_price=Decimal("1000"), sl_price=Decimal("1020"),
        )
        # 1R = 20, target = 980
        result = checker.check(pos, Decimal("980"))
        assert result.should_exit is True
        assert result.r_multiple == Decimal("1")
        assert result.exit_quantity == 50

    def test_short_above_1r(self):
        """SHORT: price more than 1R below entry → trigger."""
        checker = OneRProfitChecker()
        pos = _make_position(
            direction="SHORT", entry_price=Decimal("1000"), sl_price=Decimal("1020"),
        )
        result = checker.check(pos, Decimal("960"))
        assert result.should_exit is True
        assert result.r_multiple == Decimal("2")

    def test_short_below_1r(self):
        """SHORT: price less than 1R below entry → no exit."""
        checker = OneRProfitChecker()
        pos = _make_position(
            direction="SHORT", entry_price=Decimal("1000"), sl_price=Decimal("1020"),
        )
        result = checker.check(pos, Decimal("990"))
        assert result.should_exit is False
        assert result.r_multiple == Decimal("0.5")


# ===========================================================================
# 6.5 — Exit quantity tests
# ===========================================================================


class TestExitQuantity:
    """Exit quantity: even, odd, minimum."""

    def test_even_quantity(self):
        """Even quantity 100 → exit 50."""
        checker = OneRProfitChecker()
        pos = _make_position(quantity=100, entry_price=Decimal("1000"), sl_price=Decimal("980"))
        result = checker.check(pos, Decimal("1020"))
        assert result.exit_quantity == 50
        assert result.remaining_quantity == 50

    def test_odd_quantity_floor(self):
        """Odd quantity 101 → exit 50 (floor)."""
        checker = OneRProfitChecker()
        pos = _make_position(quantity=101, entry_price=Decimal("1000"), sl_price=Decimal("980"))
        result = checker.check(pos, Decimal("1020"))
        assert result.exit_quantity == 50
        assert result.remaining_quantity == 51

    def test_quantity_1_yields_zero_exit(self):
        """Quantity 1 → exit_qty=0 → should_exit=False (can't exit 0 shares)."""
        checker = OneRProfitChecker()
        pos = _make_position(quantity=1, entry_price=Decimal("1000"), sl_price=Decimal("980"))
        result = checker.check(pos, Decimal("1020"))
        assert result.should_exit is False
        assert result.exit_quantity == 0

    def test_quantity_2(self):
        """Quantity 2 → exit 1, keep 1."""
        checker = OneRProfitChecker()
        pos = _make_position(quantity=2, entry_price=Decimal("1000"), sl_price=Decimal("980"))
        result = checker.check(pos, Decimal("1020"))
        assert result.should_exit is True
        assert result.exit_quantity == 1
        assert result.remaining_quantity == 1


# ===========================================================================
# 6.6 — Guard clause tests
# ===========================================================================


class TestGuardClauses:
    """Guard clause tests: disabled, already exited, None sl/entry, closed, zero sl_distance."""

    def test_disabled_config(self):
        """Disabled config → no exit."""
        cfg = OneRProfitConfig(enabled=False)
        checker = OneRProfitChecker(config=cfg)
        pos = _make_position(entry_price=Decimal("1000"), sl_price=Decimal("980"))
        result = checker.check(pos, Decimal("1020"))
        assert result.should_exit is False
        assert "disabled" in result.details

    def test_already_partial_exited_by_status(self):
        """Position with status PARTIAL_EXIT → no exit (AC #8)."""
        checker = OneRProfitChecker()
        pos = _make_position(status="PARTIAL_EXIT")
        result = checker.check(pos, Decimal("1020"))
        assert result.should_exit is False
        assert "not_open" in result.details or "partial" in result.details

    def test_already_partial_exited_by_qty(self):
        """Position with partial_exit_qty set → no exit (AC #8)."""
        checker = OneRProfitChecker()
        pos = _make_position(partial_exit_qty=50)
        result = checker.check(pos, Decimal("1020"))
        assert result.should_exit is False
        assert "already_partial_exited" in result.details

    def test_none_sl_price(self):
        """None sl_price → no exit (AC #9)."""
        checker = OneRProfitChecker()
        pos = _make_position(sl_price=None)
        result = checker.check(pos, Decimal("1020"))
        assert result.should_exit is False
        assert "no_sl" in result.details or "sl" in result.details.lower()

    def test_none_entry_price(self):
        """None entry_price → no exit (AC #9)."""
        checker = OneRProfitChecker()
        pos = _make_position(entry_price=None)
        result = checker.check(pos, Decimal("1020"))
        assert result.should_exit is False

    def test_closed_position(self):
        """Closed position → no exit (AC #9)."""
        checker = OneRProfitChecker()
        pos = _make_position(status="CLOSED")
        result = checker.check(pos, Decimal("1020"))
        assert result.should_exit is False

    def test_zero_sl_distance(self):
        """Zero sl_distance (entry == SL) → no exit (prevent division by zero)."""
        checker = OneRProfitChecker()
        pos = _make_position(entry_price=Decimal("1000"), sl_price=Decimal("1000"))
        result = checker.check(pos, Decimal("1020"))
        assert result.should_exit is False
        assert "zero" in result.details.lower() or "sl_distance" in result.details.lower()


# ===========================================================================
# 6.7 — Account isolation tests
# ===========================================================================


class TestAccountIsolation:
    """check_account filters by account_id (AC #7)."""

    def test_check_account_filters(self):
        """check_account only evaluates positions for the given account_id."""
        checker = OneRProfitChecker()
        pos1 = _make_position(account_id="acc-1", entry_price=Decimal("1000"), sl_price=Decimal("980"))
        pos2 = _make_position(account_id="acc-2", entry_price=Decimal("500"), sl_price=Decimal("490"))
        pos3 = _make_position(account_id="acc-1", entry_price=Decimal("2000"), sl_price=Decimal("1980"))

        results = checker.check_account(
            "acc-1",
            [pos1, pos2, pos3],
            {"TEST": Decimal("1020")},
        )
        assert len(results) == 2
        for r in results:
            assert r.symbol == "TEST"

    def test_check_account_no_matching_positions(self):
        """check_account with no matching positions → empty list."""
        checker = OneRProfitChecker()
        pos = _make_position(account_id="acc-2")
        results = checker.check_account("acc-1", [pos], {"TEST": Decimal("1020")})
        assert results == []


# ===========================================================================
# 6.8 — Custom config tests
# ===========================================================================


class TestCustomConfig:
    """Custom config: different R-multiple and exit percentage."""

    def test_custom_r_multiple_1_5(self):
        """Custom target_r=1.5 — must reach 1.5R to trigger."""
        cfg = OneRProfitConfig(enabled=True, target_r=1.5, partial_exit_pct=50.0)
        checker = OneRProfitChecker(config=cfg)
        pos = _make_position(entry_price=Decimal("1000"), sl_price=Decimal("980"))
        # 1R = 20, 1.5R = 30, target = 1030
        result_below = checker.check(pos, Decimal("1020"))  # only 1R
        assert result_below.should_exit is False

        result_at = checker.check(pos, Decimal("1030"))  # exactly 1.5R
        assert result_at.should_exit is True

    def test_custom_exit_pct_25(self):
        """Custom partial_exit_pct=25 → exit 25 of 100."""
        cfg = OneRProfitConfig(enabled=True, target_r=1.0, partial_exit_pct=25.0)
        checker = OneRProfitChecker(config=cfg)
        pos = _make_position(quantity=100, entry_price=Decimal("1000"), sl_price=Decimal("980"))
        result = checker.check(pos, Decimal("1020"))
        assert result.should_exit is True
        assert result.exit_quantity == 25
        assert result.remaining_quantity == 75


# ===========================================================================
# 6.9 — Decimal precision tests
# ===========================================================================


class TestDecimalPrecision:
    """Verify Decimal precision for financial calculations."""

    def test_decimal_r_multiple_precision(self):
        """R-multiple calculated with Decimal precision."""
        checker = OneRProfitChecker()
        # Entry=100.25, SL=99.75 → sl_distance=0.50
        # At price=100.75 → pnl=0.50 → r_multiple=1.0 exactly
        pos = _make_position(entry_price=Decimal("100.25"), sl_price=Decimal("99.75"))
        result = checker.check(pos, Decimal("100.75"))
        assert result.should_exit is True
        assert result.r_multiple == Decimal("1")

    def test_decimal_exit_price_preserved(self):
        """Exit price preserves Decimal precision."""
        checker = OneRProfitChecker()
        pos = _make_position(entry_price=Decimal("1000.5050"), sl_price=Decimal("980.5050"))
        result = checker.check(pos, Decimal("1020.5050"))
        assert result.should_exit is True
        assert result.exit_price == Decimal("1020.5050")


# ===========================================================================
# 6.10 — Edge cases
# ===========================================================================


class TestEdgeCases:
    """Edge cases: quantity=1, very large r_multiple."""

    def test_very_large_r_multiple(self):
        """Very large R-multiple still triggers correctly."""
        checker = OneRProfitChecker()
        pos = _make_position(entry_price=Decimal("100"), sl_price=Decimal("99"), quantity=10)
        # 1R = 1, at price 200 → r_multiple = 100
        result = checker.check(pos, Decimal("200"))
        assert result.should_exit is True
        assert result.r_multiple == Decimal("100")

    def test_unrealized_pnl_in_result(self):
        """Result includes correct unrealized PnL."""
        checker = OneRProfitChecker()
        pos = _make_position(entry_price=Decimal("1000"), sl_price=Decimal("980"))
        result = checker.check(pos, Decimal("1020"))
        assert result.unrealized_pnl == Decimal("20")

    def test_short_unrealized_pnl(self):
        """SHORT: unrealized PnL is positive when price drops."""
        checker = OneRProfitChecker()
        pos = _make_position(
            direction="SHORT", entry_price=Decimal("1000"), sl_price=Decimal("1020"),
        )
        result = checker.check(pos, Decimal("980"))
        assert result.unrealized_pnl == Decimal("20")

    def test_negative_r_multiple_long_in_loss(self):
        """LONG position at a loss (negative R) → no exit."""
        checker = OneRProfitChecker()
        pos = _make_position(entry_price=Decimal("1000"), sl_price=Decimal("980"))
        # Price below entry: pnl = -30, R = -1.5
        result = checker.check(pos, Decimal("970"))
        assert result.should_exit is False
        assert result.r_multiple < 0

    def test_negative_r_multiple_short_in_loss(self):
        """SHORT position at a loss (negative R) → no exit."""
        checker = OneRProfitChecker()
        pos = _make_position(
            direction="SHORT", entry_price=Decimal("1000"), sl_price=Decimal("1020"),
        )
        # Price above entry: pnl = -30, R = -1.5
        result = checker.check(pos, Decimal("1030"))
        assert result.should_exit is False
        assert result.r_multiple < 0

    def test_check_account_missing_price_skips(self):
        """check_account skips positions with no current price."""
        checker = OneRProfitChecker()
        pos = _make_position(symbol="MISSING", entry_price=Decimal("1000"), sl_price=Decimal("980"))
        results = checker.check_account("acc-1", [pos], {})  # empty prices dict
        assert len(results) == 1
        assert results[0].should_exit is False
        assert "no_current_price" in results[0].details

    def test_details_string_includes_info(self):
        """Details string includes key information."""
        checker = OneRProfitChecker()
        pos = _make_position(entry_price=Decimal("1000"), sl_price=Decimal("980"))
        result = checker.check(pos, Decimal("1020"))
        assert result.should_exit is True
        assert "1R" in result.details or "1.0" in result.details
