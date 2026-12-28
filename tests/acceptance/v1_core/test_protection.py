"""Decision 1. Entry switches must never turn off management of existing positions."""

import asyncio
import os
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI

from backend import main
from backend.api.routes import accounts, paper_trading as pt, system
from backend.core import crash_recovery, kill_switch, trading_orchestrator as jobs
from backend.core.risk_manager import RiskManager
from backend.database import get_async_session
from backend.services import loss_limit, orders, stop_watchdog, symbol_master
from backend.services.account_auth_manager import get_account_auth_manager
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID, SimulatedDay, paper_rows, reset_db
from tests.test_order_safety import MARKET, SYMBOL, positions
from tests.test_simulated_day import MARKET as CANDLES, _force_score

pytestmark = pytest.mark.database
KEY = "kill_switch_global_stop"


@pytest.fixture
async def restart(world, db_connection, monkeypatch, tmp_path):
    """Real application lifespan, local schema and jobs, no login, network or clock ticks."""
    # The server lock is machine-wide. Isolate it from other running worktrees.
    real_open = os.open

    def isolated_open(path, *args, **kwargs):
        if path == "/tmp/stock_automation_startup.lock":
            path = tmp_path / "startup.lock"
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(os, "open", isolated_open)
    auth = get_account_auth_manager()
    auth._managers[ACCOUNT_ID] = client_for(FakeBroker())
    monkeypatch.setattr(auth, "authenticate_account", AsyncMock(return_value=SimpleNamespace(success=True)))
    monkeypatch.setattr(main, "setup_logging", lambda: None)
    monkeypatch.setattr(symbol_master, "load_symbol_master", AsyncMock())
    monkeypatch.setattr(jobs.TradingOrchestrator, "is_market_open", lambda self: False)
    start = AsyncIOScheduler.start
    monkeypatch.setattr(AsyncIOScheduler, "start", lambda self: start(self, paused=True))

    def boot(app=None):
        monkeypatch.setattr(kill_switch, "_kill_switch_instance", None)
        # Exercise the job owner's lifespan after it is separated from HTTP.
        boot_worker = getattr(main, "worker_lifespan", main.lifespan)
        return boot_worker(app or FastAPI())

    active = await db_connection.fetchval("SELECT is_active FROM accounts WHERE id=$1", ACCOUNT_ID)
    await db_connection.execute("UPDATE accounts SET is_active=true WHERE id=$1", ACCOUNT_ID)
    old = await db_connection.fetchval(
        "SELECT parameter_value FROM system_config WHERE parameter_name=$1", KEY)
    try:
        yield boot
    finally:
        await db_connection.execute("UPDATE accounts SET is_active=$1 WHERE id=$2", active, ACCOUNT_ID)
        if old is None:
            await db_connection.execute("DELETE FROM system_config WHERE parameter_name=$1", KEY)
        else:
            await db_connection.execute(
                "UPDATE system_config SET parameter_value=$2 WHERE parameter_name=$1", KEY, old)


async def test_migration_provisions_switch(db_connection):
    """An upgraded database must have the switch even before the app first starts."""
    value = await db_connection.fetchval(
        "SELECT parameter_value FROM system_config WHERE parameter_name=$1", KEY)
    assert value in ("true", "false"), "no migrated kill_switch_global_stop row"
    root = Path(__file__).resolve().parents[3] / "database"
    assert any(KEY in f.read_text() for d in (root / "migrations", root / "schemas/migrations")
               for f in d.glob("*.sql")), "runtime seeding cannot replace a migration"


@pytest.mark.parametrize("scope", ["global", "account"])
async def test_kill_and_resume_survive_restart(restart, scope):
    """Exercise the real API handlers and a fresh switch instance after both transitions."""
    operations = ((system.trading_killall, system.trading_resumeall) if scope == "global"
                  else (accounts.kill_account_trading, accounts.resume_account_trading))
    for operation, expected in zip(operations, (True, False)):
        async with restart():
            before = asyncio.all_tasks()
            if scope == "global":
                await operation(username="admin")
            else:
                async with get_async_session() as db:
                    await operation(ACCOUNT_ID, username="admin", db=db)
            # Drain writes scheduled by this request without a timing assumption.
            await asyncio.gather(*(asyncio.all_tasks() - before))
        async with restart():
            assert kill_switch.get_kill_switch_manager().is_account_stopped(ACCOUNT_ID) is expected


