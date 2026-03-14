"""Tests for Stop-Loss to Breakeven After Partial Exit (Story 10.3).

Covers: BreakevenConfig, BreakevenResult, BreakevenChecker
"""

import logging
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.core.breakeven_manager import (
    BreakevenChecker,
    BreakevenConfig,
    BreakevenResult,
    _BREAKEVEN_DB_PARAM_MAP,
    _DEFAULT_BREAKEVEN_BUFFER_PCT,
    _DEFAULT_BREAKEVEN_ENABLED,
)


# ===========================================================================
# 6.1 — BreakevenConfig tests
# ===========================================================================


class TestBreakevenConfig:
    """Config tests: defaults, from_database, partial, error, frozen, disabled."""

    def test_defaults(self):
        """defaults() returns expected default values."""
        cfg = BreakevenConfig.defaults()
        assert cfg.enabled is True
        assert cfg.buffer_pct == 0.0

    def test_module_level_defaults(self):
        """Module-level default constants match dataclass defaults."""
        assert _DEFAULT_BREAKEVEN_ENABLED is True
        assert _DEFAULT_BREAKEVEN_BUFFER_PCT == 0.0

    def test_db_param_map_keys(self):
        """DB param map has expected keys."""
        assert "breakeven_after_partial_enabled" in _BREAKEVEN_DB_PARAM_MAP
        assert "breakeven_buffer_pct" in _BREAKEVEN_DB_PARAM_MAP

    def test_frozen_immutability(self):
        """Config is frozen — cannot assign attributes."""
        cfg = BreakevenConfig.defaults()
        with pytest.raises(AttributeError):
            cfg.enabled = False  # type: ignore[misc]

    def test_from_database_full(self):
        """from_database loads all params from DB rows."""
        rows = [
            SimpleNamespace(parameter_name="breakeven_after_partial_enabled", parameter_value="false"),
            SimpleNamespace(parameter_name="breakeven_buffer_pct", parameter_value="0.001"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = rows
        cfg = BreakevenConfig.from_database(session)
        assert cfg.enabled is False
        assert cfg.buffer_pct == 0.001

    def test_from_database_partial(self):
        """from_database with partial rows uses defaults for missing params."""
        rows = [
            SimpleNamespace(parameter_name="breakeven_buffer_pct", parameter_value="0.002"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = rows
        cfg = BreakevenConfig.from_database(session)
        assert cfg.enabled is True  # default
        assert cfg.buffer_pct == 0.002

    def test_from_database_empty_result(self):
        """from_database with no rows returns defaults."""
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = []
        cfg = BreakevenConfig.from_database(session)
        assert cfg.enabled is True
        assert cfg.buffer_pct == 0.0

    def test_from_database_error_fallback(self):
        """from_database falls back to defaults on DB error."""
        session = MagicMock()
        session.execute.side_effect = Exception("DB down")
        cfg = BreakevenConfig.from_database(session)
        assert cfg.enabled is True
        assert cfg.buffer_pct == 0.0

    def test_from_database_invalid_value(self):
        """from_database handles invalid param values gracefully."""
        rows = [
            SimpleNamespace(parameter_name="breakeven_buffer_pct", parameter_value="not_a_number"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = rows
        cfg = BreakevenConfig.from_database(session)
        assert cfg.buffer_pct == 0.0  # falls back to default

    def test_disabled_toggle(self):
        """Config can be created with enabled=False."""
        cfg = BreakevenConfig(enabled=False)
        assert cfg.enabled is False


# ===========================================================================
# 6.2 — BreakevenResult tests
# ===========================================================================


class TestBreakevenResult:
    """Result tests: creation, frozen, no_update factory."""

    def test_creation(self):
        """BreakevenResult can be created with all fields."""
        result = BreakevenResult(
            symbol="TEST",
            account_id="acc-1",
            should_update=True,
            new_sl_price=Decimal("1000"),
            old_sl_price=Decimal("980"),
            entry_price=Decimal("1000"),
            direction="LONG",
            update_reason="BREAKEVEN_MOVE",
            details="SL moved to breakeven",
        )
        assert result.should_update is True
        assert result.new_sl_price == Decimal("1000")

    def test_frozen_immutability(self):
        """Result is frozen — cannot assign attributes."""
        result = BreakevenResult.no_update("TEST", "acc-1", "NO_PARTIAL_EXIT")
        with pytest.raises(AttributeError):
            result.should_update = True  # type: ignore[misc]

    def test_no_update_factory(self):
        """no_update() returns a non-update result with reason."""
        result = BreakevenResult.no_update("SYM", "acc-1", "NO_PARTIAL_EXIT")
        assert result.should_update is False
        assert result.update_reason == "NO_PARTIAL_EXIT"
        assert result.new_sl_price is None
        assert result.symbol == "SYM"
        assert result.account_id == "acc-1"


# ===========================================================================
# 6.3 — Breakeven move LONG
# ===========================================================================


class TestBreakevenMoveLong:
    """LONG partial exit → SL moved to entry."""

    def test_long_breakeven_move(self):
        """LONG PARTIAL_EXIT → SL moved to entry, should_update=True (AC #1)."""
        checker = BreakevenChecker()
        result = checker.check(
            symbol="TEST", account_id="acc-1",
            entry_price=Decimal("1000"), sl_price=Decimal("980"),
            direction="LONG", status="PARTIAL_EXIT",
        )
        assert result.should_update is True
        assert result.new_sl_price == Decimal("1000")
        assert result.old_sl_price == Decimal("980")
        assert result.update_reason == "BREAKEVEN_MOVE"


# ===========================================================================
# 6.4 — Breakeven move SHORT
# ===========================================================================


class TestBreakevenMoveShort:
    """SHORT partial exit → SL moved to entry."""

    def test_short_breakeven_move(self):
        """SHORT PARTIAL_EXIT → SL moved to entry, should_update=True (AC #1)."""
        checker = BreakevenChecker()
        result = checker.check(
            symbol="TEST", account_id="acc-1",
            entry_price=Decimal("1000"), sl_price=Decimal("1020"),
            direction="SHORT", status="PARTIAL_EXIT",
        )
        assert result.should_update is True
        assert result.new_sl_price == Decimal("1000")
        assert result.old_sl_price == Decimal("1020")
        assert result.update_reason == "BREAKEVEN_MOVE"


# ===========================================================================
# 6.5 — No partial exit
# ===========================================================================


class TestNoPartialExit:
    """Position not PARTIAL_EXIT → no update."""

    def test_open_position(self):
        """status=OPEN → should_update=False, reason=NO_PARTIAL_EXIT (AC #3)."""
        checker = BreakevenChecker()
        result = checker.check(
            symbol="TEST", account_id="acc-1",
            entry_price=Decimal("1000"), sl_price=Decimal("980"),
            direction="LONG", status="OPEN",
        )
        assert result.should_update is False
        assert result.update_reason == "NO_PARTIAL_EXIT"

    def test_closed_position(self):
        """status=CLOSED → should_update=False."""
        checker = BreakevenChecker()
        result = checker.check(
            symbol="TEST", account_id="acc-1",
            entry_price=Decimal("1000"), sl_price=Decimal("980"),
            direction="LONG", status="CLOSED",
        )
        assert result.should_update is False
        assert result.update_reason == "NO_PARTIAL_EXIT"


# ===========================================================================
# 6.6 — SL already past breakeven (LONG)
# ===========================================================================


class TestSLAlreadyPastBreakevenLong:
    """LONG: SL > entry → already past breakeven (AC #4)."""

    def test_sl_above_entry(self):
        """LONG: sl_price > entry_price → should_update=False."""
        checker = BreakevenChecker()
        result = checker.check(
            symbol="TEST", account_id="acc-1",
            entry_price=Decimal("1000"), sl_price=Decimal("1010"),
            direction="LONG", status="PARTIAL_EXIT",
        )
        assert result.should_update is False
        assert result.update_reason == "SL_ALREADY_PAST_BREAKEVEN"


# ===========================================================================
# 6.7 — SL already past breakeven (SHORT)
# ===========================================================================


class TestSLAlreadyPastBreakevenShort:
    """SHORT: SL < entry → already past breakeven (AC #5)."""

    def test_sl_below_entry(self):
        """SHORT: sl_price < entry_price → should_update=False."""
        checker = BreakevenChecker()
        result = checker.check(
            symbol="TEST", account_id="acc-1",
            entry_price=Decimal("1000"), sl_price=Decimal("990"),
            direction="SHORT", status="PARTIAL_EXIT",
        )
        assert result.should_update is False
        assert result.update_reason == "SL_ALREADY_PAST_BREAKEVEN"


# ===========================================================================
# 6.8 — SL exactly at entry
# ===========================================================================


class TestSLExactlyAtEntry:
    """SL == entry → already at breakeven (AC #4/#5)."""

    def test_long_sl_at_entry(self):
        """LONG: sl_price == entry_price → already at breakeven."""
        checker = BreakevenChecker()
        result = checker.check(
            symbol="TEST", account_id="acc-1",
            entry_price=Decimal("1000"), sl_price=Decimal("1000"),
            direction="LONG", status="PARTIAL_EXIT",
        )
        assert result.should_update is False
        assert result.update_reason == "SL_ALREADY_PAST_BREAKEVEN"

    def test_short_sl_at_entry(self):
        """SHORT: sl_price == entry_price → already at breakeven."""
        checker = BreakevenChecker()
        result = checker.check(
            symbol="TEST", account_id="acc-1",
            entry_price=Decimal("1000"), sl_price=Decimal("1000"),
            direction="SHORT", status="PARTIAL_EXIT",
        )
        assert result.should_update is False
        assert result.update_reason == "SL_ALREADY_PAST_BREAKEVEN"


# ===========================================================================
# 6.9 — Disabled config
# ===========================================================================


class TestDisabledConfig:
    """enabled=False → should_update=False, reason=BREAKEVEN_DISABLED (AC #8)."""

    def test_disabled(self):
        """Disabled config → no update."""
        cfg = BreakevenConfig(enabled=False)
        checker = BreakevenChecker(config=cfg)
        result = checker.check(
            symbol="TEST", account_id="acc-1",
            entry_price=Decimal("1000"), sl_price=Decimal("980"),
            direction="LONG", status="PARTIAL_EXIT",
        )
        assert result.should_update is False
        assert result.update_reason == "BREAKEVEN_DISABLED"


# ===========================================================================
# 6.10 — Invalid input: None entry_price
# ===========================================================================


class TestInvalidInputEntryPrice:
    """None entry_price → should_update=False, reason=INVALID_INPUT (AC #9)."""

    def test_none_entry_price(self):
        """None entry_price → INVALID_INPUT."""
        checker = BreakevenChecker()
        result = checker.check(
            symbol="TEST", account_id="acc-1",
            entry_price=None, sl_price=Decimal("980"),
            direction="LONG", status="PARTIAL_EXIT",
        )
        assert result.should_update is False
        assert result.update_reason == "INVALID_INPUT"


# ===========================================================================
# 6.11 — Invalid input: None sl_price
# ===========================================================================


class TestInvalidInputSLPrice:
    """None sl_price → should_update=False, reason=INVALID_INPUT."""

    def test_none_sl_price(self):
        """None sl_price → INVALID_INPUT."""
        checker = BreakevenChecker()
        result = checker.check(
            symbol="TEST", account_id="acc-1",
            entry_price=Decimal("1000"), sl_price=None,
            direction="LONG", status="PARTIAL_EXIT",
        )
        assert result.should_update is False
        assert result.update_reason == "INVALID_INPUT"


# ===========================================================================
# 6.12 — Invalid input: bad direction
# ===========================================================================


class TestInvalidDirection:
    """Bad direction → should_update=False, reason=INVALID_INPUT."""

    def test_bad_direction(self):
        """Direction 'UP' → INVALID_INPUT."""
        checker = BreakevenChecker()
        result = checker.check(
            symbol="TEST", account_id="acc-1",
            entry_price=Decimal("1000"), sl_price=Decimal("980"),
            direction="UP", status="PARTIAL_EXIT",
        )
        assert result.should_update is False
        assert result.update_reason == "INVALID_INPUT"


# ===========================================================================
# 6.13 — Buffer offset
# ===========================================================================


class TestBufferOffset:
    """buffer_pct > 0 → SL slightly above/below entry."""

    def test_long_buffer(self):
        """LONG buffer_pct=0.001 → new_sl = entry + entry*0.001."""
        cfg = BreakevenConfig(enabled=True, buffer_pct=0.001)
        checker = BreakevenChecker(config=cfg)
        result = checker.check(
            symbol="TEST", account_id="acc-1",
            entry_price=Decimal("1000"), sl_price=Decimal("980"),
            direction="LONG", status="PARTIAL_EXIT",
        )
        assert result.should_update is True
        # 1000 + 1000*0.001 = 1001
        assert result.new_sl_price == Decimal("1001.000")

    def test_short_buffer(self):
        """SHORT buffer_pct=0.001 → new_sl = entry - entry*0.001."""
        cfg = BreakevenConfig(enabled=True, buffer_pct=0.001)
        checker = BreakevenChecker(config=cfg)
        result = checker.check(
            symbol="TEST", account_id="acc-1",
            entry_price=Decimal("1000"), sl_price=Decimal("1020"),
            direction="SHORT", status="PARTIAL_EXIT",
        )
        assert result.should_update is True
        # 1000 - 1000*0.001 = 999
        assert result.new_sl_price == Decimal("999.000")


# ===========================================================================
# 6.14 — Symbol and account_id passthrough
# ===========================================================================


class TestPassthrough:
    """Symbol and account_id are passed through to result."""

    def test_passthrough(self):
        """Symbol and account_id appear in result."""
        checker = BreakevenChecker()
        result = checker.check(
            symbol="RELIANCE", account_id="acc-42",
            entry_price=Decimal("2500"), sl_price=Decimal("2450"),
            direction="LONG", status="PARTIAL_EXIT",
        )
        assert result.symbol == "RELIANCE"
        assert result.account_id == "acc-42"
        assert result.entry_price == Decimal("2500")
        assert result.direction == "LONG"


# ===========================================================================
# 6.15 — WARNING log for invalid inputs
# ===========================================================================


class TestWarningLogs:
    """caplog verification for invalid inputs (AC #9)."""

    def test_none_entry_logs_warning(self, caplog):
        """None entry_price → logs WARNING."""
        checker = BreakevenChecker()
        with caplog.at_level(logging.WARNING):
            checker.check(
                symbol="TEST", account_id="acc-1",
                entry_price=None, sl_price=Decimal("980"),
                direction="LONG", status="PARTIAL_EXIT",
            )
        assert "INVALID_INPUT" in caplog.text or "invalid" in caplog.text.lower()

    def test_zero_entry_price_logs_warning(self, caplog):
        """Zero entry_price → logs WARNING (M2/M3)."""
        checker = BreakevenChecker()
        with caplog.at_level(logging.WARNING):
            result = checker.check(
                symbol="TEST", account_id="acc-1",
                entry_price=Decimal("0"), sl_price=Decimal("980"),
                direction="LONG", status="PARTIAL_EXIT",
            )
        assert result.should_update is False
        assert result.update_reason == "INVALID_INPUT"
        assert "zero" in caplog.text.lower()

    def test_bad_direction_logs_warning(self, caplog):
        """Bad direction → logs WARNING."""
        checker = BreakevenChecker()
        with caplog.at_level(logging.WARNING):
            checker.check(
                symbol="TEST", account_id="acc-1",
                entry_price=Decimal("1000"), sl_price=Decimal("980"),
                direction="SIDEWAYS", status="PARTIAL_EXIT",
            )
        assert "INVALID_INPUT" in caplog.text or "invalid" in caplog.text.lower()

    def test_success_logs_info(self, caplog):
        """Successful breakeven move → logs INFO (AC #6, M1)."""
        checker = BreakevenChecker()
        with caplog.at_level(logging.INFO):
            result = checker.check(
                symbol="TEST", account_id="acc-1",
                entry_price=Decimal("1000"), sl_price=Decimal("980"),
                direction="LONG", status="PARTIAL_EXIT",
            )
        assert result.should_update is True
        assert "Breakeven SL update" in caplog.text
        assert "TEST" in caplog.text


# ===========================================================================
# 6.16 — L1: Early guards forward entry/sl/direction
# ===========================================================================


class TestEarlyGuardPassthrough:
    """Early guard no_update calls forward entry_price, sl_price, direction."""

    def test_disabled_forwards_fields(self):
        """BREAKEVEN_DISABLED result includes entry/sl/direction."""
        cfg = BreakevenConfig(enabled=False)
        checker = BreakevenChecker(config=cfg)
        result = checker.check(
            symbol="TEST", account_id="acc-1",
            entry_price=Decimal("1000"), sl_price=Decimal("980"),
            direction="LONG", status="PARTIAL_EXIT",
        )
        assert result.entry_price == Decimal("1000")
        assert result.old_sl_price == Decimal("980")
        assert result.direction == "LONG"

    def test_no_partial_exit_forwards_fields(self):
        """NO_PARTIAL_EXIT result includes entry/sl/direction."""
        checker = BreakevenChecker()
        result = checker.check(
            symbol="TEST", account_id="acc-1",
            entry_price=Decimal("1000"), sl_price=Decimal("980"),
            direction="LONG", status="OPEN",
        )
        assert result.entry_price == Decimal("1000")
        assert result.old_sl_price == Decimal("980")
        assert result.direction == "LONG"


# ===========================================================================
# 6.17 — L2: Success details includes "1R partial exit"
# ===========================================================================


class TestSuccessDetailsContext:
    """Success details string includes 1R partial exit context."""

    def test_details_include_1r_context(self):
        """Details mention '1R partial exit' (L2)."""
        checker = BreakevenChecker()
        result = checker.check(
            symbol="TEST", account_id="acc-1",
            entry_price=Decimal("1000"), sl_price=Decimal("980"),
            direction="LONG", status="PARTIAL_EXIT",
        )
        assert "1R partial exit" in result.details
