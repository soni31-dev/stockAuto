"""
Tests for chart pattern detection (Story 2.4).

Covers Double Top, Double Bottom, Head & Shoulders, Triangle Breakout
detection from 20-50 historical candles with support/resistance levels.
"""

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from decimal import Decimal

from backend.core.pattern_detector import (
    CandleData,
    ChartPatternResult,
    Direction,
    PatternDetector,
    DOUBLE_TOP_CONFIDENCE,
    DOUBLE_BOTTOM_CONFIDENCE,
    HEAD_AND_SHOULDERS_CONFIDENCE,
    TRIANGLE_BREAKOUT_CONFIDENCE,
    MIN_CHART_PATTERN_CANDLES,
    MAX_CHART_PATTERN_CANDLES,
)


def _candle(
    open_: str, high: str, low: str, close: str,
    symbol: str = "RELIANCE", timeframe: str = "15M",
    ts: datetime | None = None,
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
        timestamp=ts or datetime(2026, 3, 8, 10, 0, tzinfo=timezone.utc),
    )


def _make_flat_candles(n: int, price: str = "100", symbol: str = "RELIANCE", timeframe: str = "15M") -> list[CandleData]:
    """Generate n flat/random candles with small variation around a base price."""
    candles = []
    base = Decimal(price)
    for i in range(n):
        # Small random-ish variation using index
        offset = Decimal(str(i % 5 - 2)) * Decimal("0.1")
        o = base + offset
        c = base + offset + Decimal("0.05")
        h = max(o, c) + Decimal("0.2")
        lo = min(o, c) - Decimal("0.2")
        candles.append(_candle(str(o), str(h), str(lo), str(c), symbol, timeframe))
    return candles


def _make_double_top_candles() -> list[CandleData]:
    """Generate 25 candles forming a textbook Double Top pattern.

    Price rises to peak1 (~110), falls to valley (~100), rises to peak2 (~110), then declines.
    Swing window = 5, so peaks need 5 candles on each side that are lower.
    """
    prices_high = [
        # 0-5: gradual rise
        100, 102, 104, 106, 108, 109,
        # 6: first peak
        110,
        # 7-11: decline to valley
        108, 106, 104, 102, 100,
        # 12: valley low
        99,
        # 13-17: rise again
        100, 102, 104, 106, 108,
        # 18: second peak (similar to first)
        110.2,
        # 19-24: decline
        108, 106, 104, 102, 100, 98,
    ]
    candles = []
    for i, h in enumerate(prices_high):
        h_d = Decimal(str(h))
        # Create candles with high at the specified level
        o = h_d - Decimal("1")
        c = h_d - Decimal("0.5")
        lo = h_d - Decimal("2")
        candles.append(_candle(str(o), str(h_d), str(lo), str(c)))
    return candles


def _make_double_bottom_candles() -> list[CandleData]:
    """Generate 25 candles forming a textbook Double Bottom pattern.

    Price falls to trough1 (~90), rises to peak (~100), falls to trough2 (~90), then rises.
    """
    prices_low = [
        # 0-5: gradual decline
        100, 98, 96, 94, 92, 91,
        # 6: first trough
        90,
        # 7-11: rise to peak
        92, 94, 96, 98, 100,
        # 12: peak high
        101,
        # 13-17: decline again
        100, 98, 96, 94, 92,
        # 18: second trough (similar to first)
        89.8,
        # 19-24: rise
        92, 94, 96, 98, 100, 102,
    ]
    candles = []
    for i, lo in enumerate(prices_low):
        lo_d = Decimal(str(lo))
        # Create candles with low at the specified level
        o = lo_d + Decimal("0.5")
        c = lo_d + Decimal("1")
        h = lo_d + Decimal("2")
        candles.append(_candle(str(o), str(h), str(lo_d), str(c)))
    return candles


