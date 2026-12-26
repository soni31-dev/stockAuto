"""Decision 1. Acknowledged switches are durable and order dispatch respects them."""

from contextlib import AsyncExitStack
from unittest.mock import AsyncMock

from fastapi import FastAPI, HTTPException
import pytest
from sqlalchemy import text

from backend import main
from backend.api.routes import accounts, paper_trading as pt, system
from backend.core import kill_switch
from backend.database import get_async_session
from backend.services import orders
from tests.acceptance.v1_core.test_protection import restart  # noqa: F401
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID, paper_rows
from tests.test_order_safety import enter

pytestmark = pytest.mark.database


@pytest.mark.parametrize("scope", ["global", "account"])
async def test_kill_write_failure_is_reported(live_enabled, monkeypatch, scope):
    """A failed persistence attempt must reach the operator as a failure, even if alerted."""
    failed = []

    def fail_once():
        if not failed:
            failed.append(True)
            raise ConnectionError("test kill write unavailable")
        return get_async_session()

    monkeypatch.setattr(kill_switch, "get_async_session", fail_once)
    for name in ("audit_kill_switch_event", "notify_kill_switch_event"):
        monkeypatch.setattr(system if scope == "global" else accounts, name, AsyncMock())
    try:
        if scope == "global":
            result = await system.trading_killall(username="admin")
        else:
            async with get_async_session() as db:
                result = await accounts.kill_account_trading(ACCOUNT_ID, username="admin", db=db)
    except HTTPException as exc:
        assert failed and 400 <= exc.status_code < 600
    else:
        assert failed and result.get("success") is False, result


async def test_live_off_before_submission_wins(live_enabled, monkeypatch):
    """Commit OFF from a separate session while the entry is waiting to be journaled."""
    broker = FakeBroker()
    record = orders.store.record
    switched = []

    async def interleave(tag, account_id, symbol, purpose, *args, **kwargs):
        if purpose == orders.ENTRY:
            async with get_async_session() as db:
                await db.execute(text("UPDATE system_config SET parameter_value='false' "
                                      "WHERE parameter_name='live_trading_enabled'"))
                await db.commit()
            switched.append(len(broker.sent))
        return await record(tag, account_id, symbol, purpose, *args, **kwargs)

    monkeypatch.setattr(orders.store, "record", interleave)
    await enter(client_for(broker))
    assert switched == [0]
    assert not broker.sent, "live-off committed before the first broker call"


async def test_kill_before_paper_claim_wins(open_pair, monkeypatch):
    """A kill acknowledged while paper is planning must still stop its unsaved entry."""
    claim = pt._claim_signal
    killed = []

    async def interleave(mode, *args, **kwargs):
        if mode.startswith("PAPER"):
            result = await system.trading_killall(username="admin")
            killed.append(result["success"])
        return await claim(mode, *args, **kwargs)

    monkeypatch.setattr(pt, "_claim_signal", interleave)
    await open_pair(100, observe_mode="PAPER")
    assert killed == [True] and not await paper_rows()


@pytest.mark.parametrize("failure", ["database", "scheduler"])
async def test_one_startup_failure_cannot_disable_protection(restart, monkeypatch, failure):
    """Fail once. A supervisor restart or a second claimant must leave one active scheduler."""
    from backend.core.trading_orchestrator import TradingOrchestrator

    host, name = ((main, "get_async_session") if failure == "database" else
                  (TradingOrchestrator, "start_scheduler"))
    real = getattr(host, name)
    failures = []

    def once(*args, **kwargs):
        if not failures:
            failures.append(failure)
            raise ConnectionError("startup failure")
        return real(*args, **kwargs)

    monkeypatch.setattr(host, name, once)
    apps = [FastAPI(), FastAPI()]
    async with AsyncExitStack() as stack:
        try:
            await stack.enter_async_context(restart(apps[0]))
        except ConnectionError:
            pass  # a failed startup may exit so the supervisor can replace it
        await stack.enter_async_context(restart(apps[1]))
        running = [a.state.orchestrator._scheduler for a in apps
                   if hasattr(a.state, "orchestrator") and a.state.orchestrator._scheduler.running]
        assert failures == [failure] and len(running) == 1, "no unique protective scheduler"
        assert all(running[0].get_job(job) for job in ("live_scan", "loss_limit", "auto_squareoff"))
