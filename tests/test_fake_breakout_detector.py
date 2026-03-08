"""Tests for fake breakout reversal detection.

Validates:
- Same-candle fake breakout above resistance → SHORT (AC #1)
- Same-candle fake breakout below support → LONG (AC #2)
- Next-candle fake breakout above resistance → SHORT (AC #3)
- Next-candle fake breakout below support → LONG (AC #4)
- Result fields and confidence score (AC #5)
- No false positives (AC #6)
- Performance and thread safety (AC #7)
"""

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal

from backend.core.pattern_detector import (
    CandleData,
    ChartPatternResult,
    Direction,
    PatternDetector,
    FAKE_BREAKOUT_CONFIDENCE,
)


def _make_candle(
    open_: str,
    high: str,
    low: str,
    close: str,
    symbol: str = "RELIANCE",
    timeframe: str = "5m",
    volume: int = 1000,
    ts: datetime | None = None,
) -> CandleData:
    return CandleData(
        open=Decimal(open_),
        high=Decimal(high),
        low=Decimal(low),
        close=Decimal(close),
        volume=volume,
        symbol=symbol,
        timeframe=timeframe,
        timestamp=ts or datetime(2026, 3, 8, 10, 0),
    )


class TestSameCandleFakeBreakoutResistance:
    """AC #1: Wick breaks above resistance but close is below."""

    def test_short_signal_on_wick_above_resistance(self):
        detector = PatternDetector()
        # Candle wicks above 200 but closes at 199
        curr = _make_candle("198.00", "201.00", "197.00", "199.00")
        prev = _make_candle("197.00", "198.50", "196.00", "198.00")

        results = detector.detect_fake_breakouts(
            prev_candle=prev,
            curr_candle=curr,
            support_levels=[],
            resistance_levels=[Decimal("200.00")],
        )

        assert len(results) >= 1
        fb = results[0]
        assert fb.direction == Direction.SHORT
        assert fb.name == "Fake Breakout"

    def test_result_includes_broken_level_and_close(self):
        detector = PatternDetector()
        curr = _make_candle("198.00", "201.00", "197.00", "199.00")
        prev = _make_candle("197.00", "198.50", "196.00", "198.00")

        results = detector.detect_fake_breakouts(
            prev_candle=prev,
            curr_candle=curr,
            support_levels=[],
            resistance_levels=[Decimal("200.00")],
        )

        fb = results[0]
        assert fb.resistance_level == Decimal("200.00")
        assert fb.support_level == Decimal("199.00")


class TestSameCandleFakeBreakoutSupport:
    """AC #2: Wick breaks below support but close is above."""

    def test_long_signal_on_wick_below_support(self):
        detector = PatternDetector()
        # Candle wicks below 100 but closes at 101
        curr = _make_candle("102.00", "103.00", "99.00", "101.00")
        prev = _make_candle("101.00", "103.00", "100.50", "102.00")

        results = detector.detect_fake_breakouts(
            prev_candle=prev,
            curr_candle=curr,
            support_levels=[Decimal("100.00")],
            resistance_levels=[],
        )

        assert len(results) >= 1
        fb = results[0]
        assert fb.direction == Direction.LONG
        assert fb.name == "Fake Breakout"

    def test_result_includes_support_and_close(self):
        detector = PatternDetector()
        curr = _make_candle("102.00", "103.00", "99.00", "101.00")
        prev = _make_candle("101.00", "103.00", "100.50", "102.00")

        results = detector.detect_fake_breakouts(
            prev_candle=prev,
            curr_candle=curr,
            support_levels=[Decimal("100.00")],
            resistance_levels=[],
        )

        fb = results[0]
        assert fb.support_level == Decimal("100.00")
        assert fb.resistance_level == Decimal("101.00")


class TestNextCandleFakeBreakoutResistance:
    """AC #3: First closes beyond resistance, second closes back below."""

    def test_short_signal_on_next_candle_reversal(self):
        detector = PatternDetector()
        # prev closes above resistance at 200, curr closes back below
        prev = _make_candle("198.00", "201.50", "197.00", "201.00")
        curr = _make_candle("200.50", "201.00", "198.00", "199.00")

        results = detector.detect_fake_breakouts(
            prev_candle=prev,
            curr_candle=curr,
            support_levels=[],
            resistance_levels=[Decimal("200.00")],
        )

        assert len(results) >= 1
        fb = [r for r in results if r.direction == Direction.SHORT]
        assert len(fb) >= 1