def _make_head_and_shoulders_candles() -> list[CandleData]:
    """Generate 40 candles forming a textbook Head & Shoulders pattern.

    Left shoulder peak ~108 at index 7, head peak ~115 at index 17,
    right shoulder peak ~108.5 at index 27. Neckline troughs at ~98.
    Swing window=5 requires 5 candles lower on each side of each peak.
    """
    prices_high = [
        # 0-4: gradual rise (below left shoulder)
        100, 101, 102, 103, 104,
        # 5-6: rise to left shoulder
        106, 107,
        # 7: left shoulder peak (swing high — 5 lower on each side)
        109,
        # 8-12: decline to neckline (all < 109)
        107, 105, 103, 101, 99,
        # 13: first neckline trough
        97,
        # 14-16: rise to head
        101, 107, 112,
        # 17: head peak (highest — swing high)
        116,
        # 18-22: decline to neckline (all < 116)
        112, 107, 103, 100, 98,
        # 23: second neckline trough
        97,
        # 24-26: rise to right shoulder
        101, 105, 107,
        # 27: right shoulder peak (~109 similar to left shoulder)
        109.5,
        # 28-34: decline (all < 109.5, gives 5+ candles after)
        107, 105, 103, 101, 99, 97, 95,
        # 35-39: continued decline
        94, 93, 92, 91, 90,
    ]
    candles = []
    for i, h in enumerate(prices_high):
        h_d = Decimal(str(h))
        o = h_d - Decimal("1")
        c = h_d - Decimal("0.5")
        lo = h_d - Decimal("2")
        candles.append(_candle(str(o), str(h_d), str(lo), str(c)))
    return candles


def _make_triangle_breakout_up_candles() -> list[CandleData]:
    """Generate 25 candles forming a Triangle with upward breakout.

    Lower highs and higher lows converging, then close above upper trendline.
    """
    candles = []
    for i in range(24):
        # Upper trendline: starts at 110, decreases by 0.4 per candle
        upper = Decimal("110") - Decimal(str(i)) * Decimal("0.4")
        # Lower trendline: starts at 90, increases by 0.4 per candle
        lower = Decimal("90") + Decimal(str(i)) * Decimal("0.4")

        # Create swing points by alternating highs and lows
        if i % 6 == 2:  # swing high touches upper trendline
            h = upper
            lo = upper - Decimal("3")
            o = upper - Decimal("1.5")
            c = upper - Decimal("1")
        elif i % 6 == 5:  # swing low touches lower trendline
            lo = lower
            h = lower + Decimal("3")
            o = lower + Decimal("1")
            c = lower + Decimal("1.5")
        else:
            mid = (upper + lower) / 2
            o = mid - Decimal("0.5")
            c = mid + Decimal("0.5")
            h = mid + Decimal("1.5")
            lo = mid - Decimal("1.5")
        candles.append(_candle(str(o), str(h), str(lo), str(c)))

    # Candle 24: breakout above upper trendline
    upper_at_24 = Decimal("110") - Decimal("24") * Decimal("0.4")  # = 100.4
    candles.append(_candle(str(upper_at_24), str(upper_at_24 + Decimal("3")),
                           str(upper_at_24 - Decimal("1")), str(upper_at_24 + Decimal("2"))))
    return candles


def _make_triangle_breakout_down_candles() -> list[CandleData]:
    """Generate 25 candles forming a Triangle with downward breakout.

    Lower highs and higher lows converging, then close below lower trendline.
    """
    candles = []
    for i in range(24):
        upper = Decimal("110") - Decimal(str(i)) * Decimal("0.4")
        lower = Decimal("90") + Decimal(str(i)) * Decimal("0.4")

        if i % 6 == 2:
            h = upper
            lo = upper - Decimal("3")
            o = upper - Decimal("1.5")
            c = upper - Decimal("1")
        elif i % 6 == 5:
            lo = lower
            h = lower + Decimal("3")
            o = lower + Decimal("1")
            c = lower + Decimal("1.5")
        else:
            mid = (upper + lower) / 2
            o = mid - Decimal("0.5")
            c = mid + Decimal("0.5")
            h = mid + Decimal("1.5")
            lo = mid - Decimal("1.5")
        candles.append(_candle(str(o), str(h), str(lo), str(c)))

    # Candle 24: breakout below lower trendline
    lower_at_24 = Decimal("90") + Decimal("24") * Decimal("0.4")  # = 99.6
    candles.append(_candle(str(lower_at_24), str(lower_at_24 + Decimal("1")),
                           str(lower_at_24 - Decimal("3")), str(lower_at_24 - Decimal("2"))))
    return candles


