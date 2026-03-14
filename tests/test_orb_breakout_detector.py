"""Tests for ORBBreakoutDetector — Story 11.2.

Tests breakout detection with volume confirmation and Nifty alignment
on top of ORB ranges from Story 2.6/11.1.
"""

from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.core.orb_breakout_detector import ORBBreakoutConfig, ORBBreakoutDetector
from backend.core.orb_detector import ORBRangeData
from backend.core.pattern_detector import CandleData


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_candle(
    close: float = 2555.0,
    volume: int = 10000,
    high: float | None = None,
    low: float | None = None,
    open_: float | None = None,
    symbol: str = "RELIANCE",
) -> CandleData:
    return CandleData(
        open=Decimal(str(open_ or close - 5)),
        high=Decimal(str(high or close + 5)),
        low=Decimal(str(low or close - 10)),
        close=Decimal(str(close)),
        volume=volume,
        symbol=symbol,
        timeframe="5m",
        timestamp=datetime(2026, 3, 13, 10, 0),
    )


def _make_orb_range(
    symbol: str = "RELIANCE",
    orb_high: float = 2550.0,
    orb_low: float = 2530.0,
    is_valid: bool = True,
) -> ORBRangeData:
    td = date(2026, 3, 13)
    return ORBRangeData(
        symbol=symbol,
        trade_date=td,
        orb_high=Decimal(str(orb_high)),
        orb_low=Decimal(str(orb_low)),
        range_pct=Decimal("0.79"),
        breakout_high_level=Decimal(str(orb_high)),
        breakout_low_level=Decimal(str(orb_low)),
        is_valid=is_valid,
        capture_start=datetime(td.year, td.month, td.day, 9, 15),
        capture_end=datetime(td.year, td.month, td.day, 9, 45),
    )


def _make_recent_candles(
    count: int = 5, avg_volume: int = 10000, symbol: str = "RELIANCE",
) -> list[CandleData]:
    """Create recent candles with specified average volume."""
    return [_make_candle(close=2540.0, volume=avg_volume, symbol=symbol) for _ in range(count)]


# ===========================================================================
# Task 6.1 — ORBBreakoutConfig tests
# ===========================================================================

class TestORBBreakoutConfig:
    """AC #9: config tests."""

    def test_defaults(self):
        cfg = ORBBreakoutConfig.defaults()
        assert cfg.volume_pct == 1.2
        assert cfg.volume_lookback == 5
        assert cfg.nifty_required is True

    def test_from_database_loads_params(self):
        rows = [
            SimpleNamespace(parameter_name="orb_breakout_volume_pct", parameter_value="1.5", data_type="float"),
            SimpleNamespace(parameter_name="orb_breakout_volume_lookback", parameter_value="10", data_type="int"),
            SimpleNamespace(parameter_name="orb_breakout_nifty_required", parameter_value="false", data_type="bool"),
        ]
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = rows

        cfg = ORBBreakoutConfig.from_database(mock_session)
        assert cfg.volume_pct == 1.5
        assert cfg.volume_lookback == 10
        assert cfg.nifty_required is False

    def test_from_database_empty_returns_defaults(self):
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []

        cfg = ORBBreakoutConfig.from_database(mock_session)
        assert cfg.volume_pct == 1.2

    def test_from_database_error_returns_defaults(self):
        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB down")

        cfg = ORBBreakoutConfig.from_database(mock_session)
        assert cfg.volume_pct == 1.2
        assert cfg.nifty_required is True

    def test_frozen_immutability(self):
        cfg = ORBBreakoutConfig.defaults()
        with pytest.raises(AttributeError):
            cfg.volume_pct = 2.0


# ===========================================================================
# Task 6.2 — Long breakout confirmed (AC #1, #2, #3, #4)
# ===========================================================================

class TestLongBreakoutConfirmed:

    def test_long_breakout_confirmed(self):
        detector = ORBBreakoutDetector()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        current = _make_candle(close=2555, volume=15000)  # Above orb_high, 150% volume
        recent = _make_recent_candles(5, avg_volume=10000)

        result = detector.check_breakout(orb, current, recent, "BULLISH")
        assert result.breakout_type == "LONG"
        assert result.is_confirmed is True
        assert result.reason == "confirmed"
        assert result.nifty_aligned is True
        assert result.volume_ratio is not None
        assert result.volume_ratio >= 1.2


# ===========================================================================
# Task 6.3 — Short breakout confirmed (AC #1, #2, #3, #4)
# ===========================================================================

class TestShortBreakoutConfirmed:

    def test_short_breakout_confirmed(self):
        detector = ORBBreakoutDetector()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        current = _make_candle(close=2525, volume=15000)  # Below orb_low
        recent = _make_recent_candles(5, avg_volume=10000)

        result = detector.check_breakout(orb, current, recent, "BEARISH")
        assert result.breakout_type == "SHORT"
        assert result.is_confirmed is True
        assert result.reason == "confirmed"
        assert result.nifty_aligned is True


