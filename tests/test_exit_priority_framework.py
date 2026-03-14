"""Tests for Exit Priority Framework (Story 10.1).

Tests ExitPriorityConfig, ExitCheckResult, and ExitPriorityChecker
covering priority order, short-circuit, stop-loss, stubs, account isolation,
and edge cases.
"""

import logging
from dataclasses import FrozenInstanceError
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.core.exit_manager import (
    EXIT_PRIORITY_MAP,
    EXIT_REASON_ATR_TARGET,
    EXIT_REASON_DEAD_TRADE,
    EXIT_REASON_MAX_TIME,
    EXIT_REASON_MOMENTUM_DEATH,
    EXIT_REASON_SR_ZONE,
    EXIT_REASON_STOP_LOSS,
    ExitCheckResult,
    ExitPriorityChecker,
    ExitPriorityConfig,
)


def _make_position(
    symbol="TEST",
    account_id="acc-1",
    sl_price=Decimal("980"),
    direction="LONG",
    entry_price=Decimal("1000"),
    status="OPEN",
    timeframe="5m",
    quantity=10,
):
    """Create a simple position-like object for testing."""
    return SimpleNamespace(
        symbol=symbol,
        account_id=account_id,
        sl_price=sl_price,
        direction=direction,
        entry_price=entry_price,
        status=status,
        timeframe=timeframe,
        quantity=quantity,
    )


# ---------------------------------------------------------------------------
# Task 1: ExitPriorityConfig tests
# ---------------------------------------------------------------------------


class TestExitPriorityConfig:
    """Tests for ExitPriorityConfig frozen dataclass."""

    def test_defaults(self):
        cfg = ExitPriorityConfig.defaults()
        assert cfg.enabled is True
        assert cfg.priority_levels == 6
        assert cfg.check_interval_seconds == 5
        assert cfg.audit_enabled is True

    def test_frozen_immutability(self):
        cfg = ExitPriorityConfig.defaults()
        with pytest.raises(FrozenInstanceError):
            cfg.enabled = False  # type: ignore[misc]

    def test_from_database_full(self):
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="exit_priority_enabled", parameter_value="false"),
            MagicMock(parameter_name="exit_priority_levels", parameter_value="4"),
            MagicMock(parameter_name="exit_check_interval_seconds", parameter_value="10"),
            MagicMock(parameter_name="exit_audit_enabled", parameter_value="false"),
        ]
        cfg = ExitPriorityConfig.from_database(session)
        assert cfg.enabled is False
        assert cfg.priority_levels == 4
        assert cfg.check_interval_seconds == 10
        assert cfg.audit_enabled is False

    def test_from_database_partial(self):
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="exit_priority_levels", parameter_value="3"),
        ]
        cfg = ExitPriorityConfig.from_database(session)
        assert cfg.priority_levels == 3
        assert cfg.enabled is True  # default

    def test_from_database_empty(self):
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = []
        cfg = ExitPriorityConfig.from_database(session)
        assert cfg.enabled is True  # all defaults

    def test_from_database_error_fallback(self):
        session = MagicMock()
        session.execute.side_effect = Exception("DB down")
        cfg = ExitPriorityConfig.from_database(session)
        assert cfg.enabled is True  # defaults

    def test_from_database_invalid_value_uses_default(self):
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="exit_priority_levels", parameter_value="not_int"),
            MagicMock(parameter_name="exit_check_interval_seconds", parameter_value="10"),
        ]
        cfg = ExitPriorityConfig.from_database(session)
        assert cfg.priority_levels == 6  # default due to invalid
        assert cfg.check_interval_seconds == 10  # valid

    def test_from_database_per_account_override(self):
        session = MagicMock()
        # System config
        system_rows = [
            MagicMock(parameter_name="exit_priority_enabled", parameter_value="true"),
            MagicMock(parameter_name="exit_check_interval_seconds", parameter_value="5"),
        ]
        # Account override
        account_rows = [
            MagicMock(config_key="exit_check_interval_seconds", config_value="15"),
        ]
        session.execute.return_value.fetchall.side_effect = [system_rows, account_rows]
        cfg = ExitPriorityConfig.from_database(session, account_id="acc-1")
        assert cfg.check_interval_seconds == 15  # overridden
        assert cfg.enabled is True  # system default


