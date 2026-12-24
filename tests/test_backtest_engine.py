"""Tests for frozen backtest engine.

Story 15.2: Frozen Logic Engine with Zero Lookahead Bias
"""

import pytest

from backend.core.backtest_engine import (
    BacktestConfig,
    BacktestResult,
    FrozenBacktestEngine,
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
