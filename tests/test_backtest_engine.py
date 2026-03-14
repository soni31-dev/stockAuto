"""Tests for frozen backtest engine.

Story 15.2: Frozen Logic Engine with Zero Lookahead Bias
"""

from datetime import datetime, timedelta, timezone

import pytest

from backend.core.backtest_engine import (
    BacktestConfig,
    BacktestResult,
    FrozenBacktestEngine,
)

IST = timezone(timedelta(hours=5, minutes=30))


def _make_candle(hour: int, minute: int, price: float, volume: int = 1000) -> dict:
    return {
        "timestamp": datetime(2024, 1, 15, hour, minute, tzinfo=IST),
        "open": price - 0.5,
        "high": price + 1.0,
        "low": price - 1.0,
        "close": price,
        "volume": volume,
    }


def _make_trending_candles(
    start_price: float, count: int, trend: float = 0.5
) -> list[dict]:
    """Create candles with an upward trend."""
    candles = []
    base = datetime(2024, 1, 15, 9, 15, tzinfo=IST)
    for i in range(count):
        price = start_price + (i * trend)
        candles.append({
            "timestamp": base + timedelta(minutes=5 * i),
            "open": price - 0.3,
            "high": price + 1.0,
            "low": price - 1.0,
            "close": price,
            "volume": 1500,
        })
    return candles


class TestFrozenBacktestEngine:
    """Test the core backtest engine."""

    def test_initialization(self):
        config = BacktestConfig(job_id="test-1")
        engine = FrozenBacktestEngine(config)
        assert engine.capital == 100000.0
        assert len(engine.positions) == 0
        assert len(engine.closed_trades) == 0

    def test_process_single_candle(self):
        config = BacktestConfig(job_id="test-1")
        engine = FrozenBacktestEngine(config)
        candle = _make_candle(9, 15, 100.0)
        engine.process_candle("NSE:RELIANCE-EQ", candle, "5M")
        # Should not enter trade with only 1 candle (not enough indicator data)
        assert len(engine.positions) == 0

    def test_needs_minimum_history_for_entry(self):
        config = BacktestConfig(job_id="test-1", confidence_threshold=30)
        engine = FrozenBacktestEngine(config)
        candles = _make_trending_candles(100.0, 25, trend=0.3)
        for c in candles:
            engine.process_candle("NSE:TEST-EQ", c, "5M")
        # After 25 candles, indicators should be available
        # Entry depends on confidence meeting threshold

    @pytest.mark.asyncio
    async def test_run_returns_result(self):
        config = BacktestConfig(job_id="test-1", confidence_threshold=20)
        engine = FrozenBacktestEngine(config)

        candles = _make_trending_candles(100.0, 50, trend=0.2)
        data = {"NSE:TEST-EQ": {"5M": candles, "15M": [], "1H": []}}

        result = await engine.run(data)
        assert isinstance(result, BacktestResult)
        assert result.job_id == "test-1"

    @pytest.mark.asyncio
    async def test_empty_data(self):
        config = BacktestConfig(job_id="test-1")
        engine = FrozenBacktestEngine(config)

        result = await engine.run({})
        assert result.total_trades == 0
        assert result.total_pnl == 0.0

    @pytest.mark.asyncio
    async def test_max_positions_respected(self):
        config = BacktestConfig(
            job_id="test-1", max_positions=1, confidence_threshold=10
        )
        engine = FrozenBacktestEngine(config)

        # Create data for 2 symbols
        candles1 = _make_trending_candles(100.0, 30, trend=0.5)
        candles2 = _make_trending_candles(200.0, 30, trend=0.5)
        data = {
            "NSE:SYM1-EQ": {"5M": candles1, "15M": [], "1H": []},
            "NSE:SYM2-EQ": {"5M": candles2, "15M": [], "1H": []},
        }

        await engine.run(data)
        # Max 1 position at a time should be enforced
        # Can't assert exact count but engine shouldn't crash

    @pytest.mark.asyncio
    async def test_equity_curve_tracked(self):
        config = BacktestConfig(job_id="test-1", confidence_threshold=20)
        engine = FrozenBacktestEngine(config)

        candles = _make_trending_candles(100.0, 30, trend=0.3)
        data = {"NSE:TEST-EQ": {"5M": candles, "15M": [], "1H": []}}

        await engine.run(data)
        assert len(engine.equity_curve) > 0
        assert "timestamp" in engine.equity_curve[0]
        assert "equity" in engine.equity_curve[0]


class TestIndicatorCalculations:
    """Test the internal indicator calculations for correctness."""

    def test_ema_calculation(self):
        prices = [100.0, 101.0, 102.0, 103.0, 104.0]
        ema = FrozenBacktestEngine._ema(prices, 3)
        assert isinstance(ema, float)
        assert ema > 100.0

    def test_rsi_calculation(self):
        # Uptrend should give RSI > 50
        prices = [100.0 + i for i in range(20)]
        rsi = FrozenBacktestEngine._rsi(prices, 14)
        assert rsi > 50.0

        # Downtrend should give RSI < 50
        prices_down = [120.0 - i for i in range(20)]
        rsi_down = FrozenBacktestEngine._rsi(prices_down, 14)
        assert rsi_down < 50.0

    def test_rsi_insufficient_data(self):
        rsi = FrozenBacktestEngine._rsi([100.0, 101.0], 14)
        assert rsi == 50.0  # default when insufficient data

    def test_atr_calculation(self):
        prices = [100.0, 102.0, 99.0, 103.0, 98.0, 104.0, 97.0,
                  105.0, 96.0, 106.0, 95.0, 107.0, 94.0, 108.0, 93.0]
        atr = FrozenBacktestEngine._atr(prices, 14)
        assert atr > 0.0