# --- Double Top Tests (AC: #1) ---


class TestDoubleTopDetection:
    """Tests for Double Top pattern detection."""

    def test_textbook_double_top_detected(self):
        """Textbook Double Top: two peaks at similar price with valley between."""
        detector = PatternDetector()
        candles = _make_double_top_candles()
        results = detector.detect_chart_patterns(candles)

        double_tops = [r for r in results if r.name == "Double Top"]
        assert len(double_tops) >= 1
        dt = double_tops[0]
        assert dt.direction == Direction.SHORT
        assert isinstance(dt.support_level, Decimal)
        assert isinstance(dt.resistance_level, Decimal)
        assert dt.support_level < dt.resistance_level

    def test_double_top_has_correct_sr_levels(self):
        """Double Top S/R: support = neckline (valley low), resistance = avg of peaks."""
        detector = PatternDetector()
        candles = _make_double_top_candles()
        results = detector.detect_chart_patterns(candles)

        double_tops = [r for r in results if r.name == "Double Top"]
        assert len(double_tops) >= 1
        dt = double_tops[0]
        # Resistance should be near 110 (avg of peaks)
        assert dt.resistance_level >= Decimal("109")
        assert dt.resistance_level <= Decimal("111")
        # Support (neckline valley low) should be near 97 (valley high=99, low=99-2=97)
        assert dt.support_level >= Decimal("96")
        assert dt.support_level <= Decimal("98")

    def test_double_top_peaks_too_different_rejected(self):
        """Double Top rejected when peaks differ by more than tolerance."""
        detector = PatternDetector()
        candles = _make_double_top_candles()
        # Modify second peak to be significantly different (>1.5% away from first)
        # First peak is at index 6 (high=110), set second peak much lower
        modified = list(candles)
        modified[18] = _candle("95", "96", "93", "95.5")  # ~96 vs 110 — way too different
        results = detector.detect_chart_patterns(modified)
        double_tops = [r for r in results if r.name == "Double Top"]
        assert len(double_tops) == 0


# --- Double Bottom Tests (AC: #2) ---


class TestDoubleBottomDetection:
    """Tests for Double Bottom pattern detection."""

    def test_textbook_double_bottom_detected(self):
        """Textbook Double Bottom: two troughs at similar price with peak between."""
        detector = PatternDetector()
        candles = _make_double_bottom_candles()
        results = detector.detect_chart_patterns(candles)

        double_bottoms = [r for r in results if r.name == "Double Bottom"]
        assert len(double_bottoms) >= 1
        db = double_bottoms[0]
        assert db.direction == Direction.LONG
        assert isinstance(db.support_level, Decimal)
        assert isinstance(db.resistance_level, Decimal)
        assert db.support_level < db.resistance_level

    def test_double_bottom_has_correct_sr_levels(self):
        """Double Bottom S/R: support = avg of troughs, resistance = neckline (peak high)."""
        detector = PatternDetector()
        candles = _make_double_bottom_candles()
        results = detector.detect_chart_patterns(candles)

        double_bottoms = [r for r in results if r.name == "Double Bottom"]
        assert len(double_bottoms) >= 1
        db = double_bottoms[0]
        # Support should be near 90 (avg of troughs)
        assert db.support_level >= Decimal("89")
        assert db.support_level <= Decimal("91")

    def test_double_bottom_troughs_too_different_rejected(self):
        """Double Bottom rejected when troughs differ by more than tolerance."""
        detector = PatternDetector()
        candles = _make_double_bottom_candles()
        modified = list(candles)
        # Modify second trough to be significantly different
        modified[18] = _candle("104", "106", "104", "105")  # ~104 vs 90 — too different
        results = detector.detect_chart_patterns(modified)
        double_bottoms = [r for r in results if r.name == "Double Bottom"]
        assert len(double_bottoms) == 0


