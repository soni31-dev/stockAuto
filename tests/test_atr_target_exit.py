"""Tests for ATR Target Exit (Story 10.4).

Covers: ATRTargetConfig, _check_atr_target integration with ExitPriorityChecker
"""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.core.exit_manager import (
    EXIT_REASON_ATR_TARGET,
    EXIT_REASON_STOP_LOSS,
    ExitPriorityChecker,
    ExitPriorityConfig,
)


# ---------------------------------------------------------------------------
# Lazy import helper — ATRTargetConfig is added by this story
# ---------------------------------------------------------------------------

def _import_atr_target_config():
    from backend.core.exit_manager import (
        ATRTargetConfig,
        _ATR_TARGET_DB_PARAM_MAP,
        _DEFAULT_ATR_TARGET_MULTIPLIER_5M,
        _DEFAULT_ATR_TARGET_MULTIPLIER_15M,
        _DEFAULT_ATR_TARGET_MULTIPLIER_1H,
    )
    return (
        ATRTargetConfig,
        _ATR_TARGET_DB_PARAM_MAP,
        _DEFAULT_ATR_TARGET_MULTIPLIER_5M,
        _DEFAULT_ATR_TARGET_MULTIPLIER_15M,
        _DEFAULT_ATR_TARGET_MULTIPLIER_1H,
    )


# ===========================================================================
# 6.1 — ATRTargetConfig tests
# ===========================================================================