class TestNextCandleFakeBreakoutSupport:
    """AC #4: First closes beyond support, second closes back above."""

    def test_long_signal_on_next_candle_reversal(self):
        detector = PatternDetector()
        # prev closes below support at 100, curr closes back above
        prev = _make_candle("101.00", "102.00", "98.50", "99.00")
        curr = _make_candle("99.50", "101.50", "99.00", "101.00")

        results = detector.detect_fake_breakouts(
            prev_candle=prev,
            curr_candle=curr,
            support_levels=[Decimal("100.00")],
            resistance_levels=[],
        )

        assert len(results) >= 1
        fb = [r for r in results if r.direction == Direction.LONG]
        assert len(fb) >= 1


class TestFakeBreakoutNoDetection:
    """AC #6: No false positives."""

    def test_legitimate_breakout_no_detection(self):
        """Candle breaks and stays beyond — not a fake breakout."""
        detector = PatternDetector()
        # Candle breaks above 200 and closes above 200 — legitimate
        curr = _make_candle("199.00", "202.00", "198.50", "201.50")
        prev = _make_candle("197.00", "199.50", "196.00", "199.00")

        results = detector.detect_fake_breakouts(
            prev_candle=prev,
            curr_candle=curr,
            support_levels=[],
            resistance_levels=[Decimal("200.00")],
        )

        assert len(results) == 0

    def test_no_level_broken_no_detection(self):
        """Candle doesn't break any level."""
        detector = PatternDetector()
        curr = _make_candle("195.00", "197.00", "194.00", "196.00")
        prev = _make_candle("194.00", "196.00", "193.00", "195.00")

        results = detector.detect_fake_breakouts(
            prev_candle=prev,
            curr_candle=curr,
            support_levels=[Decimal("190.00")],
            resistance_levels=[Decimal("200.00")],
        )

        assert len(results) == 0

    def test_empty_sr_levels_no_crash(self):
        """Empty S/R lists should return empty list, not crash."""
        detector = PatternDetector()
        curr = _make_candle("100.00", "101.00", "99.00", "100.50")
        prev = _make_candle("99.00", "100.50", "98.00", "100.00")

        results = detector.detect_fake_breakouts(
            prev_candle=prev,
            curr_candle=curr,
            support_levels=[],
            resistance_levels=[],
        )

        assert results == []

    def test_next_candle_legitimate_breakout(self):
        """prev closes above resistance, curr also closes above — legitimate."""
        detector = PatternDetector()
        prev = _make_candle("198.00", "201.50", "197.00", "201.00")
        curr = _make_candle("200.50", "202.00", "200.00", "201.50")

        results = detector.detect_fake_breakouts(
            prev_candle=prev,
            curr_candle=curr,
            support_levels=[],
            resistance_levels=[Decimal("200.00")],
        )

        # No next-candle fake breakout (curr still above resistance)
        # May detect same-candle fake breakout if wick was involved — filter for next-candle only
        # Actually curr.high=202 > 200 and curr.close=201.5 > 200 — no same-candle either
        assert len(results) == 0


class TestFakeBreakoutMultipleLevels:
    """Multiple levels broken simultaneously → multiple results."""

    def test_multiple_resistance_levels(self):
        detector = PatternDetector()
        # Wick reaches 205, breaks both 200 and 203, closes at 199
        curr = _make_candle("198.00", "205.00", "197.00", "199.00")
        prev = _make_candle("197.00", "198.50", "196.00", "198.00")

        results = detector.detect_fake_breakouts(
            prev_candle=prev,
            curr_candle=curr,
            support_levels=[],
            resistance_levels=[Decimal("200.00"), Decimal("203.00")],
        )

        assert len(results) == 2
        assert all(r.direction == Direction.SHORT for r in results)

    def test_multiple_support_levels(self):
        detector = PatternDetector()
        # Wick reaches 95, breaks both 100 and 97, closes at 101
        curr = _make_candle("102.00", "103.00", "95.00", "101.00")
        prev = _make_candle("101.00", "103.00", "100.50", "102.00")

        results = detector.detect_fake_breakouts(
            prev_candle=prev,
            curr_candle=curr,
            support_levels=[Decimal("100.00"), Decimal("97.00")],
            resistance_levels=[],
        )

        assert len(results) == 2
        assert all(r.direction == Direction.LONG for r in results)


