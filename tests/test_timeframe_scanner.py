"""Tests for timeframe scanner module.

TDD tests for ScannerConfig, ScanResult, and TimeframeScanner classes.
"""

import time
from datetime import datetime
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from backend.core.pattern_detector import (
    CandleData,
    Direction,
    PatternDetector,
    PatternResult,
)
from backend.core.timeframe_scanner import (
    DEFAULT_MAX_WORKERS,
    DEFAULT_SCAN_TIMEOUT,
    DEFAULT_TIMEFRAMES,
    ScannerConfig,
    ScanResult,
    TimeframeScanner,
)


# --- Helpers ---

def _make_candle(
    symbol: str = "RELIANCE",
    timeframe: str = "5m",
    open_: str = "100",
    high: str = "110",
    low: str = "90",
    close: str = "105",
    volume: int = 1000,
    timestamp: datetime | None = None,
) -> CandleData:
    return CandleData(
        open=Decimal(open_),
        high=Decimal(high),
        low=Decimal(low),
        close=Decimal(close),
        volume=volume,
        symbol=symbol,
        timeframe=timeframe,
        timestamp=timestamp or datetime(2026, 3, 8, 10, 0),
    )


def _make_candle_sequence(
    symbol: str = "RELIANCE",
    timeframe: str = "5m",
    count: int = 3,
) -> list[CandleData]:
    """Create a sequence of candles with ascending prices."""
    candles = []
    base = 100
    for i in range(count):
        hour = 10 + (i * 5) // 60
        minute = (i * 5) % 60
        candles.append(_make_candle(
            symbol=symbol,
            timeframe=timeframe,
            open_=str(base + i * 5),
            high=str(base + i * 5 + 10),
            low=str(base + i * 5 - 5),
            close=str(base + i * 5 + 5),
            timestamp=datetime(2026, 3, 8, hour, minute),
        ))
    return candles


# =====================
# ScannerConfig Tests
# =====================

class TestScannerConfig:
    def test_defaults_returns_expected_values(self):
        config = ScannerConfig.defaults()
        assert config.timeframes == ("5m", "15m", "1h")
        assert config.max_workers == 3
        assert config.scan_timeout_seconds == 5

    def test_defaults_match_module_constants(self):
        config = ScannerConfig.defaults()
        assert config.timeframes == DEFAULT_TIMEFRAMES
        assert config.max_workers == DEFAULT_MAX_WORKERS
        assert config.scan_timeout_seconds == DEFAULT_SCAN_TIMEOUT

    def test_frozen_immutability(self):
        config = ScannerConfig.defaults()
        with pytest.raises(AttributeError):
            config.max_workers = 10
        with pytest.raises(AttributeError):
            config.timeframes = ("1m",)
        with pytest.raises(AttributeError):
            config.scan_timeout_seconds = 30

    def test_custom_values(self):
        config = ScannerConfig(
            timeframes=("1m", "5m"),
            max_workers=2,
            scan_timeout_seconds=10,
        )
        assert config.timeframes == ("1m", "5m")
        assert config.max_workers == 2
        assert config.scan_timeout_seconds == 10

    def test_from_database_loads_values(self):
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="scanner_timeframes", parameter_value="1m,5m", data_type="string"),
            MagicMock(parameter_name="scanner_max_workers", parameter_value="6", data_type="int"),
            MagicMock(parameter_name="scanner_scan_timeout", parameter_value="10", data_type="int"),
        ]
        config = ScannerConfig.from_database(mock_session)
        assert config.timeframes == ("1m", "5m")
        assert config.max_workers == 6
        assert config.scan_timeout_seconds == 10

    def test_from_database_error_returns_defaults(self):
        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB connection failed")
        config = ScannerConfig.from_database(mock_session)
        assert config == ScannerConfig.defaults()

    def test_from_database_empty_result_returns_defaults(self):
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []
        config = ScannerConfig.from_database(mock_session)
        assert config == ScannerConfig.defaults()

    def test_from_database_partial_values_use_defaults_for_missing(self):
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="scanner_max_workers", parameter_value="4", data_type="int"),
        ]
        config = ScannerConfig.from_database(mock_session)
        assert config.timeframes == DEFAULT_TIMEFRAMES  # default
        assert config.max_workers == 4  # from DB
        assert config.scan_timeout_seconds == DEFAULT_SCAN_TIMEOUT  # default

    def test_from_database_ignores_unknown_params(self):
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="scanner_unknown_param", parameter_value="xyz", data_type="string"),
        ]
        config = ScannerConfig.from_database(mock_session)
        assert config == ScannerConfig.defaults()


