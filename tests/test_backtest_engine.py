"""Tests for frozen backtest engine.

Story 15.2: Frozen Logic Engine with Zero Lookahead Bias
"""

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from backend.api.routes.paper_trading import _new_paper_position
from backend.core.backtest_engine import (
    IST,
    BacktestConfig,
    BacktestResult,
    FrozenBacktestEngine,
    _Market,
)
from backend.core.trading_settings import parse_settings
from tests.market_sim import SETTINGS


class TestFrozenBacktestEngine:
    """What the replay needs; its parity with paper is tests/acceptance/v1_core."""

    @pytest.mark.asyncio
    async def test_empty_data(self):
        config = BacktestConfig(job_id="test-1", settings=parse_settings(SETTINGS))
        result = await FrozenBacktestEngine(config).run({})
        assert isinstance(result, BacktestResult)
        assert result.job_id == "test-1"
        assert result.total_trades == 0
        assert result.total_pnl == 0.0

    @pytest.mark.asyncio
    async def test_needs_the_accounts_settings(self):
        with pytest.raises(ValueError, match="trading settings"):
            await FrozenBacktestEngine(BacktestConfig(job_id="test-1")).run({})


@pytest.mark.parametrize("opening,low,high,rest", [
    (100, 99.5, 105, "STOP_LOSS"),     # back through breakeven and on to the target: stop
    (100.5, 101, 105, "TARGET_2R"),
    (100.5, 101, 103, None),           # half sold, the rest still held
])
def test_half_at_1r_inside_a_candle(opening, low, high, rest):
    at = datetime(2026, 12, 28, 11, tzinfo=IST)
    market = _Market({"X": {"5M": [dict(
        timestamp=at, open=opening, high=high, low=low, close=101, volume=1)]}})
    market.now = at + timedelta(seconds=299)
    engine = FrozenBacktestEngine(BacktestConfig(job_id="x"))
    engine.add(_new_paper_position(
        "backtest", SimpleNamespace(partial_exit_1r=True, target_r=2, trailing_enabled=False),
        SimpleNamespace(quantity=100, entry=100, stop=98, target=104),
        "X", "5M", "LONG", "p", 90))

    engine._walk_range(market)

    kept, half = engine.positions
    assert (half.quantity, half.exit_reason, half.exit_price) == (50, "PARTIAL_1R", 102)
    assert (kept.quantity, kept.exit_reason, kept.stop_loss) == (50, rest, 100)
