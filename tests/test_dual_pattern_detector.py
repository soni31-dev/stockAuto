"""
Tests for dual candlestick pattern detection (Story 2.2).
"""

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from backend.core.pattern_detector import (
    CandleData,
    Direction,
    PatternDetector,
    PatternResult,
)


def _candle(
    open_: str, high: str, low: str, close: str,
    symbol: str = "RELIANCE", timeframe: str = "15M",
) -> CandleData:
    """Helper to build a CandleData with Decimal prices."""
    return CandleData(
        open=Decimal(open_),
        high=Decimal(high),
        low=Decimal(low),
        close=Decimal(close),
        volume=100000,
        symbol=symbol,
        timeframe=timeframe,
        timestamp=datetime(2026, 3, 8, 10, 0, tzinfo=timezone.utc),
    )


# --- Bullish Engulfing Tests (AC: #1) ---


class TestBullishEngulfingDetection:
    """Tests for Bullish Engulfing pattern detection."""

    def test_textbook_bullish_engulfing_detected(self):
        """Textbook bullish engulfing: green candle fully engulfs prior red candle."""
        # Prior: bearish, open=100, close=90 (body 90-100)
        # Current: bullish, open=88, close=102 (body 88-102, engulfs 90-100)
        prev = _candle("100", "101", "89", "90")
        curr = _candle("88", "103", "87", "102")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Bullish Engulfing" in names

    def test_bullish_engulfing_direction_is_long(self):
        """Bullish Engulfing should signal LONG."""
        prev = _candle("100", "101", "89", "90")
        curr = _candle("88", "103", "87", "102")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        engulfing = next(r for r in results if r.name == "Bullish Engulfing")
        assert engulfing.direction == Direction.LONG

    def test_bullish_engulfing_confidence_is_65(self):
        """Bullish Engulfing confidence should be 65 (+10 over single-candle)."""
        prev = _candle("100", "101", "89", "90")
        curr = _candle("88", "103", "87", "102")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        engulfing = next(r for r in results if r.name == "Bullish Engulfing")
        assert engulfing.confidence == 65
        assert 0 <= engulfing.confidence <= 100

    def test_no_bullish_engulfing_when_prior_is_bullish(self):
        """Prior candle must be bearish for bullish engulfing."""
        # Both candles bullish — no engulfing
        prev = _candle("90", "101", "89", "100")
        curr = _candle("88", "103", "87", "102")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Bullish Engulfing" not in names

    def test_no_bullish_engulfing_when_range_too_small(self):
        """Current range must fully engulf prior range (body+wick per spec)."""
        # Prior: range 89-101, Current: range 90-100 (doesn't engulf prior range)
        prev = _candle("100", "101", "89", "90")
        curr = _candle("91", "100", "90", "99")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Bullish Engulfing" not in names


# --- Bearish Engulfing Tests (AC: #2) ---


class TestBearishEngulfingDetection:
    """Tests for Bearish Engulfing pattern detection."""

    def test_textbook_bearish_engulfing_detected(self):
        """Textbook bearish engulfing: red candle fully engulfs prior green candle."""
        # Prior: bullish, open=90, close=100 (body 90-100)
        # Current: bearish, open=102, close=88 (body 88-102, engulfs 90-100)
        prev = _candle("90", "101", "89", "100")
        curr = _candle("102", "103", "87", "88")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Bearish Engulfing" in names

    def test_bearish_engulfing_direction_is_short(self):
        """Bearish Engulfing should signal SHORT."""
        prev = _candle("90", "101", "89", "100")
        curr = _candle("102", "103", "87", "88")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        engulfing = next(r for r in results if r.name == "Bearish Engulfing")
        assert engulfing.direction == Direction.SHORT

    def test_bearish_engulfing_confidence_is_65(self):
        """Bearish Engulfing confidence should be 65 (+10 over single-candle)."""
        prev = _candle("90", "101", "89", "100")
        curr = _candle("102", "103", "87", "88")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        engulfing = next(r for r in results if r.name == "Bearish Engulfing")
        assert engulfing.confidence == 65

    def test_no_bearish_engulfing_when_prior_is_bearish(self):
        """Prior candle must be bullish for bearish engulfing."""
        # Both candles bearish — no engulfing
        prev = _candle("100", "101", "89", "90")
        curr = _candle("102", "103", "87", "88")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Bearish Engulfing" not in names

    def test_no_bearish_engulfing_when_range_too_small(self):
        """Current range must fully engulf prior range (body+wick per spec)."""
        # Prior: range 89-101, Current: range 90-100 (doesn't engulf prior range)
        prev = _candle("90", "101", "89", "100")
        curr = _candle("99", "100", "90", "91")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Bearish Engulfing" not in names