# =====================
# ScanResult Tests
# =====================

class TestScanResult:
    def test_creation(self):
        now = datetime(2026, 3, 8, 10, 5)
        result = ScanResult(
            timeframe="5m",
            symbol="RELIANCE",
            patterns=(),
            scan_duration_ms=1.5,
            timestamp=now,
        )
        assert result.timeframe == "5m"
        assert result.symbol == "RELIANCE"
        assert result.patterns == ()
        assert result.scan_duration_ms == 1.5
        assert result.timestamp == now

    def test_frozen_immutability(self):
        result = ScanResult(
            timeframe="5m",
            symbol="TCS",
            patterns=(),
            scan_duration_ms=2.0,
            timestamp=datetime(2026, 3, 8, 10, 0),
        )
        with pytest.raises(AttributeError):
            result.symbol = "INFY"
        with pytest.raises(AttributeError):
            result.patterns = ("fake",)

    def test_with_pattern_results(self):
        from backend.core.pattern_detector import Direction

        pattern = PatternResult(
            name="Hammer",
            direction=Direction.LONG,
            confidence=55,
            symbol="RELIANCE",
            timeframe="5m",
            timestamp=datetime(2026, 3, 8, 10, 0),
        )
        result = ScanResult(
            timeframe="5m",
            symbol="RELIANCE",
            patterns=(pattern,),
            scan_duration_ms=1.0,
            timestamp=datetime(2026, 3, 8, 10, 0),
        )
        assert len(result.patterns) == 1
        assert result.patterns[0].name == "Hammer"


# =====================
# TimeframeScanner Tests
# =====================

class TestTimeframeScannerInit:
    def test_default_config(self):
        detector = PatternDetector()
        scanner = TimeframeScanner(detector)
        assert scanner.config == ScannerConfig.defaults()

    def test_custom_config(self):
        config = ScannerConfig(timeframes=("1m",), max_workers=1, scan_timeout_seconds=2)
        scanner = TimeframeScanner(PatternDetector(), config=config)
        assert scanner.config == config