# ---------------------------------------------------------------------------
# Task 1: Exit reason constants tests
# ---------------------------------------------------------------------------


class TestExitReasonConstants:
    """Tests for EXIT_REASON constants and priority mapping."""

    def test_all_reasons_defined(self):
        assert EXIT_REASON_STOP_LOSS == "STOP_LOSS"
        assert EXIT_REASON_ATR_TARGET == "ATR_TARGET"
        assert EXIT_REASON_SR_ZONE == "SR_ZONE"
        assert EXIT_REASON_MOMENTUM_DEATH == "MOMENTUM_DEATH"
        assert EXIT_REASON_DEAD_TRADE == "DEAD_TRADE"
        assert EXIT_REASON_MAX_TIME == "MAX_TIME"

    def test_priority_map_values(self):
        assert EXIT_PRIORITY_MAP[EXIT_REASON_STOP_LOSS] == 1
        assert EXIT_PRIORITY_MAP[EXIT_REASON_ATR_TARGET] == 2
        assert EXIT_PRIORITY_MAP[EXIT_REASON_SR_ZONE] == 3
        assert EXIT_PRIORITY_MAP[EXIT_REASON_MOMENTUM_DEATH] == 4
        assert EXIT_PRIORITY_MAP[EXIT_REASON_DEAD_TRADE] == 5
        assert EXIT_PRIORITY_MAP[EXIT_REASON_MAX_TIME] == 6

    def test_priority_map_has_6_entries(self):
        assert len(EXIT_PRIORITY_MAP) == 6


# ---------------------------------------------------------------------------
# Task 2: ExitCheckResult tests
# ---------------------------------------------------------------------------


class TestExitCheckResult:
    """Tests for ExitCheckResult frozen dataclass."""

    def test_create_with_all_fields(self):
        result = ExitCheckResult(
            symbol="RELIANCE",
            account_id="acc-1",
            should_exit=True,
            exit_reason="STOP_LOSS",
            exit_priority=1,
            exit_price=Decimal("980"),
            details="SL hit",
            checks_performed=1,
        )
        assert result.symbol == "RELIANCE"
        assert result.should_exit is True
        assert result.exit_priority == 1
        assert result.exit_price == Decimal("980")

    def test_frozen_immutability(self):
        result = ExitCheckResult(
            symbol="TEST", account_id="acc-1",
            should_exit=False, exit_reason="", exit_priority=0,
            exit_price=None, details="", checks_performed=6,
        )
        with pytest.raises(FrozenInstanceError):
            result.should_exit = True  # type: ignore[misc]

    def test_no_exit_factory(self):
        result = ExitCheckResult.no_exit("INFY", "acc-2")
        assert result.symbol == "INFY"
        assert result.account_id == "acc-2"
        assert result.should_exit is False
        assert result.exit_reason == ""
        assert result.exit_priority == 0
        assert result.exit_price is None
        assert result.checks_performed == 6


# ---------------------------------------------------------------------------
# Task 3 & 4: ExitPriorityChecker tests
# ---------------------------------------------------------------------------


class TestPriorityOrder:
    """Tests for priority evaluation order and short-circuit (AC #1, #2)."""

    def test_stop_loss_triggers_first(self):
        """SL hit → exits at priority 1, checks_performed=1."""
        checker = ExitPriorityChecker()
        pos = _make_position(sl_price=Decimal("980"), direction="LONG")
        market_data = {"current_price": Decimal("975")}
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_STOP_LOSS
        assert result.exit_priority == 1
        assert result.checks_performed == 1

    def test_short_circuit_skips_lower_priorities(self):
        """When P1 triggers, P2-P6 are NOT evaluated (checks_performed=1)."""
        checker = ExitPriorityChecker()
        pos = _make_position(sl_price=Decimal("1010"), direction="SHORT")
        market_data = {"current_price": Decimal("1015")}
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.checks_performed == 1

    def test_all_stubs_no_exit(self):
        """No SL hit + all stubs → no exit, checks_performed=6 (AC #6)."""
        checker = ExitPriorityChecker()
        pos = _make_position(sl_price=Decimal("950"), direction="LONG")
        market_data = {"current_price": Decimal("1000")}
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is False
        assert result.exit_reason == ""
        assert result.exit_priority == 0
        assert result.checks_performed == 6


