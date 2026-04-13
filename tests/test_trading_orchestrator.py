"""Tests for TradingOrchestrator (Fix 5).

Verifies the pipeline sequence, skip logging, multi-account iteration,
and kill switch integration.
"""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.core.kill_switch import KillSwitchManager
from backend.core.market_regime import MarketRegime
from backend.core.pattern_detector import (
    CandleData, Direction, PatternDetector, PatternResult,
)
from backend.core.risk_manager import RiskManager
from backend.core.trading_orchestrator import TradingOrchestrator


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


@pytest.fixture
def orchestrator():
    ks = KillSwitchManager()
    rm = RiskManager()
    orch = TradingOrchestrator(kill_switch=ks, risk_manager=rm)
    orch._running = True
    return orch


class TestOrchestratorInit:
    def test_creates_with_defaults(self):
        ks = KillSwitchManager()
        rm = RiskManager()
        orch = TradingOrchestrator(kill_switch=ks, risk_manager=rm)
        assert orch.pattern_detector is not None
        assert orch.dimension_engine is not None
        assert orch.scanner is not None
        assert orch.is_running is False

    @pytest.mark.asyncio
    async def test_start_stop_scheduler(self):
        ks = KillSwitchManager()
        rm = RiskManager()
        orch = TradingOrchestrator(kill_switch=ks, risk_manager=rm)
        orch.start_scheduler()
        assert orch.is_running is True
        assert orch._scheduler is not None
        orch.stop()
        assert orch.is_running is False
        assert orch._scheduler is None


class TestPipelineFlow:
    @pytest.mark.asyncio
    async def test_empty_candles_no_action(self, orchestrator):
        """No patterns from empty candles → no trades."""
        audit = AsyncMock()
        orchestrator.set_audit_log(audit)
        with patch.object(orchestrator, "is_new_trade_allowed", return_value=True):
            await orchestrator.on_candle_close("RELIANCE", "15M", [])
        audit.assert_not_called()

    @pytest.mark.asyncio
    async def test_kill_switch_blocks_trading(self, orchestrator):
        """Global kill switch should prevent any pipeline execution."""
        orchestrator.kill_switch.stop_all()
        audit = AsyncMock()
        orchestrator.set_audit_log(audit)
        candles = [_candle("100", "110", "90", "105")]
        with patch.object(orchestrator, "is_new_trade_allowed", return_value=True):
            await orchestrator.on_candle_close("RELIANCE", "15M", candles)
        audit.assert_not_called()

    @pytest.mark.asyncio
    async def test_per_account_kill_switch_skips_account(self, orchestrator):
        """Per-account kill switch should skip that account but log."""
        account = MagicMock()
        account.id = "acct-1"
        account.capital_amount = 500000
        orchestrator.set_active_accounts([account])
        orchestrator.kill_switch.stop_account("acct-1")

        audit = AsyncMock()
        orchestrator.set_audit_log(audit)

        # Create a pattern that would match
        mock_pattern = PatternResult(
            name="Hammer", direction=Direction.LONG, confidence=70,
            symbol="RELIANCE", timeframe="15M",
            timestamp=datetime(2026, 3, 7, 10, 0, tzinfo=timezone.utc),
            entry_price=Decimal("100"), stop_loss=Decimal("95"),
            max_exit_candles=6, pattern_type="REVERSAL",
        )

        with patch.object(orchestrator.scanner, "scan_timeframe") as mock_scan:
            mock_sr = MagicMock()
            mock_sr.patterns = (mock_pattern,)
            mock_scan.return_value = [mock_sr]
            with patch.object(orchestrator.pattern_filter, "evaluate") as mock_filter:
                mock_filter.return_value = MagicMock(allowed=True)
                with patch.object(orchestrator.dimension_engine, "integrate") as mock_dim:
                    mock_dim.return_value = MagicMock(
                        trade_allowed=True, final_score=75,
                        confidence_level="HIGH",
                    )
                    with patch.object(orchestrator, "is_new_trade_allowed", return_value=True):
                        await orchestrator.on_candle_close("RELIANCE", "15M", [_candle("100", "110", "90", "105")])

        # Should have logged a skip with KILL_SWITCH_ACTIVE reason
        assert audit.called
        call_kwargs = audit.call_args[1]
        assert call_kwargs["reason"] == "KILL_SWITCH_ACTIVE"
        assert call_kwargs["trade_executed"] is False

    @pytest.mark.asyncio
    async def test_regime_filter_blocks_pattern(self, orchestrator):
        """Patterns rejected by regime filter should be logged as skipped."""
        audit = AsyncMock()
        orchestrator.set_audit_log(audit)

        mock_pattern = PatternResult(
            name="Hammer", direction=Direction.LONG, confidence=70,
            symbol="RELIANCE", timeframe="15M",
            timestamp=datetime(2026, 3, 7, 10, 0, tzinfo=timezone.utc),
            entry_price=Decimal("100"), stop_loss=Decimal("95"),
        )

        with patch.object(orchestrator.scanner, "scan_timeframe") as mock_scan:
            mock_sr = MagicMock()
            mock_sr.patterns = (mock_pattern,)
            mock_scan.return_value = [mock_sr]
            with patch.object(orchestrator.pattern_filter, "evaluate") as mock_filter:
                mock_filter.return_value = MagicMock(allowed=False, reason="RANGING_ONLY_REVERSAL")
                with patch.object(orchestrator, "is_new_trade_allowed", return_value=True):
                    await orchestrator.on_candle_close("RELIANCE", "15M", [_candle("100", "110", "90", "105")])

        assert audit.called
        call_kwargs = audit.call_args[1]
        assert "REGIME_FILTER" in call_kwargs["reason"]

    @pytest.mark.asyncio
    async def test_low_confidence_blocks_trade(self, orchestrator):
        """Score below threshold should skip trade."""
        audit = AsyncMock()
        orchestrator.set_audit_log(audit)

        mock_pattern = PatternResult(
            name="Hammer", direction=Direction.LONG, confidence=40,
            symbol="RELIANCE", timeframe="15M",
            timestamp=datetime(2026, 3, 7, 10, 0, tzinfo=timezone.utc),
            entry_price=Decimal("100"), stop_loss=Decimal("95"),
        )

        with patch.object(orchestrator.scanner, "scan_timeframe") as mock_scan:
            mock_sr = MagicMock()
            mock_sr.patterns = (mock_pattern,)
            mock_scan.return_value = [mock_sr]
            with patch.object(orchestrator.pattern_filter, "evaluate") as mock_filter:
                mock_filter.return_value = MagicMock(allowed=True)
                with patch.object(orchestrator.dimension_engine, "integrate") as mock_dim:
                    mock_dim.return_value = MagicMock(
                        trade_allowed=False, final_score=45,
                        confidence_level="NO_TRADE",
                    )
                    with patch.object(orchestrator, "is_new_trade_allowed", return_value=True):
                        await orchestrator.on_candle_close("RELIANCE", "15M", [_candle("100", "110", "90", "105")])

        assert audit.called
        call_kwargs = audit.call_args[1]
        assert "LOW_CONFIDENCE" in call_kwargs["reason"]