class TestScanTimeframe:
    def test_single_symbol_returns_scan_result(self):
        detector = PatternDetector()
        scanner = TimeframeScanner(detector)
        candles = {"RELIANCE": _make_candle_sequence("RELIANCE", "5m", 3)}
        results = scanner.scan_timeframe("5m", candles)
        assert len(results) == 1
        assert results[0].timeframe == "5m"
        assert results[0].symbol == "RELIANCE"
        assert isinstance(results[0].scan_duration_ms, float)
        assert results[0].scan_duration_ms >= 0

    def test_multiple_symbols(self):
        detector = PatternDetector()
        scanner = TimeframeScanner(detector)
        candles = {
            "RELIANCE": _make_candle_sequence("RELIANCE", "5m", 3),
            "TCS": _make_candle_sequence("TCS", "5m", 3),
            "INFY": _make_candle_sequence("INFY", "5m", 3),
        }
        results = scanner.scan_timeframe("5m", candles)
        assert len(results) == 3
        symbols = {r.symbol for r in results}
        assert symbols == {"RELIANCE", "TCS", "INFY"}

    def test_empty_candles_returns_empty(self):
        scanner = TimeframeScanner(PatternDetector())
        results = scanner.scan_timeframe("5m", {})
        assert results == []

    def test_symbol_with_empty_candle_list(self):
        scanner = TimeframeScanner(PatternDetector())
        candles = {"RELIANCE": []}
        results = scanner.scan_timeframe("5m", candles)
        assert len(results) == 1
        assert results[0].patterns == ()

    def test_single_candle_only_single_detection(self):
        scanner = TimeframeScanner(PatternDetector())
        candles = {"RELIANCE": [_make_candle("RELIANCE", "5m")]}
        results = scanner.scan_timeframe("5m", candles)
        assert len(results) == 1
        # Only single-candle detection should run (dual/triple need more candles)

    def test_two_candles_single_and_dual_detection(self):
        scanner = TimeframeScanner(PatternDetector())
        candles = {"RELIANCE": _make_candle_sequence("RELIANCE", "5m", 2)}
        results = scanner.scan_timeframe("5m", candles)
        assert len(results) == 1

    def test_results_contain_patterns_tuple(self):
        scanner = TimeframeScanner(PatternDetector())
        candles = {"RELIANCE": _make_candle_sequence("RELIANCE", "5m", 3)}
        results = scanner.scan_timeframe("5m", candles)
        assert isinstance(results[0].patterns, tuple)

    def test_detects_actual_patterns_doji(self):
        """Verify scanner actually detects patterns — Doji candle (open == close)."""
        scanner = TimeframeScanner(PatternDetector())
        doji = CandleData(
            open=Decimal("100"),
            high=Decimal("110"),
            low=Decimal("90"),
            close=Decimal("100"),
            volume=1000,
            symbol="RELIANCE",
            timeframe="5m",
            timestamp=datetime(2026, 3, 8, 10, 0),
        )
        candles = {"RELIANCE": [doji]}
        results = scanner.scan_timeframe("5m", candles)
        assert len(results) == 1
        assert len(results[0].patterns) >= 1
        pattern_names = [p.name for p in results[0].patterns]
        assert "Doji" in pattern_names
        doji_pattern = [p for p in results[0].patterns if p.name == "Doji"][0]
        assert doji_pattern.direction.value == "NEUTRAL"
        assert doji_pattern.confidence == 40
        assert doji_pattern.symbol == "RELIANCE"
        assert doji_pattern.timeframe == "5m"

    def test_detects_actual_patterns_via_scan_all(self):
        """End-to-end: scan_all_timeframes produces results with detected patterns."""
        scanner = TimeframeScanner(PatternDetector())
        doji = CandleData(
            open=Decimal("100"),
            high=Decimal("110"),
            low=Decimal("90"),
            close=Decimal("100"),
            volume=1000,
            symbol="TCS",
            timeframe="15m",
            timestamp=datetime(2026, 3, 8, 10, 0),
        )
        candle_groups = {"15m": {"TCS": [doji]}}
        results = scanner.scan_all_timeframes(candle_groups)
        pattern_names = [p.name for p in results["15m"][0].patterns]
        assert "Doji" in pattern_names

    def test_performance_single_symbol_under_2_seconds(self):
        scanner = TimeframeScanner(PatternDetector())
        candles = {"RELIANCE": _make_candle_sequence("RELIANCE", "5m", 30)}
        start = time.monotonic()
        results = scanner.scan_timeframe("5m", candles)
        elapsed = time.monotonic() - start
        assert elapsed < 2.0
        assert results[0].scan_duration_ms < 2000

    def test_performance_20_symbols_under_5_seconds(self):
        scanner = TimeframeScanner(PatternDetector())
        symbols = [f"STOCK_{i}" for i in range(20)]
        candles = {s: _make_candle_sequence(s, "5m", 25) for s in symbols}
        start = time.monotonic()
        results = scanner.scan_timeframe("5m", candles)
        elapsed = time.monotonic() - start
        assert elapsed < 5.0
        assert len(results) == 20


    def test_error_in_one_symbol_does_not_crash_others(self):
        """M1 fix: bad data in one symbol should not lose results for other symbols."""
        from unittest.mock import patch

        scanner = TimeframeScanner(PatternDetector())
        good_candle = _make_candle("TCS", "5m")
        candles = {
            "RELIANCE": [good_candle],
            "TCS": [good_candle],
        }

        # Patch _detect_all_patterns to raise on first call only
        original = scanner._detect_all_patterns
        call_count = [0]

        def failing_detect(c):
            call_count[0] += 1
            if call_count[0] == 1:
                raise ValueError("Simulated detection failure")
            return original(c)

        with patch.object(scanner, "_detect_all_patterns", side_effect=failing_detect):
            results = scanner.scan_timeframe("5m", candles)

        # Both symbols should have results (failed one gets empty patterns)
        assert len(results) == 2
        pattern_counts = [len(r.patterns) for r in results]
        assert 0 in pattern_counts  # The failed one


