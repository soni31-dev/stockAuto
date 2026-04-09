"""Tests for paper trading safety guard in TradingOrchestrator.

CRITICAL: Paper mode must NEVER call the FYERS API for order placement.
"""

import pytest
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

from backend.core.kill_switch import KillSwitchManager
from backend.core.pattern_detector import Direction, PatternResult
from backend.core.risk_manager import RiskManager
from backend.core.trading_orchestrator import TradingOrchestrator


def _make_pattern():
    return PatternResult(
        name="Hammer", direction=Direction.LONG, confidence=75,
        symbol="RELIANCE", timeframe="15M",
        timestamp=datetime(2026, 3, 7, 10, 0, tzinfo=timezone.utc),
        entry_price=Decimal("100"), stop_loss=Decimal("95"),
        max_exit_candles=6, pattern_type="REVERSAL",
    )


def _make_score():
    return MagicMock(final_score=75, confidence_level="HIGH", trade_allowed=True)


@pytest.fixture
def orchestrator():
    ks = KillSwitchManager()
    rm = RiskManager()
    orch = TradingOrchestrator(kill_switch=ks, risk_manager=rm)
    orch._running = True
    return orch


class TestPaperTradingGuard:

    @pytest.mark.asyncio
    async def test_paper_mode_never_calls_fyers(self, orchestrator):
        """When paper mode is on, the execute_order callback must NOT be called."""
        fyers_mock = AsyncMock()
        orchestrator.set_execute_order(fyers_mock)

        # Paper mode returns True
        orchestrator.set_check_paper_mode(AsyncMock(return_value=True))
        record_mock = AsyncMock()
        orchestrator.set_record_paper_trade(record_mock)

        await orchestrator._execute_trade(
            account_id="acct-1", symbol="RELIANCE", timeframe="15M",
            pattern=_make_pattern(), quantity=10, score=_make_score(),
        )

        fyers_mock.assert_not_called()
        record_mock.assert_called_once()

    @pytest.mark.asyncio
    async def test_live_mode_calls_fyers(self, orchestrator):
        """When paper mode is off, the execute_order callback IS called."""
        fyers_mock = AsyncMock()
        orchestrator.set_execute_order(fyers_mock)

        # Paper mode returns False
        orchestrator.set_check_paper_mode(AsyncMock(return_value=False))

        await orchestrator._execute_trade(
            account_id="acct-1", symbol="RELIANCE", timeframe="15M",
            pattern=_make_pattern(), quantity=10, score=_make_score(),
        )

        fyers_mock.assert_called_once()

    @pytest.mark.asyncio
    async def test_paper_mode_defaults_to_true_on_error(self, orchestrator):
        """If config check raises, default to paper mode for safety."""
        # Callback that raises
        orchestrator.set_check_paper_mode(AsyncMock(side_effect=RuntimeError("DB down")))

        result = await orchestrator._is_paper_trading_enabled()
        assert result is True

    @pytest.mark.asyncio
    async def test_paper_mode_defaults_to_true_when_no_callback(self, orchestrator):
        """If no callback is set, default to paper mode for safety."""
        result = await orchestrator._is_paper_trading_enabled()
        assert result is True

    @pytest.mark.asyncio
    async def test_paper_trade_records_data(self, orchestrator):
        """Paper trade should pass trade data to the record callback."""
        record_mock = AsyncMock()
        orchestrator.set_check_paper_mode(AsyncMock(return_value=True))
        orchestrator.set_record_paper_trade(record_mock)

        await orchestrator._execute_trade(
            account_id="acct-1", symbol="RELIANCE", timeframe="15M",
            pattern=_make_pattern(), quantity=10, score=_make_score(),
        )

        trade_data = record_mock.call_args[0][0]
        assert trade_data["symbol"] == "RELIANCE"
        assert trade_data["direction"] == "LONG"
        assert trade_data["quantity"] == 10
        assert trade_data["is_paper"] is True
        assert trade_data["status"] == "OPEN"
        assert trade_data["entry_price"] == 100.0
        assert trade_data["stop_loss"] == 95.0

    @pytest.mark.asyncio
    async def test_paper_trade_still_logs_audit(self, orchestrator):
        """Paper trades should still be logged to audit trail."""
        audit_mock = AsyncMock()
        orchestrator.set_audit_log(audit_mock)
        orchestrator.set_check_paper_mode(AsyncMock(return_value=True))
        orchestrator.set_record_paper_trade(AsyncMock())

        await orchestrator._execute_trade(
            account_id="acct-1", symbol="RELIANCE", timeframe="15M",
            pattern=_make_pattern(), quantity=10, score=_make_score(),
        )

        audit_mock.assert_called_once()
        call_kwargs = audit_mock.call_args[1]
        assert call_kwargs["event_type"] == "TRADE_ENTRY"
        assert "PAPER" in call_kwargs["reason"]
