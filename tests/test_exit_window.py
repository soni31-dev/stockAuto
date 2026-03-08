"""Tests for timeframe-specific exit window configuration and checking.

TDD tests for ExitWindowConfig, ExitWindowResult, and ExitWindowChecker.
"""

from datetime import datetime
from unittest.mock import MagicMock

import pytest


# --- Helpers ---

def _make_position(
    symbol: str = "RELIANCE",
    timeframe: str = "5m",
    entry_time: datetime | None = None,
) -> dict:
    return {
        "symbol": symbol,
        "timeframe": timeframe,
        "entry_time": entry_time or datetime(2026, 3, 8, 10, 0),
    }


# ================================
# ExitWindowConfig Tests
# ================================

class TestExitWindowConfig:
    def test_defaults_returns_expected_values(self):
        from backend.core.execution.exit_window import (
            DEFAULT_EXIT_WINDOWS,
            ExitWindowConfig,
        )

        config = ExitWindowConfig.defaults()
        assert config.windows == DEFAULT_EXIT_WINDOWS
        assert config.windows == (("5m", 15), ("15m", 60), ("1h", 240))

    def test_frozen_immutability(self):
        from backend.core.execution.exit_window import ExitWindowConfig

        config = ExitWindowConfig.defaults()
        with pytest.raises(AttributeError):
            config.windows = (("1m", 5),)

    def test_get_window_minutes_known_timeframes(self):
        from backend.core.execution.exit_window import ExitWindowConfig

        config = ExitWindowConfig.defaults()
        assert config.get_window_minutes("5m") == 15
        assert config.get_window_minutes("15m") == 60
        assert config.get_window_minutes("1h") == 240

    def test_get_window_minutes_unknown_timeframe_returns_zero(self):
        from backend.core.execution.exit_window import ExitWindowConfig

        config = ExitWindowConfig.defaults()
        assert config.get_window_minutes("1m") == 0
        assert config.get_window_minutes("unknown") == 0

    def test_custom_config(self):
        from backend.core.execution.exit_window import ExitWindowConfig

        config = ExitWindowConfig(windows=(("1d", 1440), ("4h", 480)))
        assert config.get_window_minutes("1d") == 1440
        assert config.get_window_minutes("4h") == 480

    def test_from_database_loads_values(self):
        from backend.core.execution.exit_window import ExitWindowConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="exit_window_5m", parameter_value="20", data_type="int"),
            MagicMock(parameter_name="exit_window_15m", parameter_value="90", data_type="int"),
            MagicMock(parameter_name="exit_window_1h", parameter_value="300", data_type="int"),
        ]
        config = ExitWindowConfig.from_database(mock_session)
        assert config.get_window_minutes("5m") == 20
        assert config.get_window_minutes("15m") == 90
        assert config.get_window_minutes("1h") == 300
        # Verify windows sorted ASC by duration
        assert config.windows == (("5m", 20), ("15m", 90), ("1h", 300))

    def test_from_database_error_returns_defaults(self):
        from backend.core.execution.exit_window import ExitWindowConfig

        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB down")
        config = ExitWindowConfig.from_database(mock_session)
        assert config == ExitWindowConfig.defaults()

    def test_from_database_empty_result_returns_defaults(self):
        from backend.core.execution.exit_window import ExitWindowConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []
        config = ExitWindowConfig.from_database(mock_session)
        assert config == ExitWindowConfig.defaults()

    def test_from_database_partial_results_uses_defaults_for_missing(self):
        """If DB only has some params, missing ones use defaults."""
        from backend.core.execution.exit_window import ExitWindowConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="exit_window_5m", parameter_value="25", data_type="int"),
        ]
        config = ExitWindowConfig.from_database(mock_session)
        assert config.get_window_minutes("5m") == 25   # from DB
        assert config.get_window_minutes("15m") == 60   # default
        assert config.get_window_minutes("1h") == 240   # default


# ================================
# ExitWindowResult Tests
# ================================