# --- Piercing Pattern Tests (AC: #3) ---


class TestPiercingPatternDetection:
    """Tests for Piercing Pattern detection."""

    def test_textbook_piercing_pattern_detected(self):
        """Piercing: prior bearish, current opens below prior close, closes >50% into prior body."""
        # Prior: bearish, open=100, close=90 (body=10, midpoint=95)
        # Current: bullish, open=88, close=96 (opens below 90, closes above 95)
        prev = _candle("100", "101", "89", "90")
        curr = _candle("88", "97", "87", "96")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Piercing Pattern" in names

    def test_piercing_pattern_direction_is_long(self):
        """Piercing Pattern should signal LONG."""
        prev = _candle("100", "101", "89", "90")
        curr = _candle("88", "97", "87", "96")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        piercing = next(r for r in results if r.name == "Piercing Pattern")
        assert piercing.direction == Direction.LONG

    def test_piercing_pattern_confidence_is_65(self):
        """Piercing Pattern confidence should be 65."""
        prev = _candle("100", "101", "89", "90")
        curr = _candle("88", "97", "87", "96")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        piercing = next(r for r in results if r.name == "Piercing Pattern")
        assert piercing.confidence == 65

    def test_piercing_at_exactly_50_percent_boundary(self):
        """Current close exactly at 50% of prior body should match."""
        # Prior: bearish, open=100, close=90 (body=10, 50% = 95)
        # Current: opens below 90, closes at exactly 95
        prev = _candle("100", "101", "89", "90")
        curr = _candle("88", "96", "87", "95")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Piercing Pattern" in names

    def test_piercing_rejected_below_50_percent(self):
        """Current close below 50% of prior body should NOT match."""
        # Prior: bearish, open=100, close=90 (50% = 95)
        # Current: opens below 90, closes at 94.9 (just below 50%)
        prev = _candle("100", "101", "89", "90")
        curr = _candle("88", "96", "87", "94.9")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Piercing Pattern" not in names

    def test_no_piercing_when_prior_is_bullish(self):
        """Prior candle must be bearish for Piercing Pattern."""
        prev = _candle("90", "101", "89", "100")
        curr = _candle("88", "97", "87", "96")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Piercing Pattern" not in names

    def test_no_piercing_when_current_opens_above_prior_close(self):
        """Current must open below prior close for Piercing Pattern."""
        # Prior: bearish close=90, Current opens at 91 (above prior close)
        prev = _candle("100", "101", "89", "90")
        curr = _candle("91", "97", "87", "96")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Piercing Pattern" not in names


# --- Dark Cloud Cover Tests (AC: #4) ---


class TestDarkCloudCoverDetection:
    """Tests for Dark Cloud Cover pattern detection."""

    def test_textbook_dark_cloud_cover_detected(self):
        """Dark Cloud: prior bullish, current opens above prior close, closes >50% into prior body."""
        # Prior: bullish, open=90, close=100 (body=10, midpoint=95)
        # Current: bearish, open=102, close=94 (opens above 100, closes below 95)
        prev = _candle("90", "101", "89", "100")
        curr = _candle("102", "103", "93", "94")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Dark Cloud Cover" in names

    def test_dark_cloud_cover_direction_is_short(self):
        """Dark Cloud Cover should signal SHORT."""
        prev = _candle("90", "101", "89", "100")
        curr = _candle("102", "103", "93", "94")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        dark_cloud = next(r for r in results if r.name == "Dark Cloud Cover")
        assert dark_cloud.direction == Direction.SHORT

    def test_dark_cloud_cover_confidence_is_65(self):
        """Dark Cloud Cover confidence should be 65."""
        prev = _candle("90", "101", "89", "100")
        curr = _candle("102", "103", "93", "94")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        dark_cloud = next(r for r in results if r.name == "Dark Cloud Cover")
        assert dark_cloud.confidence == 65

    def test_dark_cloud_at_exactly_50_percent_boundary(self):
        """Current close exactly at 50% of prior body should match."""
        # Prior: bullish, open=90, close=100 (body=10, 50% = 95)
        # Current: opens above 100, closes at exactly 95
        prev = _candle("90", "101", "89", "100")
        curr = _candle("102", "103", "93", "95")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Dark Cloud Cover" in names

    def test_dark_cloud_rejected_above_50_percent(self):
        """Current close above 50% of prior body should NOT match."""
        # Prior: bullish, open=90, close=100 (50% = 95)
        # Current: opens above 100, closes at 95.1 (just above 50%)
        prev = _candle("90", "101", "89", "100")
        curr = _candle("102", "103", "93", "95.1")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Dark Cloud Cover" not in names

    def test_no_dark_cloud_when_prior_is_bearish(self):
        """Prior candle must be bullish for Dark Cloud Cover."""
        prev = _candle("100", "101", "89", "90")
        curr = _candle("102", "103", "93", "94")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Dark Cloud Cover" not in names

    def test_no_dark_cloud_when_current_opens_below_prior_close(self):
        """Current must open above prior close for Dark Cloud Cover."""
        # Prior: bullish close=100, Current opens at 99 (below prior close)
        prev = _candle("90", "101", "89", "100")
        curr = _candle("99", "103", "93", "94")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Dark Cloud Cover" not in names


