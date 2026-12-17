"""The kill switch's audit record (migration 059), and that nothing about it can
unset the switch. REVIEW_10: a global event put "ALL" in a UUID column, so the
record was never written, and nobody was told."""

import pytest
from sqlalchemy import text

from backend.core.kill_switch import (
    KillSwitchResult, audit_kill_switch_event, get_kill_switch_manager,
)
from backend.database import get_async_session
from backend.services import orders
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID
from tests.test_order_safety import alerts, world  # noqa: F401 (fixtures)

pytestmark = pytest.mark.database

MARKET = {"symbol": "NSE:SIM-EQ", "qty": 1, "type": 2, "side": 1, "productType": "INTRADAY"}


async def last_row(event_type):
    async with get_async_session() as session:
        return (await session.execute(text(
            "SELECT account_id, scope, event_description FROM audit_log "
            "WHERE event_type = :t ORDER BY id DESC LIMIT 1"), {"t": event_type})).first()


async def test_a_global_stop_is_recorded_for_all_accounts(world):
    manager = get_kill_switch_manager()
    assert await audit_kill_switch_event(manager.stop_all()) is True
    account_id, scope, description = await last_row("KILL_SWITCH_ACTIVATED")
    assert account_id is None and scope == "ALL" and "ALL accounts" in description


async def test_a_global_resume_is_recorded_too(world):
    assert await audit_kill_switch_event(get_kill_switch_manager().resume_all()) is True
    account_id, scope, _ = await last_row("KILL_SWITCH_RESUMED")
    assert account_id is None and scope == "ALL"


async def test_an_account_stop_keeps_its_account(world):
    result = get_kill_switch_manager().stop_account(ACCOUNT_ID)
    assert await audit_kill_switch_event(result) is True
    account_id, scope, _ = await last_row("KILL_SWITCH_ACTIVATED")
    assert str(account_id) == ACCOUNT_ID and scope == "ACCOUNT"


async def test_scope_only_allows_all_or_account(world):
    async with get_async_session() as session:
        with pytest.raises(Exception):
            await session.execute(text(
                "INSERT INTO audit_log (event_type, event_description, scope) "
                "VALUES ('X', 'x', 'EVERYONE')"))


async def test_a_failed_audit_write_alerts_and_the_switch_stays_set(world, alerts, monkeypatch):
    async def broken(*a, **kw):
        raise RuntimeError("database is down")
    monkeypatch.setattr("backend.utils.audit.get_async_session", broken)
    manager = get_kill_switch_manager()
    result = manager.stop_all()
    assert await audit_kill_switch_event(result) is False
    assert any("audit record could not be written" in m for m in alerts)
    assert manager.is_account_stopped(ACCOUNT_ID)

    broker = FakeBroker()
    resp = await orders.send(client_for(broker), ACCOUNT_ID, {**MARKET}, orders.ENTRY)
    assert not resp.success and broker.sent == []


async def test_an_audit_that_raises_is_still_an_alert(world, alerts, monkeypatch):
    async def raising(*a, **kw):
        raise RuntimeError("boom")
    monkeypatch.setattr("backend.utils.audit.audit_trade_decision", raising)
    assert await audit_kill_switch_event(
        KillSwitchResult(account_id="ALL", action="stop", scope="global")) is False
    assert any("audit record could not be written" in m for m in alerts)