# --- Head & Shoulders Tests (AC: #3) ---


class TestHeadAndShouldersDetection:
    """Tests for Head & Shoulders pattern detection."""

    def test_textbook_head_and_shoulders_detected(self):
        """Textbook H&S: left shoulder, higher head, right shoulder at similar height."""
        detector = PatternDetector()
        candles = _make_head_and_shoulders_candles()
        results = detector.detect_chart_patterns(candles)

        hs_patterns = [r for r in results if r.name == "Head & Shoulders"]
        assert len(hs_patterns) >= 1
        hs = hs_patterns[0]
        assert hs.direction == Direction.SHORT
        assert isinstance(hs.support_level, Decimal)
        assert isinstance(hs.resistance_level, Decimal)

    def test_head_and_shoulders_has_correct_sr_levels(self):
        """H&S S/R: support = neckline avg, resistance = head high."""
        detector = PatternDetector()
        candles = _make_head_and_shoulders_candles()
        results = detector.detect_chart_patterns(candles)

        hs_patterns = [r for r in results if r.name == "Head & Shoulders"]
        assert len(hs_patterns) >= 1
        hs = hs_patterns[0]
        # Resistance should be near 116 (head high)
        assert hs.resistance_level >= Decimal("115")
        assert hs.resistance_level <= Decimal("117")
        # Support (neckline avg) should be near 95 (trough highs ~97, lows = 97-2 = 95)
        assert hs.support_level >= Decimal("93")
        assert hs.support_level <= Decimal("97")

    def test_head_and_shoulders_shoulders_too_different_rejected(self):
        """H&S rejected when shoulders differ by more than tolerance."""
        detector = PatternDetector()
        candles = _make_head_and_shoulders_candles()
        modified = list(candles)
        # Make right shoulder much higher than left (>2% difference)
        # Left shoulder at index 7 is 109, set right shoulder at index 27 to 120
        modified[27] = _candle("118", "120", "116", "119")  # 120 vs 109 — too different
        results = detector.detect_chart_patterns(modified)
        hs_patterns = [r for r in results if r.name == "Head & Shoulders"]
        assert len(hs_patterns) == 0

    def test_head_and_shoulders_shoulder_higher_than_head_rejected(self):
        """H&S rejected when a shoulder is higher than the head."""
        detector = PatternDetector()
        candles = _make_head_and_shoulders_candles()
        modified = list(candles)
        # Make head at index 17 lower than shoulders (109)
        modified[17] = _candle("104", "105", "102", "104.5")  # head at 105 < shoulders at 109
        results = detector.detect_chart_patterns(modified)
        hs_patterns = [r for r in results if r.name == "Head & Shoulders"]
        assert len(hs_patterns) == 0


# --- Triangle Breakout Tests (AC: #4) ---


class TestTriangleBreakoutDetection:
    """Tests for Triangle Breakout pattern detection."""

    def test_textbook_triangle_breakout_upward(self):
        """Triangle with upward breakout detected as LONG."""
        detector = PatternDetector()
        candles = _make_triangle_breakout_up_candles()
        results = detector.detect_chart_patterns(candles)

        triangles = [r for r in results if r.name == "Triangle Breakout"]
        assert len(triangles) >= 1
        tri = triangles[0]
        assert tri.direction == Direction.LONG
        assert isinstance(tri.support_level, Decimal)
        assert isinstance(tri.resistance_level, Decimal)

    def test_textbook_triangle_breakout_downward(self):
        """Triangle with downward breakout detected as SHORT."""
        detector = PatternDetector()
        candles = _make_triangle_breakout_down_candles()
        results = detector.detect_chart_patterns(candles)

        triangles = [r for r in results if r.name == "Triangle Breakout"]
        assert len(triangles) >= 1
        tri = triangles[0]
        assert tri.direction == Direction.SHORT

    def test_triangle_without_breakout_rejected(self):
        """Triangle without breakout confirmation on last candle → rejected."""
        detector = PatternDetector()
        candles = _make_triangle_breakout_up_candles()
        # Replace last candle with one inside the triangle (no breakout)
        modified = list(candles)
        mid = Decimal("100")
        modified[-1] = _candle(str(mid - Decimal("0.5")), str(mid + Decimal("1")),
                               str(mid - Decimal("1")), str(mid))
        results = detector.detect_chart_patterns(modified)
        triangles = [r for r in results if r.name == "Triangle Breakout"]
        assert len(triangles) == 0

    def test_triangle_too_few_swing_points_rejected(self):
        """Triangle rejected when fewer than TRIANGLE_MIN_TOUCH_POINTS swing points."""
        detector = PatternDetector()
        # Create flat candles with no clear swing points
        candles = _make_flat_candles(25)
        results = detector.detect_chart_patterns(candles)
        triangles = [r for r in results if r.name == "Triangle Breakout"]
        assert len(triangles) == 0


