"""A planned stop price is not a stop-loss. Only an order FYERS accepted is.

"Live": our records show a STOP_LOSS order for the position that FYERS
ACCEPTED and that isn't cancelled, filled, rejected or UNKNOWN.
"""

import pytest
from sqlalchemy import text

from backend.database import get_async_session
from backend.services import order_recovery, orders
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID
from tests.test_order_safety import alerts, close, enter, positions, world  # noqa: F401
from tests.test_review6 import api

pytestmark = pytest.mark.database


async def _status():
    [p] = (await api("GET", "/positions")).json()["positions"]
    unprotected = (await api("GET", "/orders/unprotected")).json()["positions"]
    return p, unprotected


async def test_an_accepted_stop_is_live(world):
    broker = FakeBroker()
    await enter(client_for(broker))
    p, unprotected = await _status()
    [stop] = broker.working_stops
    assert (p["stop_loss_live"], p["stop_loss_order_id"], p["sl_price"]) == (
        True, stop["id"], 98.0)
    assert unprotected == []


@pytest.mark.parametrize("status", [orders.UNKNOWN, orders.CANCELLED, orders.FILLED,
                                    orders.RESOLVED])
async def test_a_stop_in_any_other_state_is_not(world, status):
    await enter(client_for(FakeBroker()))
    async with get_async_session() as s:
        await s.execute(text("UPDATE order_intents SET status = :s "
                             "WHERE purpose = 'STOP_LOSS'"), {"s": status})
        await s.commit()
    p, [unprotected] = await _status()
    assert (p["stop_loss_live"], p["stop_loss_order_id"], p["sl_price"]) == (False, None, 98.0)
    assert unprotected["position_id"] == p["id"]


async def test_a_close_standing_in_as_the_exit_is_not_a_stop(world):
    broker = FakeBroker()
    client = client_for(broker)
    await enter(client)
    broker.pending_market = True
    assert await close(client) is False          # pending close: the position's exit order
    [row] = await positions()
    assert row.sl_order_id == broker.of_type(2)[-1]["id"]
    p, [unprotected] = await _status()
    assert p["stop_loss_live"] is False and unprotected["position_id"] == p["id"]


async def test_an_order_id_of_another_account_is_not_ours(world):
    await enter(client_for(FakeBroker()))
    async with get_async_session() as s:
        await s.execute(text("UPDATE order_intents SET account_id = 'someone-else' "
                             "WHERE purpose = 'STOP_LOSS'"))
        await s.commit()
    p, _ = await _status()
    assert p["stop_loss_live"] is False


async def test_unreadable_records_never_show_a_stop_as_live(world, monkeypatch):
    await enter(client_for(FakeBroker()))

    async def broken(pairs):
        raise RuntimeError("database down")
    monkeypatch.setattr(orders.store, "live_stops", broken)
    p = (await api("GET", "/positions")).json()["positions"][0]
    assert p["stop_loss_live"] is False


async def test_the_manual_preview_agrees(world):
    await enter(client_for(FakeBroker()))
    [row] = await positions()
    async with get_async_session() as s:
        await s.execute(text("UPDATE order_intents SET status = 'UNKNOWN' "
                             "WHERE purpose = 'STOP_LOSS'"))
        await s.commit()
    assert (await order_recovery.live_stop_ids([row]))[row.id] is None


async def test_each_position_is_listed_once_and_an_orphan_has_no_live_stop(world, monkeypatch):
    """FYERS' own row for a position we hold isn't listed again (it said "no
    stop-loss" beside ours); one we have no record of is, without a live stop."""
    from backend.api.routes import positions as route
    from tests.test_order_safety import SYMBOL
    await enter(client_for(FakeBroker()))

    def fyers_row(symbol):
        return route.PositionResponse(
            id=hash(symbol) % 1000, symbol=symbol, timeframe="BROKER", direction="LONG",
            entry_price=100.0, quantity=10, sl_price=0.0, status="ACTIVE",
            account_id=ACCOUNT_ID)
    monkeypatch.setattr(route, "_fetch_broker_positions",
                        lambda: [fyers_row(SYMBOL), fyers_row("NSE:ORPHAN-EQ")])
    rows = (await api("GET", "/positions")).json()["positions"]
    assert [(r["symbol"], r["timeframe"], r["stop_loss_live"]) for r in rows] == [
        (SYMBOL, "15M", True), ("NSE:ORPHAN-EQ", "BROKER", False)]