# ===========================================================================
# Task 6.4 — Unconfirmed: volume below threshold (AC #5)
# ===========================================================================

class TestUnconfirmedVolume:

    def test_volume_below_threshold(self):
        detector = ORBBreakoutDetector()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        current = _make_candle(close=2555, volume=10000)  # 100% of avg, below 120%
        recent = _make_recent_candles(5, avg_volume=10000)

        result = detector.check_breakout(orb, current, recent, "BULLISH")
        assert result.breakout_type == "LONG"
        assert result.is_confirmed is False
        assert "volume" in result.reason


# ===========================================================================
# Task 6.5 — Unconfirmed: Nifty misaligned (AC #5)
# ===========================================================================

class TestUnconfirmedNifty:

    def test_nifty_misaligned(self):
        detector = ORBBreakoutDetector()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        current = _make_candle(close=2555, volume=15000)
        recent = _make_recent_candles(5, avg_volume=10000)

        result = detector.check_breakout(orb, current, recent, "BEARISH")  # Wrong direction
        assert result.breakout_type == "LONG"
        assert result.is_confirmed is False
        assert "nifty" in result.reason


# ===========================================================================
# Task 6.6 — Unconfirmed: both volume and Nifty fail (AC #5)
# ===========================================================================

class TestUnconfirmedBoth:

    def test_both_fail(self):
        detector = ORBBreakoutDetector()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        current = _make_candle(close=2555, volume=10000)  # Low volume
        recent = _make_recent_candles(5, avg_volume=10000)

        result = detector.check_breakout(orb, current, recent, "BEARISH")  # Wrong Nifty
        assert result.is_confirmed is False
        assert "volume" in result.reason
        assert "nifty" in result.reason


# ===========================================================================
# Task 6.7 — No breakout: price within range (AC #6)
# ===========================================================================

class TestNoBreakout:

    def test_price_within_range(self):
        detector = ORBBreakoutDetector()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        current = _make_candle(close=2540)  # Within range
        recent = _make_recent_candles()

        result = detector.check_breakout(orb, current, recent, "BULLISH")
        assert result.breakout_type == "NONE"
        assert result.is_confirmed is False
        assert result.reason == "no_breakout"

    def test_price_exactly_at_orb_high_no_breakout(self):
        """Price exactly at orb_high is NOT a breakout (strict >)."""
        detector = ORBBreakoutDetector()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        current = _make_candle(close=2550)  # Exactly at high
        recent = _make_recent_candles()

        result = detector.check_breakout(orb, current, recent, "BULLISH")
        assert result.breakout_type == "NONE"

    def test_price_exactly_at_orb_low_no_breakout(self):
        """Price exactly at orb_low is NOT a breakout (strict <)."""
        detector = ORBBreakoutDetector()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        current = _make_candle(close=2530)
        recent = _make_recent_candles()

        result = detector.check_breakout(orb, current, recent, "BEARISH")
        assert result.breakout_type == "NONE"


# ===========================================================================
# Task 6.8 — Invalid ORB range (AC #7)
# ===========================================================================

class TestInvalidORBRange:

    def test_invalid_orb_range(self):
        detector = ORBBreakoutDetector()
        orb = _make_orb_range(is_valid=False)
        current = _make_candle(close=2555, volume=15000)
        recent = _make_recent_candles()

        result = detector.check_breakout(orb, current, recent, "BULLISH")
        assert result.breakout_type == "NONE"
        assert result.is_confirmed is False
        assert result.reason == "invalid_orb_range"


# ===========================================================================
# Task 6.9 — Insufficient volume data (AC #8)
# ===========================================================================

class TestInsufficientVolumeData:

    def test_fewer_than_lookback_candles(self):
        detector = ORBBreakoutDetector()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        current = _make_candle(close=2555, volume=15000)
        recent = _make_recent_candles(3, avg_volume=10000)  # Only 3, need 5

        result = detector.check_breakout(orb, current, recent, "BULLISH")
        assert result.is_confirmed is False
        assert "insufficient_volume_data" in result.reason

    def test_insufficient_volume_data_and_nifty_misaligned(self):
        """Insufficient volume data combined with Nifty misalignment."""
        detector = ORBBreakoutDetector()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        current = _make_candle(close=2555, volume=15000)
        recent = _make_recent_candles(3, avg_volume=10000)  # Only 3, need 5

        result = detector.check_breakout(orb, current, recent, "BEARISH")  # Wrong Nifty
        assert result.is_confirmed is False
        assert result.reason == "insufficient_volume_data_and_nifty"


# ===========================================================================
# Task 6.10 — Volume exactly at 120% (AC #2)
# ===========================================================================