@pytest.mark.parametrize("killed", [False, True], ids=["control", "killed"])
async def test_restart_starts_protection(restart, db_connection, open_pair, monkeypatch, killed):
    """Seed the saved state independently. Run the actual scheduled monitor and 15:20 job after restart."""
    broker = await open_pair(100)
    get_account_auth_manager()._managers.update(pt._get_all_fyers_clients())
    await db_connection.execute(
        "INSERT INTO system_config(parameter_name,parameter_value,data_type,category,default_value) "
        "VALUES ($1,$2,'bool','risk','false') ON CONFLICT(parameter_name) "
        "DO UPDATE SET parameter_value=excluded.parameter_value", KEY, str(killed).lower())
    recovery = crash_recovery.CrashRecoveryManager.run_startup_recovery
    called = []

    async def observed(self, *args, **kwargs):
        called.append(kwargs["accounts"])
        return await recovery(self, *args, **kwargs)

    monkeypatch.setattr(crash_recovery.CrashRecoveryManager, "run_startup_recovery", observed)
    watchdog = AsyncMock(wraps=stop_watchdog.check_stops)
    monkeypatch.setattr(stop_watchdog, "check_stops", watchdog)
    monkeypatch.setattr(jobs, "is_trading_day", lambda now: True)
    monkeypatch.setattr(jobs.TradingOrchestrator, "is_market_open", lambda self: True)
    monkeypatch.setattr(jobs, "datetime", SimpleNamespace(
        now=lambda tz: datetime(2026, 12, 10, 11, tzinfo=tz)))
    app = FastAPI()
    async with restart(app):
        assert app.state.kill_switch.is_account_stopped(ACCOUNT_ID) is killed
        assert called and ACCOUNT_ID in called[0]
        scheduler = app.state.orchestrator._scheduler
        assert scheduler and scheduler.running, "protective scheduler disabled at startup"
        monitor = scheduler.get_job("loss_limit")
        square = scheduler.get_job("auto_squareoff")
        assert monitor and square and scheduler.get_job("live_scan")
        assert "hour='15'" in str(square.trigger) and "minute='20'" in str(square.trigger)
        await monitor.func()
        assert any(call.args[0] == ACCOUNT_ID and call.kwargs.get("act", True)
                   for call in watchdog.await_args_list), "watchdog did not manage open position"
        await square.func()
        assert broker.net[SYMBOL] == 0 and not broker.working_stops
        assert all(p.status == "CLOSED" for p in await paper_rows() + await positions())


@pytest.mark.parametrize("switch", ["global", "account"])
async def test_manual_scan_cannot_bypass_kill(world, monkeypatch, switch):
    """A proven candidate must be refused even on a directly requested paper scan."""
    day = SimulatedDay(CANDLES)
    day.install(monkeypatch)
    _force_score(monkeypatch, 100)
    assert (await day.scan_at(11, 0))["trades_opened"] > 0
    await reset_db()
    ks = kill_switch.get_kill_switch_manager()
    if switch == "global":
        ks.stop_all()
    else:
        ks.stop_account(ACCOUNT_ID)
    result = await day.scan_at(11, 0)
    assert not result["errors"]
    assert not await paper_rows(), "kill allowed a new paper entry"


async def test_account_kill_does_not_liquidate(open_pair):
    """Killing one account leaves its open trade and protection in place."""
    broker = await open_pair(100)
    async with get_async_session() as db:
        await accounts.kill_account_trading(ACCOUNT_ID, username="admin", db=db)
    assert kill_switch.get_kill_switch_manager().is_account_stopped(ACCOUNT_ID)
    assert broker.net[SYMBOL] == 100 and len(broker.sent) == 2
    assert broker.working_stops[0]["stopPrice"] == 98


@pytest.mark.parametrize("switch", ["kill", "live_off"])
@pytest.mark.parametrize("price,remaining,stop", [
    (97.5, 0, None), (104, 0, None), (102, 50, 100), (103, 100, 99.5)
], ids=["stop", "target", "partial", "trail"])
async def test_switch_keeps_managing_both_modes(open_pair, monkeypatch, switch, price, remaining, stop):
    """Flip the switch AFTER entry, then exercise the scheduler's actual scan callback."""
    broker = await open_pair(price, partial=price == 102)
    ks = kill_switch.get_kill_switch_manager()
    if switch == "kill":
        ks.stop_all()
    else:
        async with get_async_session() as db:
            result = await pt.toggle_live_trading(username="admin", db=db)
            assert result["live_trading_enabled"] is False
    runner = jobs.TradingOrchestrator(ks, RiskManager())
    runner.set_run_live_scan(pt._execute_paper_scan)
    runner._running = True
    monkeypatch.setattr(runner, "is_market_open", lambda: True)
    await runner.run_live_scan()
    paper = [p for p in await paper_rows() if p.status == "OPEN"]
    live = [p for p in await positions() if p.status == "OPEN"]
    assert sum(p.quantity for p in paper) == remaining
    assert sum(p.quantity for p in live) == broker.net[SYMBOL] == remaining
    if remaining:
        [order] = broker.working_stops
        assert order["qty"] == remaining
        assert paper[0].stop_loss == live[0].sl_price == order["stopPrice"] == stop
    else:
        assert not broker.working_stops


@pytest.mark.parametrize("switch", ["kill", "live_off"])
async def test_switch_rejects_fresh_live_entry(live_enabled, switch):
    """Even an entry reaching the final order gate must respect the operator switch."""
    if switch == "kill":
        kill_switch.get_kill_switch_manager().stop_all()
    else:
        async with get_async_session() as db:
            await pt.toggle_live_trading(username="admin", db=db)
            assert not (await pt.load_preflight_config(db)).enabled
    broker = FakeBroker()
    await orders.send(client_for(broker), ACCOUNT_ID, MARKET, orders.ENTRY)
    assert not broker.sent


@pytest.mark.parametrize("action", ["loss_limit", "squareoff"])
async def test_protective_close_with_entries_disabled(open_pair, action):
    """A breached daily limit or the square-off closes both modes with entries disabled."""
    broker = await open_pair(88 if action == "loss_limit" else 100)
    async with get_async_session() as db:
        await pt.toggle_live_trading(username="admin", db=db)
    kill_switch.get_kill_switch_manager().stop_all()
    if action == "loss_limit":
        await loss_limit.check_loss_limits()
    else:
        await pt._execute_auto_squareoff()
    [paper], [live] = await paper_rows(), await positions()
    assert paper.status == live.status == "CLOSED"
    assert broker.net[SYMBOL] == 0 and not broker.working_stops