# --- Multiple Dual Pattern Match Tests ---


class TestMultipleDualPatternMatch:
    """Tests for candle pairs matching multiple dual patterns simultaneously."""

    def test_bullish_engulfing_also_matches_piercing(self):
        """A textbook bullish engulfing also satisfies Piercing Pattern criteria."""
        # Prior: bearish open=100, close=90. Current: bullish open=88, close=102
        # Engulfing: curr_open(88) <= prev_close(90) AND curr_close(102) >= prev_open(100) ✓
        # Piercing: opens below prev_close(90) ✓, closes above midpoint(95) ✓
        prev = _candle("100", "101", "89", "90")
        curr = _candle("88", "103", "87", "102")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert len(results) >= 2
        assert "Bullish Engulfing" in names
        assert "Piercing Pattern" in names

    def test_bearish_engulfing_also_matches_dark_cloud(self):
        """A textbook bearish engulfing also satisfies Dark Cloud Cover criteria."""
        # Prior: bullish open=90, close=100. Current: bearish open=102, close=88
        # Engulfing: curr_open(102) >= prev_close(100) AND curr_close(88) <= prev_open(90) ✓
        # Dark Cloud: opens above prev_close(100) ✓, closes below midpoint(95) ✓
        prev = _candle("90", "101", "89", "100")
        curr = _candle("102", "103", "87", "88")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert len(results) >= 2
        assert "Bearish Engulfing" in names
        assert "Dark Cloud Cover" in names


# --- Doji as Prior Candle Edge Case Tests ---


class TestDojiAsPriorCandle:
    """Tests for doji (body=0) as prior candle producing no dual patterns."""

    def test_doji_prior_no_bullish_engulfing(self):
        """A doji prior candle (open==close) should not match any engulfing pattern."""
        prev = _candle("100", "105", "95", "100")  # doji: open == close
        curr = _candle("88", "103", "87", "102")   # bullish
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Bullish Engulfing" not in names
        assert "Bearish Engulfing" not in names
        assert "Piercing Pattern" not in names
        assert "Dark Cloud Cover" not in names


# --- No Pattern / Empty Result Tests (AC: #6) ---


class TestNoDualPatternDetected:
    """Tests for candle pairs that match no dual patterns."""

    def test_ordinary_candle_pair_returns_empty(self):
        """Two ordinary candles matching no dual pattern return empty list."""
        # Two candles with overlapping but not contained ranges — not inside bar
        prev = _candle("95", "100", "90", "97")
        curr = _candle("96", "101", "91", "98")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        assert isinstance(results, list)
        assert len(results) == 0

    def test_two_bullish_candles_no_engulfing(self):
        """Two bullish candles should NOT produce engulfing patterns."""
        prev = _candle("90", "101", "89", "100")
        curr = _candle("88", "103", "87", "102")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Bullish Engulfing" not in names
        assert "Bearish Engulfing" not in names

    def test_two_bearish_candles_no_engulfing(self):
        """Two bearish candles should NOT produce engulfing patterns."""
        prev = _candle("100", "101", "89", "90")
        curr = _candle("102", "103", "87", "88")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Bullish Engulfing" not in names
        assert "Bearish Engulfing" not in names

    def test_zero_range_candles_returns_empty(self):
        """Zero-range candles should return empty list, not crash."""
        prev = _candle("100", "100", "100", "100")
        curr = _candle("100", "100", "100", "100")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        assert results == []