class TestStopLossChecker:
    """Tests for Priority 1 — Stop-Loss checker (AC #1, #4)."""

    def test_long_sl_hit(self):
        """LONG position: price <= sl_price → SL triggered."""
        checker = ExitPriorityChecker()
        pos = _make_position(sl_price=Decimal("980"), direction="LONG")
        result = checker.evaluate(pos, {"current_price": Decimal("975")})
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_STOP_LOSS
        assert result.exit_price == Decimal("975")

    def test_long_sl_not_hit(self):
        """LONG position: price > sl_price → no SL trigger."""
        checker = ExitPriorityChecker()
        pos = _make_position(sl_price=Decimal("980"), direction="LONG")
        result = checker.evaluate(pos, {"current_price": Decimal("1010")})
        assert result.should_exit is False

    def test_short_sl_hit(self):
        """SHORT position: price >= sl_price → SL triggered."""
        checker = ExitPriorityChecker()
        pos = _make_position(
            sl_price=Decimal("1020"), direction="SHORT",
            entry_price=Decimal("1000"),
        )
        result = checker.evaluate(pos, {"current_price": Decimal("1025")})
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_STOP_LOSS
        assert result.exit_price == Decimal("1025")

    def test_short_sl_not_hit(self):
        """SHORT position: price < sl_price → no SL trigger."""
        checker = ExitPriorityChecker()
        pos = _make_position(sl_price=Decimal("1020"), direction="SHORT")
        result = checker.evaluate(pos, {"current_price": Decimal("990")})
        assert result.should_exit is False

    def test_price_exactly_at_sl_triggers(self):
        """Price exactly at SL level → exit triggered (boundary inclusive)."""
        checker = ExitPriorityChecker()
        pos = _make_position(sl_price=Decimal("980"), direction="LONG")
        result = checker.evaluate(pos, {"current_price": Decimal("980")})
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_STOP_LOSS

    def test_none_sl_price_skip(self):
        """Position with None sl_price → skip SL check gracefully (AC #9)."""
        checker = ExitPriorityChecker()
        pos = _make_position(sl_price=None, direction="LONG")
        result = checker.evaluate(pos, {"current_price": Decimal("1000")})
        # SL check skipped, stubs return no-exit → no exit overall
        assert result.should_exit is False
        assert result.checks_performed == 6


class TestStubCheckers:
    """Tests for Priority 2-6 stub implementations."""

    def test_stubs_return_no_exit(self):
        """All stub checkers (P2-P6) return no-exit."""
        checker = ExitPriorityChecker()
        pos = _make_position(sl_price=Decimal("900"), direction="LONG")
        market_data = {"current_price": Decimal("1000")}
        # SL not hit (price well above SL), stubs all return false
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is False
        assert result.checks_performed == 6


class TestAccountIsolation:
    """Tests for account isolation (AC #7)."""

    def test_evaluate_account_filters_by_account_id(self):
        """evaluate_account only evaluates positions for given account."""
        checker = ExitPriorityChecker()
        positions = [
            _make_position(symbol="A", account_id="acc-1", sl_price=Decimal("950")),
            _make_position(symbol="B", account_id="acc-2", sl_price=Decimal("950")),
            _make_position(symbol="C", account_id="acc-1", sl_price=Decimal("950")),
        ]
        market_data = {"current_price": Decimal("1000")}
        results = checker.evaluate_account("acc-1", positions, market_data)
        assert len(results) == 2
        assert all(r.account_id == "acc-1" for r in results)

    def test_evaluate_account_independent_results(self):
        """Different accounts get independent results."""
        checker = ExitPriorityChecker()
        # acc-1 has SL hit, acc-2 does not
        positions = [
            _make_position(symbol="A", account_id="acc-1", sl_price=Decimal("1010"), direction="LONG"),
            _make_position(symbol="B", account_id="acc-2", sl_price=Decimal("900"), direction="LONG"),
        ]
        market_data = {"current_price": Decimal("1005")}
        results_1 = checker.evaluate_account("acc-1", positions, market_data)
        results_2 = checker.evaluate_account("acc-2", positions, market_data)
        assert len(results_1) == 1
        assert results_1[0].should_exit is True  # SL hit (1005 <= 1010)
        assert len(results_2) == 1
        assert results_2[0].should_exit is False  # SL not hit (1005 > 900)

    def test_evaluate_account_empty_positions(self):
        """Empty positions list → empty results list."""
        checker = ExitPriorityChecker()
        results = checker.evaluate_account("acc-1", [], {"current_price": Decimal("1000")})
        assert results == []

    def test_evaluate_account_multiple_positions(self):
        """Multiple positions in same account evaluated independently."""
        checker = ExitPriorityChecker()
        positions = [
            _make_position(symbol="A", account_id="acc-1", sl_price=Decimal("1010"), direction="LONG"),
            _make_position(symbol="B", account_id="acc-1", sl_price=Decimal("900"), direction="LONG"),
        ]
        market_data = {"current_price": Decimal("1005")}
        results = checker.evaluate_account("acc-1", positions, market_data)
        assert len(results) == 2
        # A: SL hit (1005 <= 1010)
        assert results[0].should_exit is True
        assert results[0].symbol == "A"
        # B: SL not hit (1005 > 900)
        assert results[1].should_exit is False
        assert results[1].symbol == "B"


