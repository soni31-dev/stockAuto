"""Tests for candle reconstruction service.

Story 15.1: Historical Data Loader with Candle Reconstruction
"""

from datetime import datetime, timedelta, timezone

import pytest

from backend.services.candle_reconstructor import (
    reconstruct_all_timeframes,
    reconstruct_candles,
)

IST = timezone(timedelta(hours=5, minutes=30))


def _make_5m_candle(hour: int, minute: int, price: float, volume: int = 100) -> dict:
    """Helper to create a 5M candle dict."""
    return {
        "timestamp": datetime(2024, 1, 15, hour, minute, tzinfo=IST),
        "open": price,
        "high": price + 1.0,
        "low": price - 1.0,
        "close": price + 0.5,
        "volume": volume,
    }


def _make_5m_series(start_hour: int, start_min: int, count: int) -> list[dict]:
    """Generate a series of 5M candles."""
    candles = []
    base_ts = datetime(2024, 1, 15, start_hour, start_min, tzinfo=IST)
    for i in range(count):
        ts = base_ts + timedelta(minutes=5 * i)
        candles.append({
            "timestamp": ts,
            "open": 100.0 + i,
            "high": 102.0 + i,
            "low": 98.0 + i,
            "close": 101.0 + i,
            "volume": 1000 + i * 100,
        })
    return candles


class TestReconstructCandles15M:
    """Test 15M candle reconstruction from 5M data."""

    def test_three_candles_to_one_15m(self):
        candles = [
            _make_5m_candle(9, 15, 100.0, 500),
            _make_5m_candle(9, 20, 101.0, 600),
            _make_5m_candle(9, 25, 102.0, 700),
        ]
        result = reconstruct_candles(candles, "15M")
        assert len(result) == 1
        bar = result[0]
        assert bar["open"] == 100.0  # first candle's open
        assert bar["high"] == 103.0  # max of highs (102+1)
        assert bar["low"] == 99.0   # min of lows (100-1)
        assert bar["close"] == 102.5  # last candle's close
        assert bar["volume"] == 1800  # sum

    def test_six_candles_to_two_15m(self):
        candles = _make_5m_series(9, 15, 6)
        result = reconstruct_candles(candles, "15M")
        assert len(result) == 2

    def test_empty_input(self):
        assert reconstruct_candles([], "15M") == []


class TestReconstructCandles1H:
    """Test 1H candle reconstruction from 5M data."""

    def test_twelve_candles_to_one_1h(self):
        candles = _make_5m_series(9, 15, 12)
        result = reconstruct_candles(candles, "1H")
        assert len(result) == 1
        bar = result[0]
        assert bar["open"] == 100.0  # first candle open
        assert bar["close"] == 112.0  # last candle close (101+11)
        assert bar["volume"] == sum(1000 + i * 100 for i in range(12))

    def test_partial_hour(self):
        candles = _make_5m_series(9, 15, 8)
        result = reconstruct_candles(candles, "1H")
        assert len(result) == 1

    def test_empty_input(self):
        assert reconstruct_candles([], "1H") == []


class TestReconstructAllTimeframes:
    """Test full timeframe reconstruction."""

    def test_returns_all_three_timeframes(self):
        candles_5m = _make_5m_series(9, 15, 15)
        result = reconstruct_all_timeframes(candles_5m)
        assert "5M" in result
        assert "15M" in result
        assert "1H" in result
        assert len(result["5M"]) == 15
        assert len(result["15M"]) == 5  # 15 / 3
        assert len(result["1H"]) == 2   # 15 candles span 9:15-10:25, crosses 10:15 boundary

    def test_empty_5m(self):
        result = reconstruct_all_timeframes([])
        assert result["5M"] == []
        assert result["15M"] == []
        assert result["1H"] == []


class TestInvalidTimeframe:
    """Test error handling for unsupported timeframes."""

    def test_unsupported_timeframe_raises(self):
        with pytest.raises(ValueError, match="Unsupported target timeframe"):
            reconstruct_candles([], "30M")


class TestTimestampFormats:
    """Test handling of different timestamp formats."""

    def test_unix_timestamp_input(self):
        ts = datetime(2024, 1, 15, 9, 15, tzinfo=IST).timestamp()
        candles = [
            {
                "timestamp": ts,
                "open": 100.0, "high": 101.0, "low": 99.0,
                "close": 100.5, "volume": 1000,
            },
            {
                "timestamp": ts + 300,
                "open": 100.5, "high": 102.0, "low": 99.5,
                "close": 101.0, "volume": 1100,
            },
            {
                "timestamp": ts + 600,
                "open": 101.0, "high": 103.0, "low": 100.0,
                "close": 102.0, "volume": 1200,
            },
        ]
        result = reconstruct_candles(candles, "15M")
        assert len(result) == 1
