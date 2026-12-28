"""Concurrency checks for the REVIEW_10 DB-down order journal."""

import asyncio
from datetime import datetime, timedelta

import pytest
from sqlalchemy import text

from backend.core.kill_switch import KillSwitchResult, audit_kill_switch_event
from backend.services import orders
from backend.database import get_async_session
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID
from tests.test_order_safety import DatabaseDown, alerts, world  # noqa: F401 (fixtures)

pytestmark = [pytest.mark.database, pytest.mark.usefixtures("long_shares_are_held")]


async def test_global_kill_switch_action_is_persisted_in_audit_log(world):
    async with get_async_session() as session:
        before = (await session.execute(text(
            "SELECT count(*) FROM audit_log WHERE event_type = 'KILL_SWITCH_ACTIVATED'"
        ))).scalar_one()
    await audit_kill_switch_event(KillSwitchResult(
        account_id="ALL", action="stop", scope="global"))
    async with get_async_session() as session:
        after = (await session.execute(text(
            "SELECT count(*) FROM audit_log WHERE event_type = 'KILL_SWITCH_ACTIVATED'"
        ))).scalar_one()
    assert after == before + 1


@pytest.mark.parametrize("count", [8])
async def test_concurrent_journals_keep_each_accounts_symbol_scope(world, monkeypatch, count):
    """Interleave the database send transition, then verify every durable SEND."""
    accounts = [ACCOUNT_ID] + [f"{i:08d}-1111-4111-8111-111111111111"
                               for i in range(1, count)]
    symbols = [f"NSE:SCOPE{i}-EQ" for i in range(count)]
    items = []
    for i, (account, symbol) in enumerate(zip(accounts, symbols)):
        payload = {"symbol": symbol, "qty": 1, "type": 2, "side": -1, "stopPrice": 0}
        tag = await orders.prepare(account, payload, orders.STOP_LOSS)
        items.append((account, symbol, tag, payload, client_for(FakeBroker())))

    original = orders.store.attempted
    all_waiting = asyncio.Event()
    arrivals = 0
    lock = asyncio.Lock()

    async def interleaved_attempt(tag):
        nonlocal arrivals
        await original(tag)
        async with lock:
            arrivals += 1
            if arrivals == count:
                all_waiting.set()
        await all_waiting.wait()

    monkeypatch.setattr(orders.store, "attempted", interleaved_attempt)
    results = await asyncio.gather(*(
        orders.send(client, account, payload, orders.STOP_LOSS, tag=tag, prepared=True)
        for account, symbol, tag, payload, client in items
    ))
    assert all(result.success for result in results)

    journal = orders._journaled()
    sends = {event[1]: (event[2], event[3]) for event in journal.events
             if event[0] == orders._SEND_ENTRY}
    assert {tag: sends[tag] for _, symbol, tag, _, _ in items} == {
        tag: (account, symbol) for account, symbol, tag, _, _ in items
    }
    assert all(orders.journal_in_doubt(account, symbol) is None
               for account, symbol, *_ in items)


async def test_clock_rollback_cannot_hide_a_live_send_from_db_down_fallback(world, monkeypatch):
    payload = {"symbol": "NSE:CLOCK-EQ", "qty": 1, "type": 3,
               "side": -1, "stopPrice": 98.0, "productType": "INTRADAY"}
    broker = FakeBroker("lost_after")
    client = client_for(broker)
    first_tag = await orders.prepare(ACCOUNT_ID, payload, orders.STOP_LOSS)
    broker.book_up = False
    real_datetime = orders.datetime

    class ClockSteppedBack(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return real_datetime.now(tz) - timedelta(days=1)

    monkeypatch.setattr(orders, "datetime", ClockSteppedBack)
    first = await orders.send(client, ACCOUNT_ID, payload, orders.STOP_LOSS,
                              tag=first_tag, prepared=True)
    monkeypatch.setattr(orders, "datetime", real_datetime)
    assert first.unknown and len(broker.working_stops) == 1

    # Prepare the second intended stop while the database is still available.
    second_tag = await orders.prepare(ACCOUNT_ID, payload, orders.STOP_LOSS)
    DatabaseDown(monkeypatch)
    second = await orders.send(client, ACCOUNT_ID, payload, orders.STOP_LOSS,
                               tag=second_tag, prepared=True)
    assert not second.success and len(broker.working_stops) == 1
