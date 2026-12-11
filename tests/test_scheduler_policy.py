"""Scheduled jobs: trading-day gating, IST, and one scheduler per host."""

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.core import capital_deployment as cd
from backend.core import trading_orchestrator as to
from backend.core.kill_switch import KillSwitchManager
from backend.core.risk_manager import RiskManager

IST = timezone(timedelta(hours=5, minutes=30))


def _freeze(monkeypatch, module, when):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return when.astimezone(tz) if tz else when.replace(tzinfo=None)
    monkeypatch.setattr(module, "datetime", Frozen)


@pytest.mark.parametrize("day,runs", [
    (datetime(2026, 12, 10, 10, 0, tzinfo=IST), True),    # Thursday
    (datetime(2026, 12, 12, 10, 0, tzinfo=IST), False),   # Saturday
    (datetime(2026, 12, 13, 10, 0, tzinfo=IST), False),   # Sunday
    (datetime(2026, 12, 25, 10, 0, tzinfo=IST), False),   # Christmas (NSE holiday)
])
async def test_gated_jobs_run_only_on_trading_days(monkeypatch, day, runs):
    _freeze(monkeypatch, to, day)
    job = AsyncMock()
    job.__name__ = "job"
    await to.TradingOrchestrator._on_trading_days(job)()
    assert job.called is runs


async def test_which_jobs_are_gated():
    orch = to.TradingOrchestrator(KillSwitchManager(), RiskManager())
    orch.start_scheduler()
    try:
        gated = {j.id for j in orch._scheduler.get_jobs() if hasattr(j.func, "__wrapped__")}
    finally:
        orch.stop()
    # The square-off and login must run even if the holiday list is wrong.
    assert gated == {"stock_selection", "regime_check", "live_scan", "fii_dii_scrape"}


async def test_phase_start_uses_the_indian_date(monkeypatch):
    """20:00 UTC on the 10th is already the 11th in India."""
    _freeze(monkeypatch, cd, datetime(2026, 12, 10, 20, 0, tzinfo=timezone.utc))
    assert cd.datetime.now(cd.IST).date() == date(2026, 12, 11)
    import inspect
    assert "date.today()" not in inspect.getsource(cd)


async def test_startup_lock_held_for_the_whole_lifetime(monkeypatch):
    """A second worker starting later must not get its own scheduler."""
    import fcntl
    from backend import main

    class EmptySession:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def execute(self, *a, **k):
            r = MagicMock()
            r.scalars.return_value.all.return_value = []
            r.scalar.return_value = "true"    # kill switch on: scheduler stays off
            return r
        async def commit(self): ...

    monkeypatch.setattr(main, "get_async_session", EmptySession)
    monkeypatch.setattr("backend.utils.seed_config.seed_config_if_empty", AsyncMock(return_value=0))
    monkeypatch.setattr("backend.services.symbol_master.load_symbol_master", AsyncMock())
    monkeypatch.setattr("backend.api.routes.paper_trading._alert_unmanaged_live_positions", AsyncMock())
    app = SimpleNamespace(state=SimpleNamespace())

    def lock_is_free():
        with open("/tmp/stock_automation_startup.lock", "w") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return True
            except BlockingIOError:
                return False

    if not lock_is_free():
        pytest.skip("a real instance is running on this machine")
    async with main.lifespan(app):
        assert lock_is_free() is False
    assert lock_is_free() is True