class TestFakeBreakoutConfidence:
    """AC #5: Confidence score is 85."""

    def test_confidence_is_85(self):
        detector = PatternDetector()
        curr = _make_candle("198.00", "201.00", "197.00", "199.00")
        prev = _make_candle("197.00", "198.50", "196.00", "198.00")

        results = detector.detect_fake_breakouts(
            prev_candle=prev,
            curr_candle=curr,
            support_levels=[],
            resistance_levels=[Decimal("200.00")],
        )

        assert results[0].confidence == 85
        assert results[0].confidence == FAKE_BREAKOUT_CONFIDENCE


class TestFakeBreakoutResultFields:
    """AC #5: All ChartPatternResult fields present."""

    def test_all_fields_present(self):
        detector = PatternDetector()
        ts = datetime(2026, 3, 8, 10, 15)
        curr = _make_candle("198.00", "201.00", "197.00", "199.00",
                           symbol="INFY", timeframe="15m", ts=ts)
        prev = _make_candle("197.00", "198.50", "196.00", "198.00",
                           symbol="INFY", timeframe="15m")

        results = detector.detect_fake_breakouts(
            prev_candle=prev,
            curr_candle=curr,
            support_levels=[],
            resistance_levels=[Decimal("200.00")],
        )

        fb = results[0]
        assert isinstance(fb, ChartPatternResult)
        assert fb.name == "Fake Breakout"
        assert fb.direction == Direction.SHORT
        assert fb.confidence == 85
        assert fb.symbol == "INFY"
        assert fb.timeframe == "15m"
        assert fb.timestamp == ts
        assert fb.resistance_level == Decimal("200.00")
        assert fb.support_level == Decimal("199.00")

    def test_symbol_timeframe_propagated(self):
        detector = PatternDetector()
        curr = _make_candle("102.00", "103.00", "99.00", "101.00",
                           symbol="TCS", timeframe="1h")
        prev = _make_candle("101.00", "103.00", "100.50", "102.00",
                           symbol="TCS", timeframe="1h")

        results = detector.detect_fake_breakouts(
            prev_candle=prev,
            curr_candle=curr,
            support_levels=[Decimal("100.00")],
            resistance_levels=[],
        )

        assert len(results) >= 1
        assert results[0].symbol == "TCS"
        assert results[0].timeframe == "1h"


class TestFakeBreakoutPerformance:
    """AC #7: <10ms per call."""

    def test_under_10ms(self):
        detector = PatternDetector()
        curr = _make_candle("198.00", "201.00", "197.00", "199.00")
        prev = _make_candle("197.00", "198.50", "196.00", "198.00")
        levels = [Decimal(str(190 + i)) for i in range(20)]

        start = time.perf_counter()
        for _ in range(100):
            detector.detect_fake_breakouts(
                prev_candle=prev,
                curr_candle=curr,
                support_levels=levels,
                resistance_levels=levels,
            )
        elapsed_ms = (time.perf_counter() - start) * 1000 / 100

        assert elapsed_ms < 10, f"Average {elapsed_ms:.2f}ms per call exceeds 10ms"


class TestFakeBreakoutThreadSafety:
    """AC #7: Thread-safe for multi-timeframe scanning."""

    def test_concurrent_detection(self):
        detector = PatternDetector()

        def run_detection(symbol: str) -> list[ChartPatternResult]:
            curr = _make_candle("198.00", "201.00", "197.00", "199.00", symbol=symbol)
            prev = _make_candle("197.00", "198.50", "196.00", "198.00", symbol=symbol)
            return detector.detect_fake_breakouts(
                prev_candle=prev,
                curr_candle=curr,
                support_levels=[],
                resistance_levels=[Decimal("200.00")],
            )

        symbols = [f"STOCK{i}" for i in range(10)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(run_detection, s) for s in symbols]
            results = [f.result() for f in futures]

        assert len(results) == 10
        for i, res in enumerate(results):
            assert len(res) == 1
            assert res[0].symbol == f"STOCK{i}"
            assert res[0].confidence == 85