# --- Input Validation Tests (AC: #7) ---


class TestChartPatternInputValidation:
    """Tests for input bounds validation."""

    def test_fewer_than_20_candles_returns_empty(self):
        """Fewer than MIN_CHART_PATTERN_CANDLES → empty list, no crash."""
        detector = PatternDetector()
        candles = _make_flat_candles(19)
        results = detector.detect_chart_patterns(candles)
        assert results == []

    def test_more_than_50_candles_returns_empty(self):
        """More than MAX_CHART_PATTERN_CANDLES → empty list, no crash."""
        detector = PatternDetector()
        candles = _make_flat_candles(51)
        results = detector.detect_chart_patterns(candles)
        assert results == []

    def test_exactly_20_candles_accepted(self):
        """Exactly 20 candles is valid input (no crash)."""
        detector = PatternDetector()
        candles = _make_flat_candles(20)
        # May or may not detect patterns, but should not crash
        results = detector.detect_chart_patterns(candles)
        assert isinstance(results, list)

    def test_exactly_50_candles_accepted(self):
        """Exactly 50 candles is valid input (no crash)."""
        detector = PatternDetector()
        candles = _make_flat_candles(50)
        results = detector.detect_chart_patterns(candles)
        assert isinstance(results, list)

    def test_empty_list_returns_empty(self):
        """Empty candle list → empty list, no crash."""
        detector = PatternDetector()
        results = detector.detect_chart_patterns([])
        assert results == []


# --- No Pattern Tests (AC: #6) ---


class TestNoChartPatternDetected:
    """Tests for candles that don't match any chart pattern."""

    def test_flat_candles_no_pattern(self):
        """Flat/random candles matching no chart pattern → empty list."""
        detector = PatternDetector()
        candles = _make_flat_candles(25)
        results = detector.detect_chart_patterns(candles)
        assert results == []

    def test_trending_up_no_reversal_pattern(self):
        """Strongly trending candles without reversal formation → no double top/H&S."""
        detector = PatternDetector()
        candles = []
        for i in range(25):
            price = Decimal("100") + Decimal(str(i)) * Decimal("2")
            candles.append(_candle(str(price), str(price + Decimal("1.5")),
                                   str(price - Decimal("0.5")), str(price + Decimal("1"))))
        results = detector.detect_chart_patterns(candles)
        reversals = [r for r in results if r.name in ("Double Top", "Head & Shoulders")]
        assert len(reversals) == 0


# --- Confidence Score Tests (AC: #5) ---


class TestChartPatternConfidence:
    """Tests for chart pattern confidence scores."""

    def test_confidence_scores_are_80(self):
        """All chart pattern confidence constants are 80."""
        assert DOUBLE_TOP_CONFIDENCE == 80
        assert DOUBLE_BOTTOM_CONFIDENCE == 80
        assert HEAD_AND_SHOULDERS_CONFIDENCE == 80
        assert TRIANGLE_BREAKOUT_CONFIDENCE == 80

    def test_confidence_within_range(self):
        """Chart pattern confidence scores within 0-100 range."""
        for conf in (DOUBLE_TOP_CONFIDENCE, DOUBLE_BOTTOM_CONFIDENCE,
                     HEAD_AND_SHOULDERS_CONFIDENCE, TRIANGLE_BREAKOUT_CONFIDENCE):
            assert 0 <= conf <= 100