class TestExitWindowResult:
    def test_creation_eligible(self):
        from backend.core.execution.exit_window import ExitWindowResult

        result = ExitWindowResult(
            symbol="RELIANCE",
            timeframe="5m",
            eligible=True,
            exit_reason="MAX_TIME_EXIT",
            elapsed_minutes=16.5,
            window_minutes=15,
        )
        assert result.symbol == "RELIANCE"
        assert result.timeframe == "5m"
        assert result.eligible is True
        assert result.exit_reason == "MAX_TIME_EXIT"
        assert result.elapsed_minutes == 16.5
        assert result.window_minutes == 15

    def test_creation_not_eligible(self):
        from backend.core.execution.exit_window import ExitWindowResult

        result = ExitWindowResult(
            symbol="TCS",
            timeframe="15m",
            eligible=False,
            exit_reason="",
            elapsed_minutes=30.0,
            window_minutes=60,
        )
        assert result.eligible is False
        assert result.exit_reason == ""

    def test_frozen_immutability(self):
        from backend.core.execution.exit_window import ExitWindowResult

        result = ExitWindowResult(
            symbol="RELIANCE",
            timeframe="5m",
            eligible=False,
            exit_reason="",
            elapsed_minutes=10.0,
            window_minutes=15,
        )
        with pytest.raises(AttributeError):
            result.eligible = True
        with pytest.raises(AttributeError):
            result.exit_reason = "MAX_TIME_EXIT"


# ================================
# ExitWindowChecker Tests
# ================================

class TestExitWindowCheckerInit:
    def test_default_config(self):
        from backend.core.execution.exit_window import (
            ExitWindowChecker,
            ExitWindowConfig,
        )

        checker = ExitWindowChecker()
        assert checker.config == ExitWindowConfig.defaults()

    def test_custom_config(self):
        from backend.core.execution.exit_window import (
            ExitWindowChecker,
            ExitWindowConfig,
        )

        config = ExitWindowConfig(windows=(("1h", 120),))
        checker = ExitWindowChecker(config=config)
        assert checker.config == config


class TestCheckExitWindow:
    """Test individual exit window checks for each timeframe."""

    def test_5m_not_exceeded(self):
        from backend.core.execution.exit_window import ExitWindowChecker

        checker = ExitWindowChecker()
        entry = datetime(2026, 3, 8, 10, 0)
        current = datetime(2026, 3, 8, 10, 14)  # 14 min elapsed
        result = checker.check_exit_window("RELIANCE", "5m", entry, current)
        assert result.eligible is False
        assert result.exit_reason == ""
        assert result.elapsed_minutes == 14.0
        assert result.window_minutes == 15

    def test_5m_exceeded(self):
        from backend.core.execution.exit_window import ExitWindowChecker

        checker = ExitWindowChecker()
        entry = datetime(2026, 3, 8, 10, 0)
        current = datetime(2026, 3, 8, 10, 16)  # 16 min elapsed
        result = checker.check_exit_window("RELIANCE", "5m", entry, current)
        assert result.eligible is True
        assert result.exit_reason == "MAX_TIME_EXIT"
        assert result.elapsed_minutes == 16.0
        assert result.window_minutes == 15

    def test_15m_not_exceeded(self):
        from backend.core.execution.exit_window import ExitWindowChecker

        checker = ExitWindowChecker()
        entry = datetime(2026, 3, 8, 10, 0)
        current = datetime(2026, 3, 8, 10, 59)  # 59 min elapsed
        result = checker.check_exit_window("RELIANCE", "15m", entry, current)
        assert result.eligible is False
        assert result.elapsed_minutes == 59.0

    def test_15m_exceeded(self):
        from backend.core.execution.exit_window import ExitWindowChecker

        checker = ExitWindowChecker()
        entry = datetime(2026, 3, 8, 10, 0)
        current = datetime(2026, 3, 8, 11, 1)  # 61 min elapsed
        result = checker.check_exit_window("RELIANCE", "15m", entry, current)
        assert result.eligible is True
        assert result.exit_reason == "MAX_TIME_EXIT"
        assert result.elapsed_minutes == 61.0

    def test_1h_not_exceeded(self):
        from backend.core.execution.exit_window import ExitWindowChecker

        checker = ExitWindowChecker()
        entry = datetime(2026, 3, 8, 10, 0)
        current = datetime(2026, 3, 8, 13, 59)  # 239 min elapsed
        result = checker.check_exit_window("RELIANCE", "1h", entry, current)
        assert result.eligible is False
        assert result.elapsed_minutes == 239.0

    def test_1h_exceeded(self):
        from backend.core.execution.exit_window import ExitWindowChecker

        checker = ExitWindowChecker()
        entry = datetime(2026, 3, 8, 10, 0)
        current = datetime(2026, 3, 8, 14, 1)  # 241 min elapsed
        result = checker.check_exit_window("RELIANCE", "1h", entry, current)
        assert result.eligible is True
        assert result.exit_reason == "MAX_TIME_EXIT"
        assert result.elapsed_minutes == 241.0

    def test_exact_boundary_not_eligible(self):
        """At exactly the window boundary, position is NOT yet eligible (strict >)."""
        from backend.core.execution.exit_window import ExitWindowChecker

        checker = ExitWindowChecker()
        entry = datetime(2026, 3, 8, 10, 0)
        current = datetime(2026, 3, 8, 10, 15)  # exactly 15 min = 5m window
        result = checker.check_exit_window("RELIANCE", "5m", entry, current)
        assert result.eligible is False
        assert result.elapsed_minutes == 15.0

    def test_unknown_timeframe_zero_window_immediately_eligible(self):
        """Unknown timeframe returns window=0, so position is immediately eligible."""
        from backend.core.execution.exit_window import ExitWindowChecker

        checker = ExitWindowChecker()
        entry = datetime(2026, 3, 8, 10, 0)
        current = datetime(2026, 3, 8, 10, 0, 1)  # 1 second later
        result = checker.check_exit_window("RELIANCE", "1m", entry, current)
        assert result.eligible is True
        assert result.exit_reason == "MAX_TIME_EXIT"
        assert result.window_minutes == 0

    def test_negative_elapsed_time_not_eligible(self):
        """If current_time < entry_time (clock skew/bad data), not eligible."""
        from backend.core.execution.exit_window import ExitWindowChecker

        checker = ExitWindowChecker()
        entry = datetime(2026, 3, 8, 10, 15)
        current = datetime(2026, 3, 8, 10, 0)  # 15 min before entry
        result = checker.check_exit_window("RELIANCE", "5m", entry, current)
        assert result.eligible is False
        assert result.elapsed_minutes < 0