class TestAutoSquareOff:
    @pytest.mark.asyncio
    async def test_auto_square_off_calls_callback(self, orchestrator):
        squareoff_mock = AsyncMock()
        orchestrator.set_auto_square_off(squareoff_mock)

        await orchestrator.auto_square_off()

        squareoff_mock.assert_called_once()

    @pytest.mark.asyncio
    async def test_auto_square_off_handles_errors(self, orchestrator):
        squareoff_mock = AsyncMock(side_effect=Exception("DB down"))
        orchestrator.set_auto_square_off(squareoff_mock)

        # Should not raise
        await orchestrator.auto_square_off()
        squareoff_mock.assert_called_once()

    @pytest.mark.asyncio
    async def test_auto_square_off_no_callback(self, orchestrator):
        # No callback set — should not raise
        await orchestrator.auto_square_off()


class TestStockSelection:
    @pytest.mark.asyncio
    async def test_stock_selection_calls_callback(self, orchestrator):
        sel_mock = AsyncMock()
        orchestrator.set_run_stock_selection(sel_mock)
        await orchestrator.run_stock_selection()
        sel_mock.assert_called_once()

    @pytest.mark.asyncio
    async def test_stock_selection_handles_errors(self, orchestrator):
        sel_mock = AsyncMock(side_effect=Exception("no data"))
        orchestrator.set_run_stock_selection(sel_mock)
        await orchestrator.run_stock_selection()  # Should not raise

    @pytest.mark.asyncio
    async def test_stock_selection_no_callback(self, orchestrator):
        await orchestrator.run_stock_selection()  # Should not raise


class TestRegimeCheck:
    @pytest.mark.asyncio
    async def test_regime_check_updates_regime(self, orchestrator):
        from backend.core.market_regime import MarketRegime
        regime_mock = AsyncMock(return_value=MarketRegime.TRENDING)
        orchestrator.set_run_regime_check(regime_mock)
        with patch.object(orchestrator, "is_market_open", return_value=True):
            await orchestrator.run_regime_check()
        regime_mock.assert_called_once()
        assert orchestrator._current_regime == MarketRegime.TRENDING

    @pytest.mark.asyncio
    async def test_regime_check_skips_outside_market(self, orchestrator):
        regime_mock = AsyncMock()
        orchestrator.set_run_regime_check(regime_mock)
        with patch.object(orchestrator, "is_market_open", return_value=False):
            await orchestrator.run_regime_check()
        regime_mock.assert_not_called()


class TestFIIDIIScrape:
    @pytest.mark.asyncio
    async def test_fii_dii_calls_callback(self, orchestrator):
        fii_mock = AsyncMock()
        orchestrator.set_run_fii_dii(fii_mock)
        await orchestrator.run_fii_dii_scrape()
        fii_mock.assert_called_once()

    @pytest.mark.asyncio
    async def test_fii_dii_handles_errors(self, orchestrator):
        fii_mock = AsyncMock(side_effect=Exception("NSE down"))
        orchestrator.set_run_fii_dii(fii_mock)
        await orchestrator.run_fii_dii_scrape()  # Should not raise


class TestRegimeUpdate:
    def test_update_regime(self, orchestrator):
        assert orchestrator._current_regime == MarketRegime.NEUTRAL
        orchestrator.update_regime(MarketRegime.TRENDING)
        assert orchestrator._current_regime == MarketRegime.TRENDING

    def test_update_regime_logs_change(self, orchestrator, caplog):
        import logging
        with caplog.at_level(logging.INFO):
            orchestrator.update_regime(MarketRegime.VOLATILE)
        assert "Market regime changed" in caplog.text


class TestMarketHours:
    def test_is_market_open_static(self):
        # Just verify it returns a bool without error
        result = TradingOrchestrator.is_market_open()
        assert isinstance(result, bool)

    def test_is_new_trade_allowed_static(self):
        result = TradingOrchestrator.is_new_trade_allowed()
        assert isinstance(result, bool)