# --- Result Fields Tests (AC: #5) ---


class TestChartPatternResultFields:
    """Tests for ChartPatternResult dataclass fields."""

    def test_chart_pattern_result_has_all_fields(self):
        """ChartPatternResult has all required fields."""
        result = ChartPatternResult(
            name="Double Top",
            direction=Direction.SHORT,
            confidence=80,
            symbol="RELIANCE",
            timeframe="15M",
            timestamp=datetime(2026, 3, 8, 10, 0, tzinfo=timezone.utc),
            support_level=Decimal("100"),
            resistance_level=Decimal("110"),
        )
        assert result.name == "Double Top"
        assert result.direction == Direction.SHORT
        assert result.confidence == 80
        assert result.symbol == "RELIANCE"
        assert result.timeframe == "15M"
        assert result.timestamp == datetime(2026, 3, 8, 10, 0, tzinfo=timezone.utc)
        assert result.support_level == Decimal("100")
        assert result.resistance_level == Decimal("110")

    def test_chart_pattern_result_is_frozen(self):
        """ChartPatternResult is immutable (frozen dataclass)."""
        result = ChartPatternResult(
            name="Double Top",
            direction=Direction.SHORT,
            confidence=80,
            symbol="RELIANCE",
            timeframe="15M",
            timestamp=datetime(2026, 3, 8, 10, 0, tzinfo=timezone.utc),
            support_level=Decimal("100"),
            resistance_level=Decimal("110"),
        )
        try:
            result.name = "Modified"
            assert False, "Should not allow modification"
        except AttributeError:
            pass  # Expected — frozen

    def test_symbol_timeframe_propagated(self):
        """Symbol and timeframe from input candles propagated to result."""
        detector = PatternDetector()
        candles = _make_double_top_candles()
        # Override symbol and timeframe on all candles
        modified = []
        for c in candles:
            modified.append(_candle(str(c.open), str(c.high), str(c.low), str(c.close),
                                    symbol="INFY", timeframe="1H"))
        results = detector.detect_chart_patterns(modified)
        double_tops = [r for r in results if r.name == "Double Top"]
        assert len(double_tops) >= 1, "Expected Double Top to be detected"
        assert double_tops[0].symbol == "INFY"
        assert double_tops[0].timeframe == "1H"

    def test_sr_levels_are_decimal(self):
        """Support and resistance levels are Decimal type."""
        detector = PatternDetector()
        candles = _make_double_top_candles()
        results = detector.detect_chart_patterns(candles)
        for r in results:
            assert isinstance(r.support_level, Decimal)
            assert isinstance(r.resistance_level, Decimal)


# --- Performance Tests (AC: #8) ---


class TestChartPatternPerformance:
    """Tests for chart pattern detection performance."""

    def test_detection_within_100ms(self):
        """detect_chart_patterns completes in <100ms for 50 candles."""
        detector = PatternDetector()
        candles = _make_flat_candles(50)
        start = time.perf_counter()
        for _ in range(100):
            detector.detect_chart_patterns(candles)
        elapsed = time.perf_counter() - start
        per_call = elapsed / 100
        assert per_call < 0.1, f"Detection took {per_call:.4f}s, exceeds 100ms budget"


# --- Thread Safety Tests (AC: #8) ---


class TestChartPatternThreadSafety:
    """Tests for thread safety of chart pattern detection."""

    def test_concurrent_detection(self):
        """Concurrent detect_chart_patterns calls produce consistent results."""
        detector = PatternDetector()
        candles = _make_double_top_candles()

        def detect():
            return detector.detect_chart_patterns(candles)

        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(detect) for _ in range(20)]
            results_list = [f.result() for f in as_completed(futures)]

        # All invocations should produce the same number of results
        counts = [len(r) for r in results_list]
        assert len(set(counts)) == 1, f"Inconsistent result counts: {counts}"