class TestVolumeExactBoundary:

    def test_volume_exactly_120_pct(self):
        detector = ORBBreakoutDetector()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        current = _make_candle(close=2555, volume=12000)  # Exactly 120% of 10000
        recent = _make_recent_candles(5, avg_volume=10000)

        result = detector.check_breakout(orb, current, recent, "BULLISH")
        assert result.volume_ratio == pytest.approx(1.2)
        assert result.is_confirmed is True


# ===========================================================================
# Task 6.11 — Nifty NEUTRAL → alignment FALSE (AC #10)
# ===========================================================================

class TestNiftyNeutral:

    def test_nifty_neutral_no_alignment(self):
        detector = ORBBreakoutDetector()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        current = _make_candle(close=2555, volume=15000)
        recent = _make_recent_candles(5, avg_volume=10000)

        result = detector.check_breakout(orb, current, recent, "NEUTRAL")
        assert result.nifty_aligned is False
        assert result.is_confirmed is False


# ===========================================================================
# Task 6.12 — Nifty required=False (AC #9)
# ===========================================================================

class TestNiftyNotRequired:

    def test_nifty_not_required_always_aligned(self):
        cfg = ORBBreakoutConfig(nifty_required=False)
        detector = ORBBreakoutDetector(config=cfg)
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        current = _make_candle(close=2555, volume=15000)
        recent = _make_recent_candles(5, avg_volume=10000)

        result = detector.check_breakout(orb, current, recent, "BEARISH")  # Wrong direction
        assert result.nifty_aligned is True
        assert result.is_confirmed is True  # Volume OK + Nifty skipped


# ===========================================================================
# Task 6.13 — Custom config
# ===========================================================================

class TestCustomConfig:

    def test_custom_volume_threshold(self):
        cfg = ORBBreakoutConfig(volume_pct=1.5, volume_lookback=10)
        detector = ORBBreakoutDetector(config=cfg)
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        current = _make_candle(close=2555, volume=12000)  # 120%, below 150%
        recent = _make_recent_candles(10, avg_volume=10000)

        result = detector.check_breakout(orb, current, recent, "BULLISH")
        assert result.is_confirmed is False  # Volume below 150% threshold


# ===========================================================================
# Task 6.14 — Batch check_breakouts
# ===========================================================================

class TestBatchBreakouts:

    def test_batch_mixed_results(self):
        detector = ORBBreakoutDetector()
        orb1 = _make_orb_range("RELIANCE", orb_high=2550, orb_low=2530)
        orb2 = _make_orb_range("INFY", orb_high=1800, orb_low=1790)

        candle_map = {
            "RELIANCE": _make_recent_candles(5, 10000, symbol="RELIANCE") + [_make_candle(close=2555, volume=15000, symbol="RELIANCE")],
            "INFY": _make_recent_candles(5, 10000, symbol="INFY") + [_make_candle(close=1795, volume=15000, symbol="INFY")],
        }

        results = detector.check_breakouts([orb1, orb2], candle_map, "BULLISH")
        assert len(results) == 2
        assert results[0].breakout_type == "LONG"
        assert results[0].is_confirmed is True
        assert results[1].breakout_type == "NONE"  # 1795 within range


# ===========================================================================
# Task 6.15 — Result object fields (AC #11)
# ===========================================================================

class TestResultFields:

    def test_result_has_all_fields(self):
        detector = ORBBreakoutDetector()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        current = _make_candle(close=2555, volume=15000)
        recent = _make_recent_candles(5, avg_volume=10000)

        result = detector.check_breakout(orb, current, recent, "BULLISH")
        assert hasattr(result, "symbol")
        assert hasattr(result, "breakout_type")
        assert hasattr(result, "is_confirmed")
        assert hasattr(result, "breakout_price")
        assert hasattr(result, "orb_high")
        assert hasattr(result, "orb_low")
        assert hasattr(result, "volume_ratio")
        assert hasattr(result, "nifty_aligned")
        assert hasattr(result, "reason")
        assert result.symbol == "RELIANCE"
        assert result.breakout_price == Decimal("2555")


# ===========================================================================
# Task 6.16 — Zero volume in recent candles
# ===========================================================================

class TestZeroVolume:

    def test_zero_avg_volume(self):
        detector = ORBBreakoutDetector()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        current = _make_candle(close=2555, volume=15000)
        recent = _make_recent_candles(5, avg_volume=0)

        result = detector.check_breakout(orb, current, recent, "BULLISH")
        assert result.volume_ratio is None
        assert result.is_confirmed is False


# ===========================================================================
# Task 6.17 — Breakout price matches close
# ===========================================================================

class TestBreakoutPrice:

    def test_breakout_price_is_close(self):
        detector = ORBBreakoutDetector()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        current = _make_candle(close=2560)
        recent = _make_recent_candles()

        result = detector.check_breakout(orb, current, recent, "BULLISH")
        assert result.breakout_price == Decimal("2560")
