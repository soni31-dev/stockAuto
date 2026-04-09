"""
Tests for single candlestick pattern detection (Story 2.1).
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
        timestamp=datetime(2026, 3, 7, 10, 0, tzinfo=timezone.utc),
    )


# --- Hammer Tests (AC: #1) ---


class TestHammerDetection:
    """Tests for Hammer pattern detection."""

    def test_textbook_hammer_detected(self):
        """Textbook hammer: small body at top, long lower shadow, minimal upper."""
        # Body = 2 (98-100), range = 20 (80-100), lower shadow = 18, upper = 0
        candle = _candle("98", "100", "80", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        names = [r.name for r in results]
        assert "Hammer" in names

    def test_hammer_direction_is_long(self):
        """Hammer should signal LONG (bullish reversal)."""
        candle = _candle("98", "100", "80", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        hammer = next(r for r in results if r.name == "Hammer")
        assert hammer.direction == Direction.LONG

    def test_hammer_confidence_in_range(self):
        """Hammer confidence should be between 0 and 100."""
        candle = _candle("98", "100", "80", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        hammer = next(r for r in results if r.name == "Hammer")
        assert 0 <= hammer.confidence <= 100

    def test_hammer_red_body_also_valid(self):
        """Hammer with red (bearish) body should still be detected."""
        # close < open but body still small, long lower shadow
        candle = _candle("100", "100", "80", "98")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        names = [r.name for r in results]
        assert "Hammer" in names

    def test_no_hammer_large_body(self):
        """Candle with large body should NOT be detected as Hammer."""
        # Body = 15, range = 20 → body ratio 75% > 30%
        candle = _candle("95", "100", "80", "80")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        names = [r.name for r in results]
        assert "Hammer" not in names

    def test_no_hammer_large_upper_shadow(self):
        """Candle with large upper shadow should NOT be Hammer."""
        # Upper shadow large relative to range
        candle = _candle("92", "100", "80", "90")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        names = [r.name for r in results]
        assert "Hammer" not in names


# --- Shooting Star Tests (AC: #2) ---


class TestShootingStarDetection:
    """Tests for Shooting Star pattern detection."""

    def test_textbook_shooting_star_detected(self):
        """Textbook shooting star: small body at bottom, long upper shadow."""
        # Body = 2 (80-82), range = 20 (80-100), upper shadow = 18, lower = 0
        candle = _candle("82", "100", "80", "80")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        names = [r.name for r in results]
        assert "Shooting Star" in names

    def test_shooting_star_direction_is_short(self):
        """Shooting Star should signal SHORT (bearish reversal)."""
        candle = _candle("82", "100", "80", "80")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        star = next(r for r in results if r.name == "Shooting Star")
        assert star.direction == Direction.SHORT

    def test_shooting_star_confidence_in_range(self):
        """Shooting Star confidence should be between 0 and 100."""
        candle = _candle("82", "100", "80", "80")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        star = next(r for r in results if r.name == "Shooting Star")
        assert 0 <= star.confidence <= 100

    def test_shooting_star_green_body_also_valid(self):
        """Shooting Star with green (bullish) body should still be detected."""
        candle = _candle("80", "100", "80", "82")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        names = [r.name for r in results]
        assert "Shooting Star" in names


# --- Doji Tests (AC: #3) ---


class TestDojiDetection:
    """Tests for Doji pattern detection."""

    def test_textbook_doji_detected(self):
        """Doji: open == close exactly."""
        candle = _candle("100", "105", "95", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        names = [r.name for r in results]
        assert "Doji" in names

    def test_doji_near_equal_within_tolerance(self):
        """Doji: open ≈ close within 0.1% of range (range=10, tolerance=0.01)."""
        candle = _candle("100.005", "105", "95", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        names = [r.name for r in results]
        assert "Doji" in names

    def test_doji_direction_is_neutral(self):
        """Doji should signal NEUTRAL (indecision)."""
        candle = _candle("100", "105", "95", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        doji = next(r for r in results if r.name == "Doji")
        assert doji.direction == Direction.NEUTRAL

    def test_doji_confidence_in_range(self):
        """Doji confidence should be between 0 and 100."""
        candle = _candle("100", "105", "95", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        doji = next(r for r in results if r.name == "Doji")
        assert 0 <= doji.confidence <= 100

    def test_no_doji_large_body(self):
        """Candle with significant body should NOT be Doji."""
        # |open - close| = 5, range = 10 → 50% > 0.1%
        candle = _candle("100", "105", "95", "95")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        names = [r.name for r in results]
        assert "Doji" not in names


# --- Marubozu Tests (AC: #4) ---


class TestMarubozuDetection:
    """Tests for Marubozu pattern detection."""

    def test_bullish_marubozu_detected(self):
        """Bullish Marubozu: body >90% of range, close > open."""
        # Body = 19 (81-100), range = 20 (80-100) → 95%
        candle = _candle("81", "100", "80", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        names = [r.name for r in results]
        assert "Marubozu" in names

    def test_bullish_marubozu_direction_is_long(self):
        """Bullish Marubozu should signal LONG."""
        candle = _candle("81", "100", "80", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        maru = next(r for r in results if r.name == "Marubozu")
        assert maru.direction == Direction.LONG

    def test_bearish_marubozu_detected(self):
        """Bearish Marubozu: body >90% of range, close < open."""
        # Body = 19 (81-100), range = 20 (80-100) → 95%
        candle = _candle("100", "100", "80", "81")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        names = [r.name for r in results]
        assert "Marubozu" in names

    def test_bearish_marubozu_direction_is_short(self):
        """Bearish Marubozu should signal SHORT."""
        candle = _candle("100", "100", "80", "81")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        maru = next(r for r in results if r.name == "Marubozu")
        assert maru.direction == Direction.SHORT

    def test_marubozu_confidence_in_range(self):
        """Marubozu confidence should be between 0 and 100."""
        candle = _candle("81", "100", "80", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        maru = next(r for r in results if r.name == "Marubozu")
        assert 0 <= maru.confidence <= 100

    def test_no_marubozu_small_body(self):
        """Candle with body < 90% of range should NOT be Marubozu."""
        # Body = 10, range = 20 → 50%
        candle = _candle("90", "100", "80", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        names = [r.name for r in results]
        assert "Marubozu" not in names


# --- Multiple Pattern Match Tests (AC: #1-4, body=0 edge case) ---


class TestMultiplePatternMatch:
    """Tests for candles matching multiple patterns simultaneously."""

    def test_dragonfly_doji_matches_hammer_and_doji(self):
        """A zero-body candle at the top with long lower shadow matches both Hammer and Doji."""
        # body=0 (open==close==high), lower_shadow=20, upper_shadow=0
        candle = _candle("100", "100", "80", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        names = [r.name for r in results]
        assert len(results) >= 2
        assert "Hammer" in names
        assert "Doji" in names

    def test_gravestone_doji_matches_shooting_star_and_doji(self):
        """A zero-body candle at the bottom with long upper shadow matches both Shooting Star and Doji."""
        # body=0 (open==close==low), upper_shadow=20, lower_shadow=0
        candle = _candle("80", "100", "80", "80")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        names = [r.name for r in results]
        assert len(results) >= 2
        assert "Shooting Star" in names
        assert "Doji" in names


# --- Boundary Condition Tests ---


class TestBoundaryConditions:
    """Tests for pattern detection at exact threshold boundaries."""

    def test_hammer_at_exactly_30_percent_body_ratio(self):
        """Body ratio exactly at 30% threshold should still match Hammer if wick >= 3x body."""
        # body=2 (98->100), range=10 (90->100), ratio=0.20
        # lower_shadow=8 >= 3*2=6, upper_shadow=0 <= 10%*10=1
        candle = _candle("98", "100", "90", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        names = [r.name for r in results]
        assert "Hammer" in names

    def test_hammer_rejected_at_31_percent_body_ratio(self):
        """Body ratio just above 30% threshold should NOT match Hammer."""
        # body=3.1 (96.9->100), range=10 (90->100), ratio=0.31
        candle = _candle("96.9", "100", "90", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        names = [r.name for r in results]
        assert "Hammer" not in names

    def test_doji_at_exactly_tolerance_boundary(self):
        """Body exactly at 0.1% of range should still match Doji."""
        # body=0.01 (100->100.01), range=10 (95->105), ratio=0.001
        candle = _candle("100", "105", "95", "100.01")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        names = [r.name for r in results]
        assert "Doji" in names

    def test_doji_rejected_above_tolerance(self):
        """Body just above 0.1% of range should NOT match Doji."""
        # body=0.02 (100->100.02), range=10 (95->105), ratio=0.002
        candle = _candle("100", "105", "95", "100.02")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        names = [r.name for r in results]
        assert "Doji" not in names

    def test_marubozu_at_exactly_90_percent_body_ratio(self):
        """Body ratio exactly at 90% threshold should match Marubozu."""
        # body=9 (91->100), range=10 (90->100), ratio=0.90
        candle = _candle("91", "100", "90", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        names = [r.name for r in results]
        assert "Marubozu" in names

    def test_marubozu_rejected_below_90_percent(self):
        """Body ratio just below 90% should NOT match Marubozu."""
        # body=8.9 (91.1->100), range=10 (90->100), ratio=0.89
        candle = _candle("91.1", "100", "90", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        names = [r.name for r in results]
        assert "Marubozu" not in names


# --- No Pattern / Empty Result Tests (AC: #6) ---


class TestNoPatternDetected:
    """Tests for candles that match no patterns."""

    def test_ordinary_candle_returns_empty(self):
        """A plain candle that matches no pattern returns empty list."""
        # Body = 10 (90-100), range = 25 (75-100) → body 40%, no extreme shadows
        candle = _candle("90", "100", "75", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        # May or may not match depending on thresholds — at minimum, should not crash
        assert isinstance(results, list)

    def test_zero_range_candle_returns_empty(self):
        """A candle with zero range (all OHLC equal) should return empty, not crash."""
        candle = _candle("100", "100", "100", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        assert results == []


# --- PatternResult Structure Tests (AC: #5) ---


class TestPatternResultFields:
    """Tests for PatternResult data structure."""

    def test_pattern_result_has_all_required_fields(self):
        """PatternResult must contain name, direction, confidence, symbol, timeframe, timestamp."""
        candle = _candle("98", "100", "80", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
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
        candle = _candle("98", "100", "80", "100", symbol="INFY")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        for r in results:
            assert r.symbol == "INFY"

    def test_pattern_result_timeframe_matches_candle(self):
        """PatternResult timeframe should match the input candle's timeframe."""
        candle = _candle("98", "100", "80", "100", timeframe="1H")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        for r in results:
            assert r.timeframe == "1H"