class TestDisabledFramework:
    """Tests for disabled framework (AC #3 enabled toggle)."""

    def test_disabled_returns_no_exit(self):
        """config.enabled=False → no_exit immediately, checks_performed=0."""
        cfg = ExitPriorityConfig(
            enabled=False,
            priority_levels=6,
            check_interval_seconds=5,
            audit_enabled=True,
        )
        checker = ExitPriorityChecker(config=cfg)
        pos = _make_position(sl_price=Decimal("1010"), direction="LONG")
        market_data = {"current_price": Decimal("900")}  # would trigger SL
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is False
        assert result.checks_performed == 0
        assert result.details == "exit_framework_disabled"

    def test_priority_levels_limits_checks(self):
        """priority_levels=1 → only SL checked, checks_performed=1."""
        cfg = ExitPriorityConfig(
            enabled=True,
            priority_levels=1,
            check_interval_seconds=5,
            audit_enabled=True,
        )
        checker = ExitPriorityChecker(config=cfg)
        pos = _make_position(sl_price=Decimal("900"), direction="LONG")
        market_data = {"current_price": Decimal("1000")}
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is False
        assert result.checks_performed == 1  # only P1 checked, not 6


class TestMissingData:
    """Tests for graceful handling of missing data (AC #9)."""

    def test_missing_current_price(self):
        """Missing current_price in market_data → SL check skipped gracefully."""
        checker = ExitPriorityChecker()
        pos = _make_position(sl_price=Decimal("980"), direction="LONG")
        result = checker.evaluate(pos, {})
        # SL checker should handle missing key gracefully
        assert result.should_exit is False

    def test_none_current_price(self):
        """current_price is None → SL check skipped gracefully."""
        checker = ExitPriorityChecker()
        pos = _make_position(sl_price=Decimal("980"), direction="LONG")
        result = checker.evaluate(pos, {"current_price": None})
        assert result.should_exit is False

    def test_checker_exception_logged_and_skipped(self, caplog):
        """Exception in a checker → logged at WARNING, skipped."""
        checker = ExitPriorityChecker()
        pos = _make_position(sl_price=Decimal("980"), direction="LONG")
        # Monkey-patch _check_stop_loss to raise an exception
        checker._check_stop_loss = lambda p, m: (_ for _ in ()).throw(RuntimeError("boom"))
        with caplog.at_level(logging.WARNING):
            result = checker.evaluate(pos, {"current_price": Decimal("975")})
        assert result.should_exit is False  # exception skipped, stubs return no-exit
        assert "STOP_LOSS" in caplog.text
        assert "boom" in caplog.text


class TestExitReasonOutput:
    """Tests for correct exit reason and priority in results (AC #4)."""

    def test_stop_loss_reason_and_priority(self):
        checker = ExitPriorityChecker()
        pos = _make_position(sl_price=Decimal("1000"), direction="LONG")
        result = checker.evaluate(pos, {"current_price": Decimal("990")})
        assert result.exit_reason == "STOP_LOSS"
        assert result.exit_priority == 1

    def test_symbol_account_passthrough(self):
        """Symbol and account_id from position appear in result."""
        checker = ExitPriorityChecker()
        pos = _make_position(symbol="INFY", account_id="acc-99", sl_price=Decimal("100"), direction="LONG")
        result = checker.evaluate(pos, {"current_price": Decimal("90")})
        assert result.symbol == "INFY"
        assert result.account_id == "acc-99"
