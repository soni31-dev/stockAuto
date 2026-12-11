"""One confidence floor (MIN_CONFIDENCE, default 70) gates every trade path."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import ValidationError

from backend.core import live_preflight as lp
from backend.core.config import Settings, get_settings

IST = timezone(timedelta(hours=5, minutes=30))


def _settings(**kw):
    return Settings(_env_file=None, **kw)


def test_default_is_70_and_env_overrides(monkeypatch):
    monkeypatch.delenv("MIN_CONFIDENCE", raising=False)
    assert _settings().min_confidence == 70
    monkeypatch.setenv("MIN_CONFIDENCE", "75")
    assert _settings().min_confidence == 75


@pytest.mark.parametrize("bad", [-1, 101])
def test_out_of_range_rejected(bad):
    with pytest.raises(ValidationError):
        _settings(min_confidence=bad)


async def _preflight(score, monkeypatch):
    monkeypatch.setattr(lp, "fetch_today_realised_pnl", AsyncMock(return_value=0.0))
    return await lp.evaluate_preflight(
        None, account_id="a", candidate_confidence=score,
        candidate_position_value=1000, is_account_authenticated=True,
        is_kill_switch_active=False, config=lp.PreflightConfig(enabled=True),
        now=datetime(2026, 12, 10, 11, 0, tzinfo=IST),
    )


@pytest.mark.parametrize("score,allowed", [(69, False), (70, True), (71, True)])
async def test_live_gate_boundary(score, allowed, monkeypatch):
    assert (await _preflight(score, monkeypatch)).allowed is allowed


@pytest.mark.parametrize("stored,effective", [("65", 70), ("80", 80), ("junk", 70)])
async def test_stored_live_value_can_tighten_but_not_loosen(stored, effective):
    session = AsyncMock()
    result = MagicMock()
    result.fetchall.return_value = [
        SimpleNamespace(parameter_name="live_min_confidence", parameter_value=stored)]
    session.execute.return_value = result
    cfg = await lp.load_preflight_config(session)
    assert cfg.min_confidence == effective


@pytest.mark.parametrize("score,blocked", [(69, True), (70, False)])
async def test_orchestrator_pipeline_boundary(score, blocked, monkeypatch):
    from backend.core.kill_switch import KillSwitchManager
    from backend.core.risk_manager import RiskManager
    from backend.core.trading_orchestrator import TradingOrchestrator

    engine = MagicMock()
    engine.integrate.return_value = SimpleNamespace(
        final_score=score, trade_allowed=True, confidence_level="X")
    pattern = MagicMock()
    scanner = MagicMock()
    scanner.scan_timeframe.return_value = [SimpleNamespace(patterns=[pattern])]
    pfilter = MagicMock()
    pfilter.evaluate.return_value = SimpleNamespace(allowed=True, reason="")
    risk = MagicMock(spec=RiskManager)
    risk.calculate_position_size.return_value = SimpleNamespace(
        trade_allowed=False, block_reason="stop here")
    orch = TradingOrchestrator(KillSwitchManager(), risk, pattern_filter=pfilter,
                               dimension_engine=engine, scanner=scanner)
    orch._running = True
    orch._active_accounts = [SimpleNamespace(id="a", capital_amount=1)]
    pattern.entry_price, pattern.stop_loss = 100, 99
    monkeypatch.setattr(orch, "is_new_trade_allowed", lambda: True)
    await orch.on_candle_close("X", "15M", [])
    assert risk.calculate_position_size.called is (not blocked)


def test_settings_singleton_exposes_floor():
    assert get_settings().min_confidence >= 0