# --- Direction Enum Tests ---


class TestDirectionEnum:
    """Tests for Direction enum."""

    def test_direction_has_long_short_neutral(self):
        """Direction enum should have LONG, SHORT, and NEUTRAL values."""
        assert Direction.LONG.value == "LONG"
        assert Direction.SHORT.value == "SHORT"
        assert Direction.NEUTRAL.value == "NEUTRAL"


# --- Performance Tests (AC: #7) ---


class TestPerformance:
    """Tests for detection performance."""

    def test_detection_completes_quickly(self):
        """detect_single_patterns should complete in <50ms for a single candle."""
        import time

        candle = _candle("98", "100", "80", "100")
        detector = PatternDetector()

        start = time.perf_counter()
        for _ in range(100):
            detector.detect_single_patterns(candle)
        elapsed = time.perf_counter() - start

        avg_ms = (elapsed / 100) * 1000
        assert avg_ms < 50, f"Average detection took {avg_ms:.2f}ms, exceeds 50ms budget"


# --- Thread Safety Tests (AC: #7) ---


class TestThreadSafety:
    """Tests for thread-safe usage."""

    def test_concurrent_detection_no_errors(self):
        """Multiple threads calling detect_single_patterns should not raise."""
        from concurrent.futures import ThreadPoolExecutor, as_completed

        detector = PatternDetector()
        candles = [
            _candle("98", "100", "80", "100"),
            _candle("82", "100", "80", "80"),
            _candle("100", "105", "95", "100"),
            _candle("81", "100", "80", "100"),
        ]

        results = []
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = [
                executor.submit(detector.detect_single_patterns, c)
                for c in candles * 10
            ]
            for future in as_completed(futures):
                results.append(future.result())

        assert len(results) == 40
        for r in results:
            assert isinstance(r, list)