class TestCheckMultiple:
    """Test batch checking of multiple positions."""

    def test_multiple_positions_mixed_results(self):
        from backend.core.execution.exit_window import ExitWindowChecker

        checker = ExitWindowChecker()
        base_time = datetime(2026, 3, 8, 10, 0)
        positions = [
            _make_position("RELIANCE", "5m", base_time),       # will check at 10:16 = 16 min > 15 → eligible
            _make_position("TCS", "15m", base_time),            # will check at 10:16 = 16 min < 60 → not eligible
            _make_position("INFY", "1h", base_time),            # will check at 10:16 = 16 min < 240 → not eligible
        ]
        current = datetime(2026, 3, 8, 10, 16)
        results = checker.check_multiple(positions, current)
        assert len(results) == 3

        # RELIANCE 5m: 16 min > 15 → eligible
        assert results[0].symbol == "RELIANCE"
        assert results[0].eligible is True

        # TCS 15m: 16 min < 60 → not eligible
        assert results[1].symbol == "TCS"
        assert results[1].eligible is False

        # INFY 1h: 16 min < 240 → not eligible
        assert results[2].symbol == "INFY"
        assert results[2].eligible is False

    def test_empty_positions_returns_empty(self):
        from backend.core.execution.exit_window import ExitWindowChecker

        checker = ExitWindowChecker()
        current = datetime(2026, 3, 8, 10, 0)
        results = checker.check_multiple([], current)
        assert results == []

    def test_error_in_one_position_does_not_crash_others(self):
        """Per-position error handling: bad position doesn't crash batch."""
        from backend.core.execution.exit_window import ExitWindowChecker

        checker = ExitWindowChecker()
        base_time = datetime(2026, 3, 8, 10, 0)
        positions = [
            _make_position("RELIANCE", "5m", base_time),
            {"symbol": "BAD", "timeframe": "5m"},  # missing entry_time
            _make_position("TCS", "15m", base_time),
        ]
        current = datetime(2026, 3, 8, 10, 16)
        results = checker.check_multiple(positions, current)
        # Should get results for RELIANCE and TCS, skip BAD
        assert len(results) == 2
        symbols = [r.symbol for r in results]
        assert "RELIANCE" in symbols
        assert "TCS" in symbols
