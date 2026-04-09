"""Tests for trade setup fields on PatternResult (Fix 1) and new patterns (Fix 2/3).

Verifies that every pattern returns entry_price, stop_loss, max_exit_candles,
and pattern_type per spec.
"""

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from backend.core.pattern_detector import (
    CandleData,
    Direction,
    PatternDetector,
    PatternResult,
    ChartPatternResult,
)


def _candle(
    open_: str, high: str, low: str, close: str,
    symbol: str = "RELIANCE", timeframe: str = "15M",
    volume: int = 100000,
) -> CandleData:
    return CandleData(
        open=Decimal(open_), high=Decimal(high),
        low=Decimal(low), close=Decimal(close),
        volume=volume, symbol=symbol, timeframe=timeframe,
        timestamp=datetime(2026, 3, 7, 10, 0, tzinfo=timezone.utc),
    )


# --- Trade Setup Fields ---


class TestTradeSetupFields:
    """Every detected pattern must include entry_price, stop_loss, max_exit_candles, pattern_type."""

    def test_hammer_returns_trade_setup(self):
        # body=1, range=10, lower_shadow=9 >= 3*1
        candle = _candle("99", "100", "90", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        hammer = next(r for r in results if r.name == "Hammer")
        assert hammer.entry_price == Decimal("100")  # high
        assert hammer.stop_loss < candle.low  # below low + buffer
        assert hammer.max_exit_candles == 6  # Hammer default
        assert hammer.pattern_type == "REVERSAL"

    def test_hammer_1h_has_2_max_candles(self):
        candle = _candle("99", "100", "90", "100", timeframe="1H")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        hammer = next(r for r in results if r.name == "Hammer")
        assert hammer.max_exit_candles == 2

    def test_shooting_star_returns_trade_setup(self):
        # body=1, range=10, upper_shadow=9 >= 3*1
        candle = _candle("101", "110", "100", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        star = next(r for r in results if r.name == "Shooting Star")
        assert star.entry_price == Decimal("100")  # low
        assert star.stop_loss > candle.high  # above high + buffer
        assert star.direction == Direction.SHORT
        assert star.pattern_type == "REVERSAL"

    def test_marubozu_returns_trade_setup(self):
        # body=19 (81-100), range=20 (80-100), ratio=95%
        candle = _candle("81", "100", "80", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        maru = next(r for r in results if r.name == "Marubozu")
        assert maru.entry_price == Decimal("100")
        assert maru.stop_loss < maru.entry_price  # LONG sl below entry
        assert maru.max_exit_candles == 2
        assert maru.pattern_type == "CONTINUATION"

    def test_bullish_engulfing_trade_setup(self):
        # Prev bearish, curr bullish, curr range engulfs prev range
        prev = _candle("100", "101", "90", "91")
        curr = _candle("89", "102", "88", "101")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        eng = next(r for r in results if r.name == "Bullish Engulfing")
        assert eng.entry_price == curr.close
        assert eng.stop_loss < curr.low
        assert eng.pattern_type == "REVERSAL"

    def test_morning_star_trade_setup(self):
        # Strong red, doji, strong green
        first = _candle("110", "111", "100", "100")
        second = _candle("100", "101", "99", "100", volume=100000)
        # second body = 0, range = 2 -> 0/2 = 0% <= 20%
        third = _candle("100", "110", "99", "108")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        ms = next(r for r in results if r.name == "Morning Star")
        assert ms.entry_price == second.close  # Doji close
        assert ms.stop_loss < second.low  # Below doji wick
        assert ms.pattern_type == "REVERSAL"

    def test_chart_pattern_has_trade_setup(self):
        """ChartPatternResult also has trade setup fields with defaults."""
        result = ChartPatternResult(
            name="Double Top", direction=Direction.SHORT, confidence=80,
            symbol="RELIANCE", timeframe="15M",
            timestamp=datetime(2026, 3, 8, 10, 0, tzinfo=timezone.utc),
            support_level=Decimal("100"), resistance_level=Decimal("110"),
        )
        # Defaults
        assert result.entry_price == Decimal("0")
        assert result.stop_loss == Decimal("0")
        assert result.max_exit_candles == 4
        assert result.pattern_type == "REVERSAL"


# --- Hanging Man (new pattern) ---


class TestHangingManDetection:
    """Hanging Man: mirror of Hammer at top of uptrend. SHORT signal."""

    def test_hanging_man_detected(self):
        # Same shape as hammer: small body, long lower shadow
        # body=1, range=10, lower_shadow=9 >= 3*1
        candle = _candle("99", "100", "90", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        hm = next((r for r in results if r.name == "Hanging Man"), None)
        assert hm is not None
        assert hm.direction == Direction.SHORT

    def test_hanging_man_entry_below_low(self):
        candle = _candle("99", "100", "90", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        hm = next(r for r in results if r.name == "Hanging Man")
        assert hm.entry_price == candle.low

    def test_hanging_man_sl_above_high(self):
        candle = _candle("99", "100", "90", "100")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        hm = next(r for r in results if r.name == "Hanging Man")
        assert hm.stop_loss > candle.high

    def test_hanging_man_max_exit_candles_2(self):
        candle = _candle("99", "100", "90", "100", timeframe="15M")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        hm = next(r for r in results if r.name == "Hanging Man")
        assert hm.max_exit_candles == 2

    def test_no_hanging_man_large_body(self):
        # body=15, range=20 -> ratio 75% > 30%
        candle = _candle("95", "100", "80", "80")
        detector = PatternDetector()
        results = detector.detect_single_patterns(candle)
        names = [r.name for r in results]
        assert "Hanging Man" not in names


# --- Inside Bar Breakout (new pattern) ---


class TestInsideBarDetection:
    """Inside Bar: current bar entirely within previous bar's range."""

    def test_inside_bar_detected(self):
        prev = _candle("90", "110", "85", "100")
        curr = _candle("95", "105", "90", "102")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        ib = next((r for r in results if r.name == "Inside Bar Breakout"), None)
        assert ib is not None

    def test_inside_bar_long_when_close_above_mid(self):
        prev = _candle("90", "110", "80", "100")
        # mid = (110+80)/2 = 95, close=102 > 95 -> LONG
        curr = _candle("93", "105", "85", "102")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        ib = next(r for r in results if r.name == "Inside Bar Breakout")
        assert ib.direction == Direction.LONG
        assert ib.entry_price == prev.high  # breakout above mother bar

    def test_inside_bar_short_when_close_below_mid(self):
        prev = _candle("90", "110", "80", "100")
        # mid = 95, close=88 < 95 -> SHORT
        curr = _candle("93", "105", "85", "88")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        ib = next(r for r in results if r.name == "Inside Bar Breakout")
        assert ib.direction == Direction.SHORT
        assert ib.entry_price == prev.low

    def test_inside_bar_sl_opposite_end(self):
        prev = _candle("90", "110", "80", "100")
        curr = _candle("93", "105", "85", "102")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        ib = next(r for r in results if r.name == "Inside Bar Breakout")
        # LONG -> SL at prev.low - buffer
        assert ib.stop_loss < prev.low

    def test_no_inside_bar_when_not_contained(self):
        prev = _candle("90", "100", "85", "95")
        curr = _candle("93", "105", "88", "102")  # curr.high > prev.high
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        names = [r.name for r in results]
        assert "Inside Bar Breakout" not in names

    def test_inside_bar_pattern_type_breakout(self):
        prev = _candle("90", "110", "80", "100")
        curr = _candle("93", "105", "85", "102")
        detector = PatternDetector()
        results = detector.detect_dual_patterns(prev, curr)
        ib = next(r for r in results if r.name == "Inside Bar Breakout")
        assert ib.pattern_type == "BREAKOUT"


# --- Universal Rules ---


class TestUniversalRules:
    """Tests for _validate_universal_rules static method."""

    def _candles(self, *specs, volume=100000):
        """Create a list of candles from (open, high, low, close) tuples."""
        return [
            CandleData(
                open=Decimal(str(o)), high=Decimal(str(h)),
                low=Decimal(str(l)), close=Decimal(str(c)),
                volume=volume, symbol="RELIANCE", timeframe="15M",
                timestamp=datetime(2026, 3, 7, 10, i, tzinfo=timezone.utc),
            )
            for i, (o, h, l, c) in enumerate(specs)
        ]

    def test_noise_candle_rejected(self):
        """Candle with range < 0.1% of price should be rejected."""
        # Truly tiny range: 0.4 on price ~1000 = 0.04%
        candles = self._candles(
            (1000, 1050, 950, 1010),   # prev: large range, no overlap issue
            (1000.0, 1000.5, 1000.1, 1000.3),  # entry: range=0.4 => 0.04% of 1000
        )
        assert PatternDetector._validate_universal_rules(candles, 1) is False

    def test_equal_size_candles_rejected(self):
        """Candles within 5% size ratio should be rejected."""
        candles = self._candles(
            (100, 110, 90, 105),   # range=20
            (100, 110, 90.2, 105),  # range=19.8 -> ratio=19.8/20=0.99 > 0.95
        )
        assert PatternDetector._validate_universal_rules(candles, 1) is False

    def test_different_size_candles_pass(self):
        """Candles with clearly different sizes and low overlap should pass."""
        candles = self._candles(
            (80, 90, 70, 85),    # prev: range=20, sits at 70-90
            (100, 120, 95, 115),  # entry: range=25, sits at 95-120, no overlap
        )
        assert PatternDetector._validate_universal_rules(candles, 1) is True

    def test_low_volume_rejected(self):
        """Volume < 70% of 20-period average should be rejected."""
        # 20 candles with volume 100k, then 1 candle with volume 50k
        high_vol = self._candles(*[(100, 110, 90, 105)] * 20, volume=100000)
        low_vol_candle = CandleData(
            open=Decimal("100"), high=Decimal("115"), low=Decimal("85"),
            close=Decimal("105"), volume=50000,
            symbol="RELIANCE", timeframe="15M",
            timestamp=datetime(2026, 3, 7, 10, 20, tzinfo=timezone.utc),
        )
        candles = high_vol + [low_vol_candle]
        # 50000 < 0.70 * 100000 = 70000 -> rejected
        assert PatternDetector._validate_universal_rules(candles, 20) is False

    def test_sufficient_volume_passes(self):
        """Volume >= 70% of average should pass."""
        # Use candles with no overlap issue: entry at different price range
        high_vol = self._candles(*[(100, 110, 90, 105)] * 20, volume=100000)
        ok_candle = CandleData(
            open=Decimal("120"), high=Decimal("140"), low=Decimal("115"),
            close=Decimal("135"), volume=80000,
            symbol="RELIANCE", timeframe="15M",
            timestamp=datetime(2026, 3, 7, 10, 20, tzinfo=timezone.utc),
        )
        candles = high_vol + [ok_candle]
        assert PatternDetector._validate_universal_rules(candles, 20) is True

    def test_overlap_rejection(self):
        """Previous candle covering >50% of entry candle should be rejected."""
        candles = self._candles(
            (90, 110, 85, 105),   # prev range = 25, covers most of entry
            (95, 108, 93, 105),   # entry range = 15, overlap ~15 > 50% of 15
        )
        assert PatternDetector._validate_universal_rules(candles, 1) is False