# --- Engulfing Boundary Tests ---


class TestEngulfingBoundaryConditions:
    """Tests for engulfing boundary conditions."""

    def test_bullish_engulfing_exact_equal_bodies(self):
        """Current body exactly equal to prior body should match (engulfs means >=/<= )."""
        # Prior: bearish body 90-100, Current: bullish body 90-100 (exactly equal)
        prev = _candle("100", "101", "89", "90")
        curr = _candle("90", "101", "89", "100")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Bullish Engulfing" in names

    def test_bullish_engulfing_current_range_smaller_rejected(self):
        """Current range smaller than prior range should NOT match (spec: full range engulf)."""
        # Prior: range 89-101, Current: range 89.5-100.5 (doesn't fully contain prior)
        prev = _candle("100", "101", "89", "90")
        curr = _candle("90.1", "100.5", "89.5", "99.9")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Bullish Engulfing" not in names

    def test_bearish_engulfing_exact_equal_bodies(self):
        """Bearish engulfing with exactly equal bodies should match."""
        # Prior: bullish body 90-100, Current: bearish body 90-100
        prev = _candle("90", "101", "89", "100")
        curr = _candle("100", "101", "89", "90")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Bearish Engulfing" in names


# --- PatternResult Structure Tests (AC: #5) ---


class TestDualPatternResultFields:
    """Tests for PatternResult data structure from dual patterns."""

    def test_pattern_result_has_all_required_fields(self):
        """PatternResult must contain name, direction, confidence, symbol, timeframe, timestamp."""
        prev = _candle("100", "101", "89", "90")
        curr = _candle("88", "103", "87", "102")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        assert len(results) > 0
        result = results[0]
        assert hasattr(result, "name")
        assert hasattr(result, "direction")
        assert hasattr(result, "confidence")
        assert hasattr(result, "symbol")
        assert hasattr(result, "timeframe")
        assert hasattr(result, "timestamp")

    def test_pattern_result_symbol_matches_candle(self):
        """PatternResult symbol should match the input candle's symbol."""
        prev = _candle("100", "101", "89", "90", symbol="INFY")
        curr = _candle("88", "103", "87", "102", symbol="INFY")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        for r in results:
            assert r.symbol == "INFY"

    def test_pattern_result_timeframe_matches_candle(self):
        """PatternResult timeframe should match the input candle's timeframe."""
        prev = _candle("100", "101", "89", "90", timeframe="1H")
        curr = _candle("88", "103", "87", "102", timeframe="1H")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        for r in results:
            assert r.timeframe == "1H"


# --- Performance Tests (AC: #7) ---


class TestDualPatternPerformance:
    """Tests for dual detection performance."""

    def test_detection_completes_quickly(self):
        """detect_dual_patterns should complete in <50ms for a single candle pair."""
        import time

        prev = _candle("100", "101", "89", "90")
        curr = _candle("88", "103", "87", "102")
        detector = PatternDetector()

        start = time.perf_counter()
        for _ in range(100):
            detector.detect_dual_patterns(prev, curr)
        elapsed = time.perf_counter() - start

        avg_ms = (elapsed / 100) * 1000
        assert avg_ms < 50, f"Average detection took {avg_ms:.2f}ms, exceeds 50ms budget"


# --- Thread Safety Tests (AC: #7) ---


class TestDualPatternThreadSafety:
    """Tests for thread-safe dual pattern usage."""

    def test_concurrent_detection_no_errors(self):
        """Multiple threads calling detect_dual_patterns should not raise."""
        from concurrent.futures import ThreadPoolExecutor, as_completed

        detector = PatternDetector()
        pairs = [
            (_candle("100", "101", "89", "90"), _candle("88", "103", "87", "102")),
            (_candle("90", "101", "89", "100"), _candle("102", "103", "87", "88")),
            (_candle("100", "101", "89", "90"), _candle("88", "97", "87", "96")),
            (_candle("90", "101", "89", "100"), _candle("102", "103", "93", "94")),
        ]

        results = []
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = [
                executor.submit(detector.detect_dual_patterns, prev, curr)
                for prev, curr in pairs * 10
            ]
            for future in as_completed(futures):
                results.append(future.result())

        assert len(results) == 40
        for r in results:
            assert isinstance(r, list)