class TestScanAllTimeframes:
    def test_dispatches_all_timeframes(self):
        scanner = TimeframeScanner(PatternDetector())
        candle_groups = {
            "5m": {"RELIANCE": _make_candle_sequence("RELIANCE", "5m", 3)},
            "15m": {"RELIANCE": _make_candle_sequence("RELIANCE", "15m", 3)},
            "1h": {"RELIANCE": _make_candle_sequence("RELIANCE", "1h", 3)},
        }
        results = scanner.scan_all_timeframes(candle_groups)
        assert "5m" in results
        assert "15m" in results
        assert "1h" in results
        for tf in ("5m", "15m", "1h"):
            assert len(results[tf]) == 1
            assert results[tf][0].timeframe == tf

    def test_empty_candle_groups_returns_empty(self):
        scanner = TimeframeScanner(PatternDetector())
        results = scanner.scan_all_timeframes({})
        assert results == {}

    def test_single_timeframe(self):
        scanner = TimeframeScanner(PatternDetector())
        candle_groups = {
            "5m": {"TCS": _make_candle_sequence("TCS", "5m", 5)},
        }
        results = scanner.scan_all_timeframes(candle_groups)
        assert len(results) == 1
        assert "5m" in results

    def test_thread_independence(self):
        """Verify different timeframes execute concurrently, not sequentially."""
        detector = PatternDetector()
        scanner = TimeframeScanner(detector)

        symbols = [f"STOCK_{i}" for i in range(10)]
        candle_groups = {
            "5m": {s: _make_candle_sequence(s, "5m", 25) for s in symbols},
            "15m": {s: _make_candle_sequence(s, "15m", 25) for s in symbols},
            "1h": {s: _make_candle_sequence(s, "1h", 25) for s in symbols},
        }

        start = time.monotonic()
        results = scanner.scan_all_timeframes(candle_groups)
        elapsed = time.monotonic() - start

        # All 3 timeframes should complete
        assert len(results) == 3
        for tf in ("5m", "15m", "1h"):
            assert len(results[tf]) == 10

        # Concurrent execution should complete within the AC target (5s)
        assert elapsed < 5.0

    def test_multiple_symbols_per_timeframe(self):
        scanner = TimeframeScanner(PatternDetector())
        candle_groups = {
            "5m": {
                "RELIANCE": _make_candle_sequence("RELIANCE", "5m", 3),
                "TCS": _make_candle_sequence("TCS", "5m", 3),
            },
            "15m": {
                "INFY": _make_candle_sequence("INFY", "15m", 3),
            },
        }
        results = scanner.scan_all_timeframes(candle_groups)
        assert len(results["5m"]) == 2
        assert len(results["15m"]) == 1


class TestScannerLifecycle:
    def test_start_and_stop(self):
        scanner = TimeframeScanner(PatternDetector())
        scanner.start()
        assert scanner._executor is not None
        scanner.stop()

    def test_stop_completes_within_2_seconds(self):
        scanner = TimeframeScanner(PatternDetector())
        scanner.start()
        start = time.monotonic()
        scanner.stop()
        elapsed = time.monotonic() - start
        assert elapsed < 2.0

    def test_scan_without_start_uses_adhoc_executor(self):
        """Scanner should be usable without explicit start/stop."""
        scanner = TimeframeScanner(PatternDetector())
        candle_groups = {
            "5m": {"RELIANCE": _make_candle_sequence("RELIANCE", "5m", 3)},
        }
        results = scanner.scan_all_timeframes(candle_groups)
        assert "5m" in results
        assert len(results["5m"]) == 1

    def test_scan_after_start_uses_managed_executor(self):
        scanner = TimeframeScanner(PatternDetector())
        scanner.start()
        candle_groups = {
            "5m": {"RELIANCE": _make_candle_sequence("RELIANCE", "5m", 3)},
        }
        results = scanner.scan_all_timeframes(candle_groups)
        assert "5m" in results
        scanner.stop()

    def test_double_stop_is_safe(self):
        scanner = TimeframeScanner(PatternDetector())
        scanner.start()
        scanner.stop()
        scanner.stop()  # Should not raise

    def test_double_start_is_safe(self):
        scanner = TimeframeScanner(PatternDetector())
        scanner.start()
        scanner.start()  # Should not raise, reuses or recreates
        scanner.stop()