class TestATRTargetConfig:
    """Config tests: defaults, from_database, partial, error, frozen, get_multiplier."""

    def test_defaults(self):
        """defaults() returns expected multiplier values."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        cfg = ATRTargetConfig.defaults()
        assert cfg.multiplier_5m == 1.5
        assert cfg.multiplier_15m == 2.0
        assert cfg.multiplier_1h == 2.5

    def test_module_level_defaults(self):
        """Module-level default constants match dataclass defaults."""
        (ATRTargetConfig, _, m5m, m15m, m1h) = _import_atr_target_config()
        assert m5m == 1.5
        assert m15m == 2.0
        assert m1h == 2.5

    def test_db_param_map_keys(self):
        """DB param map has expected keys."""
        (_, db_map, *__) = _import_atr_target_config()
        assert "exit_atr_target_multiplier_5m" in db_map
        assert "exit_atr_target_multiplier_15m" in db_map
        assert "exit_atr_target_multiplier_1h" in db_map

    def test_frozen_immutability(self):
        """Config is frozen — cannot assign attributes."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        cfg = ATRTargetConfig.defaults()
        with pytest.raises(AttributeError):
            cfg.multiplier_5m = 3.0  # type: ignore[misc]

    def test_from_database_full(self):
        """from_database loads all params from DB rows."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        rows = [
            SimpleNamespace(parameter_name="exit_atr_target_multiplier_5m", parameter_value="2.0"),
            SimpleNamespace(parameter_name="exit_atr_target_multiplier_15m", parameter_value="3.0"),
            SimpleNamespace(parameter_name="exit_atr_target_multiplier_1h", parameter_value="4.0"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = rows
        cfg = ATRTargetConfig.from_database(session)
        assert cfg.multiplier_5m == 2.0
        assert cfg.multiplier_15m == 3.0
        assert cfg.multiplier_1h == 4.0

    def test_from_database_partial(self):
        """from_database with partial rows uses defaults for missing params."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        rows = [
            SimpleNamespace(parameter_name="exit_atr_target_multiplier_15m", parameter_value="2.5"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = rows
        cfg = ATRTargetConfig.from_database(session)
        assert cfg.multiplier_5m == 1.5  # default
        assert cfg.multiplier_15m == 2.5
        assert cfg.multiplier_1h == 2.5  # default

    def test_from_database_empty_result(self):
        """from_database with no rows returns defaults."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = []
        cfg = ATRTargetConfig.from_database(session)
        assert cfg.multiplier_5m == 1.5
        assert cfg.multiplier_15m == 2.0
        assert cfg.multiplier_1h == 2.5

    def test_from_database_error_fallback(self):
        """from_database falls back to defaults on DB error."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        session = MagicMock()
        session.execute.side_effect = Exception("DB down")
        cfg = ATRTargetConfig.from_database(session)
        assert cfg.multiplier_5m == 1.5
        assert cfg.multiplier_15m == 2.0
        assert cfg.multiplier_1h == 2.5

    def test_from_database_invalid_value(self):
        """from_database handles invalid param values gracefully."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        rows = [
            SimpleNamespace(parameter_name="exit_atr_target_multiplier_5m", parameter_value="not_a_number"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = rows
        cfg = ATRTargetConfig.from_database(session)
        assert cfg.multiplier_5m == 1.5  # falls back to default

    def test_get_multiplier_5m(self):
        """get_multiplier('5m') returns 5M multiplier."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        cfg = ATRTargetConfig.defaults()
        assert cfg.get_multiplier("5m") == 1.5
        assert cfg.get_multiplier("5M") == 1.5

    def test_get_multiplier_15m(self):
        """get_multiplier('15m') returns 15M multiplier."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        cfg = ATRTargetConfig.defaults()
        assert cfg.get_multiplier("15m") == 2.0
        assert cfg.get_multiplier("15M") == 2.0

    def test_get_multiplier_1h(self):
        """get_multiplier('1h') returns 1H multiplier."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        cfg = ATRTargetConfig.defaults()
        assert cfg.get_multiplier("1h") == 2.5
        assert cfg.get_multiplier("1H") == 2.5

    def test_get_multiplier_unknown_fallback(self):
        """get_multiplier with unknown timeframe falls back to 5M multiplier (AC #7)."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        cfg = ATRTargetConfig.defaults()
        assert cfg.get_multiplier("3m") == 1.5
        assert cfg.get_multiplier("daily") == 1.5


# ===========================================================================
# 6.2 — LONG ATR target hit
# ===========================================================================


class TestLongATRTargetHit:
    """LONG: price >= target → exit with ATR_TARGET, priority 2 (AC #1, #2, #3)."""

    def test_long_target_hit(self):
        """LONG: entry=1000, ATR=10, mult=1.5x → target=1015, price=1020 → exit."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        checker = ExitPriorityChecker(
            atr_target_config=ATRTargetConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        market_data = {
            "current_price": Decimal("1020"),
            "atr_value": 10.0,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_ATR_TARGET
        assert result.exit_priority == 2
        assert result.exit_price == Decimal("1020")


# ===========================================================================
# 6.3 — LONG ATR target not hit
# ===========================================================================


class TestLongATRTargetNotHit:
    """LONG: price < target → no exit (AC #4)."""

    def test_long_target_not_hit(self):
        """LONG: entry=1000, ATR=10, mult=1.5x → target=1015, price=1010 → no exit."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        checker = ExitPriorityChecker(
            atr_target_config=ATRTargetConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        market_data = {
            "current_price": Decimal("1010"),
            "atr_value": 10.0,
        }
        result = checker.evaluate(pos, market_data)
        # ATR target doesn't trigger, but no other exit either → no exit
        assert result.exit_reason != EXIT_REASON_ATR_TARGET


# ===========================================================================
# 6.4 — SHORT ATR target hit
# ===========================================================================


class TestShortATRTargetHit:
    """SHORT: price <= target → exit (AC #1, #2, #3)."""

    def test_short_target_hit(self):
        """SHORT: entry=1000, ATR=10, mult=1.5x → target=985, price=980 → exit."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        checker = ExitPriorityChecker(
            atr_target_config=ATRTargetConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("1020"),
            direction="SHORT", entry_price=Decimal("1000"), timeframe="5m",
        )
        market_data = {
            "current_price": Decimal("980"),
            "atr_value": 10.0,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_ATR_TARGET
        assert result.exit_priority == 2


# ===========================================================================
# 6.5 — SHORT ATR target not hit
# ===========================================================================


class TestShortATRTargetNotHit:
    """SHORT: price > target → no exit (AC #4)."""

    def test_short_target_not_hit(self):
        """SHORT: entry=1000, ATR=10, mult=1.5x → target=985, price=990 → no exit."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        checker = ExitPriorityChecker(
            atr_target_config=ATRTargetConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("1020"),
            direction="SHORT", entry_price=Decimal("1000"), timeframe="5m",
        )
        market_data = {
            "current_price": Decimal("990"),
            "atr_value": 10.0,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_ATR_TARGET


# ===========================================================================
# 6.6 — 5M multiplier (1.5x) verification
# ===========================================================================


class TestMultiplier5M:
    """5M timeframe uses 1.5x ATR multiplier (AC #1)."""

    def test_5m_multiplier(self):
        """5M: entry=500, ATR=20 → target=500+(20*1.5)=530, price=530 → exit."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        checker = ExitPriorityChecker(
            atr_target_config=ATRTargetConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("480"),
            direction="LONG", entry_price=Decimal("500"), timeframe="5m",
        )
        market_data = {
            "current_price": Decimal("530"),
            "atr_value": 20.0,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_ATR_TARGET


# ===========================================================================
# 6.7 — 15M multiplier (2.0x) verification
# ===========================================================================


class TestMultiplier15M:
    """15M timeframe uses 2.0x ATR multiplier (AC #1)."""

    def test_15m_multiplier(self):
        """15M: entry=500, ATR=20 → target=500+(20*2.0)=540, price=540 → exit."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        checker = ExitPriorityChecker(
            atr_target_config=ATRTargetConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("480"),
            direction="LONG", entry_price=Decimal("500"), timeframe="15m",
        )
        market_data = {
            "current_price": Decimal("540"),
            "atr_value": 20.0,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_ATR_TARGET

    def test_15m_just_below_target(self):
        """15M: price just below target → no exit."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        checker = ExitPriorityChecker(
            atr_target_config=ATRTargetConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("480"),
            direction="LONG", entry_price=Decimal("500"), timeframe="15m",
        )
        market_data = {
            "current_price": Decimal("539.99"),
            "atr_value": 20.0,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_ATR_TARGET


# ===========================================================================
# 6.8 — 1H multiplier (2.5x) verification
# ===========================================================================


class TestMultiplier1H:
    """1H timeframe uses 2.5x ATR multiplier (AC #1)."""

    def test_1h_multiplier(self):
        """1H: entry=500, ATR=20 → target=500+(20*2.5)=550, price=550 → exit."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        checker = ExitPriorityChecker(
            atr_target_config=ATRTargetConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("480"),
            direction="LONG", entry_price=Decimal("500"), timeframe="1h",
        )
        market_data = {
            "current_price": Decimal("550"),
            "atr_value": 20.0,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_ATR_TARGET


# ===========================================================================
# 6.9 — No ATR value
# ===========================================================================


class TestNoATRValue:
    """No atr_value in market_data → graceful skip (AC #6)."""

    def test_no_atr_value(self):
        """Missing atr_value → no exit from ATR target."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        checker = ExitPriorityChecker(
            atr_target_config=ATRTargetConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        market_data = {"current_price": Decimal("1020")}
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_ATR_TARGET

    def test_atr_value_none(self):
        """atr_value=None → no exit from ATR target."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        checker = ExitPriorityChecker(
            atr_target_config=ATRTargetConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        market_data = {"current_price": Decimal("1020"), "atr_value": None}
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_ATR_TARGET


# ===========================================================================
# 6.10 — No current_price
# ===========================================================================


class TestNoCurrentPrice:
    """No current_price → graceful skip."""

    def test_no_current_price(self):
        """Missing current_price → no exit."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        checker = ExitPriorityChecker(
            atr_target_config=ATRTargetConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=None,
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        market_data = {"atr_value": 10.0}
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is False


# ===========================================================================
# 6.11 — Boundary: price exactly at target (inclusive)
# ===========================================================================


class TestBoundaryExactlyAtTarget:
    """Price exactly at target → exit triggered (AC #3 inclusive)."""

    def test_long_exactly_at_target(self):
        """LONG: entry=1000, ATR=10, mult=1.5x → target=1015, price=1015 → exit."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        checker = ExitPriorityChecker(
            atr_target_config=ATRTargetConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        market_data = {
            "current_price": Decimal("1015"),
            "atr_value": 10.0,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_ATR_TARGET

    def test_short_exactly_at_target(self):
        """SHORT: entry=1000, ATR=10, mult=1.5x → target=985, price=985 → exit."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        checker = ExitPriorityChecker(
            atr_target_config=ATRTargetConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("1020"),
            direction="SHORT", entry_price=Decimal("1000"), timeframe="5m",
        )
        market_data = {
            "current_price": Decimal("985"),
            "atr_value": 10.0,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_ATR_TARGET


# ===========================================================================
# 6.12 — Details string includes target and multiplier
# ===========================================================================


class TestDetailsString:
    """Details string includes target price and multiplier (AC #9)."""

    def test_details_content(self):
        """Details mention target price, ATR value, and multiplier."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        checker = ExitPriorityChecker(
            atr_target_config=ATRTargetConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        market_data = {
            "current_price": Decimal("1020"),
            "atr_value": 10.0,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert "1015" in result.details  # target price
        assert "1.5" in result.details   # multiplier
        assert "10" in result.details    # ATR value


# ===========================================================================
# 6.13 — Short-circuit: SL triggers, ATR target not evaluated
# ===========================================================================


class TestShortCircuitSLBeforeATR:
    """SL triggers at P1, ATR target at P2 not evaluated (AC #8)."""

    def test_sl_preempts_atr(self):
        """SL hit → exit at P1, ATR target not evaluated."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        checker = ExitPriorityChecker(
            atr_target_config=ATRTargetConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("990"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        # Price below SL AND would also trigger ATR target
        market_data = {
            "current_price": Decimal("980"),
            "atr_value": 10.0,  # target would be 1015, not hit anyway
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_STOP_LOSS
        assert result.exit_priority == 1
        assert result.checks_performed == 1  # short-circuited at P1


# ===========================================================================
# 6.14 — Custom config multipliers
# ===========================================================================


class TestCustomConfigMultipliers:
    """Custom config multipliers work correctly."""

    def test_custom_multipliers(self):
        """Custom multipliers override defaults."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        cfg = ATRTargetConfig(multiplier_5m=3.0, multiplier_15m=4.0, multiplier_1h=5.0)
        checker = ExitPriorityChecker(atr_target_config=cfg)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        # Custom 3.0x: target = 1000 + 10*3.0 = 1030
        market_data = {
            "current_price": Decimal("1030"),
            "atr_value": 10.0,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_ATR_TARGET


# ===========================================================================
# 6.15 — Integration: full evaluate() pipeline returns exit_priority=2
# ===========================================================================


class TestIntegrationPipeline:
    """ATR target within full evaluate() pipeline returns correct priority."""

    def test_evaluate_returns_priority_2(self):
        """Full pipeline: ATR target exit returns exit_priority=2, checks_performed=2."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        checker = ExitPriorityChecker(
            atr_target_config=ATRTargetConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="RELIANCE", account_id="acc-42", sl_price=Decimal("2450"),
            direction="LONG", entry_price=Decimal("2500"), timeframe="15m",
        )
        # 15M: 2.0x → target = 2500 + 50*2.0 = 2600
        market_data = {
            "current_price": Decimal("2605"),
            "atr_value": 50.0,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_ATR_TARGET
        assert result.exit_priority == 2
        assert result.checks_performed == 2
        assert result.symbol == "RELIANCE"
        assert result.account_id == "acc-42"


# ===========================================================================
# Edge case: ATR value = 0.0 (target equals entry price)
# ===========================================================================


class TestATRValueZero:
    """ATR=0 means target equals entry — any movement triggers exit."""

    def test_atr_zero_long_triggers(self):
        """ATR=0 → target=entry, price at entry → exit (inclusive >=)."""
        ATRTargetConfig, *_ = _import_atr_target_config()
        checker = ExitPriorityChecker(
            atr_target_config=ATRTargetConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        market_data = {
            "current_price": Decimal("1000"),
            "atr_value": 0.0,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_ATR_TARGET