# ================================
# Timeframe Priority Dedup Tests
# ================================

class TestTimeframePriority:
    """Tests for 1H > 15M > 5M priority deduplication."""

    def test_1h_overrides_5m_same_symbol(self):
        """1H pattern takes priority over 5M for same symbol."""
        scanner = TimeframeScanner(PatternDetector())
        results = {
            "5m": [ScanResult(
                timeframe="5m", symbol="RELIANCE",
                patterns=(PatternResult(
                    name="Hammer", direction=Direction.LONG, confidence=55,
                    symbol="RELIANCE", timeframe="5m",
                    timestamp=datetime(2026, 3, 8, 10, 0),
                ),),
                scan_duration_ms=1.0,
                timestamp=datetime(2026, 3, 8, 10, 0),
            )],
            "1h": [ScanResult(
                timeframe="1h", symbol="RELIANCE",
                patterns=(PatternResult(
                    name="Morning Star", direction=Direction.LONG, confidence=75,
                    symbol="RELIANCE", timeframe="1h",
                    timestamp=datetime(2026, 3, 8, 10, 0),
                ),),
                scan_duration_ms=1.0,
                timestamp=datetime(2026, 3, 8, 10, 0),
            )],
        }
        prioritized = scanner.prioritize_results(results)
        assert len(prioritized) == 1
        assert prioritized[0].timeframe == "1h"

    def test_different_symbols_both_kept(self):
        """Different symbols on different timeframes are both kept."""
        scanner = TimeframeScanner(PatternDetector())
        results = {
            "5m": [ScanResult(
                timeframe="5m", symbol="RELIANCE",
                patterns=(PatternResult(
                    name="Hammer", direction=Direction.LONG, confidence=55,
                    symbol="RELIANCE", timeframe="5m",
                    timestamp=datetime(2026, 3, 8, 10, 0),
                ),),
                scan_duration_ms=1.0,
                timestamp=datetime(2026, 3, 8, 10, 0),
            )],
            "15m": [ScanResult(
                timeframe="15m", symbol="TCS",
                patterns=(PatternResult(
                    name="Marubozu", direction=Direction.LONG, confidence=60,
                    symbol="TCS", timeframe="15m",
                    timestamp=datetime(2026, 3, 8, 10, 0),
                ),),
                scan_duration_ms=1.0,
                timestamp=datetime(2026, 3, 8, 10, 0),
            )],
        }
        prioritized = scanner.prioritize_results(results)
        assert len(prioritized) == 2
        symbols = {sr.symbol for sr in prioritized}
        assert symbols == {"RELIANCE", "TCS"}

    def test_empty_patterns_skipped(self):
        """ScanResults with no patterns are excluded."""
        scanner = TimeframeScanner(PatternDetector())
        results = {
            "5m": [ScanResult(
                timeframe="5m", symbol="RELIANCE", patterns=(),
                scan_duration_ms=1.0, timestamp=datetime(2026, 3, 8, 10, 0),
            )],
        }
        prioritized = scanner.prioritize_results(results)
        assert len(prioritized) == 0

    def test_15m_overrides_5m(self):
        """15M takes priority over 5M."""
        scanner = TimeframeScanner(PatternDetector())
        p5 = PatternResult(name="Hammer", direction=Direction.LONG, confidence=55,
                           symbol="INFY", timeframe="5m", timestamp=datetime(2026, 3, 8, 10, 0))
        p15 = PatternResult(name="Engulfing", direction=Direction.LONG, confidence=65,
                            symbol="INFY", timeframe="15m", timestamp=datetime(2026, 3, 8, 10, 0))
        results = {
            "5m": [ScanResult(timeframe="5m", symbol="INFY", patterns=(p5,),
                              scan_duration_ms=1.0, timestamp=datetime(2026, 3, 8, 10, 0))],
            "15m": [ScanResult(timeframe="15m", symbol="INFY", patterns=(p15,),
                               scan_duration_ms=1.0, timestamp=datetime(2026, 3, 8, 10, 0))],
        }
        prioritized = scanner.prioritize_results(results)
        assert len(prioritized) == 1
        assert prioritized[0].timeframe == "15m"
