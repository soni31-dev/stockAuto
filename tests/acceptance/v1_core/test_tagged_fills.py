"""Decision 2. Only executed shares attributable to our tags may be managed."""

from copy import deepcopy
from unittest.mock import Mock

import pytest
from sqlalchemy import select

from backend.api.routes import paper_trading as pt
from backend.database import get_async_session
from backend.models.position import Position
from backend.services import orders
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID
from tests.test_order_safety import MARKET, SYMBOL, enter, positions, recover

pytestmark = pytest.mark.database


@pytest.fixture
def account(live_enabled, monkeypatch):
    """Expose the same broker to placement, recovery and the scheduled close."""
    broker = FakeBroker()
    client = client_for(broker)
    broker.cancel_order = Mock(wraps=broker.cancel_order)
    monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: client})
    return broker, client


async def test_strategy_cannot_offset_manual_short(open_pair):
    """An untagged short appears after the scan loaded its book. No offsetting buy."""
    def short(broker):
        broker._accept(dict(MARKET, side=-1, qty=7))

    broker, placed = await open_pair(102, observe_mode="LIVE", before_live=short)
    assert not broker.sent and broker.net[SYMBOL] == -7, broker.sent
    assert not placed and not await positions()


async def test_pending_buy_cannot_borrow_manual_shares(account):
    """Ten manual shares cannot back a stop for an accepted buy with zero filled."""
    broker, client = account
    broker._accept(MARKET)
    broker.pending_market = True
    await enter(client)
    assert not await positions() and not broker.of_type(3), broker.orders
    assert broker.net[SYMBOL] == 10
    assert all(o["side"] == 1 for o in broker.sent)


async def test_lost_entry_never_adopts_or_sells_manual_holding(account, world):
    """No matching fill ever arrives. Check adoption before square-off and every order after."""
    broker, client = account
    broker.answers = ["lost_before"]
    assert (await enter(client)).error_code == "ENTRY_UNKNOWN"
    broker._accept(dict(MARKET, qty=7))
    before = deepcopy(broker.orders)
    world.clear()
    await recover(client)
    adopted = await positions()
    await pt._execute_auto_squareoff()
    assert (len(adopted), broker.net[SYMBOL], len(broker.sent)) == (0, 7, 1), broker.sent
    assert broker.orders == before and not broker.modified
    broker.cancel_order.assert_not_called()
    assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)
    assert any(SYMBOL in message for message in world)


@pytest.mark.parametrize("evidence", ["absent", "untagged", "foreign", "unavailable"])
async def test_open_record_and_orderbook_are_not_fill_proof(account, monkeypatch, evidence):
    """Even with an OPEN row and matching order book, absence of trade proof forbids action."""
    broker, client = account
    assert (await enter(client)).success
    trade = broker.tradebook()["tradeBook"][0]
    assert trade["orderTag"].startswith("1:SA")
    answer = {
        "absent": {"s": "ok", "tradeBook": []},
        "untagged": {"s": "ok", "tradeBook": [dict(trade, orderTag="2:Untagged")]},
        "foreign": {"s": "ok", "tradeBook": [dict(trade, orderTag="1:SA" + "f" * 24)]},
        "unavailable": {"s": "error"},
    }[evidence]
    before = deepcopy(broker.orders)
    with monkeypatch.context() as patch:
        patch.setattr(broker, "tradebook", lambda data=None: answer)
        await pt._execute_auto_squareoff()
    assert broker.orders == before and len(broker.sent) == 2
    assert broker.net[SYMBOL] == 10 and not broker.modified
    broker.cancel_order.assert_not_called()
    # The hold must end when FYERS can prove ownership again.
    await pt._execute_auto_squareoff()
    assert broker.net[SYMBOL] == 0


async def test_only_net_tagged_fills_can_be_closed(account, monkeypatch):
    """Two fills of our buy, an earlier tagged sell and manual shares share one symbol."""
    broker, client = account
    assert (await enter(client)).success
    async with get_async_session() as session:
        row = (await session.execute(select(Position))).scalar_one()
        await pt._close_live_position(client, row, "PARTIAL_1R", 102, session, part=5)
    assert broker.net[SYMBOL] == 5
    broker._accept(dict(MARKET, qty=8))
    # A stale local quantity must not authorise the five shares already sold.
    async with get_async_session() as session:
        row = (await session.execute(select(Position))).scalar_one()
        row.quantity = 10
        await session.commit()
    tradebook = broker.tradebook

    def split_buy(data=None):
        buy, *rest = tradebook()["tradeBook"]
        fills = [dict(buy, tradedQty=6, tradeNumber="1"),
                 dict(buy, tradedQty=4, tradeNumber="2"), *rest]
        return {"s": "ok", "tradeBook": fills}

    monkeypatch.setattr(broker, "tradebook", split_buy)
    await pt._execute_auto_squareoff()
    sells = [o["qty"] for o in broker.of_type(2) if o["side"] == -1]
    assert sells == [5, 5] and broker.net[SYMBOL] == 8, sells


async def test_stale_close_cannot_sell_reopened_manual_position(account):
    """Two readers of one OPEN row. The second resumes after the first close is terminal."""
    broker, client = account
    assert (await enter(client)).success
    async with get_async_session() as a, get_async_session() as b:
        first = (await a.execute(select(Position))).scalar_one()
        stale = (await b.execute(select(Position))).scalar_one()
        assert await pt._close_live_position(client, first, "MANUAL_CLOSE", None, a)
        assert broker.net[SYMBOL] == 0
        broker._accept(dict(MARKET, qty=7))
        before = deepcopy(broker.orders)
        await pt._close_live_position(client, stale, "TARGET", 104, b)
    assert broker.net[SYMBOL] == 7 and broker.orders == before, broker.orders
    assert len(broker.sent) == 3 and broker.cancel_order.call_count == 1


async def test_filled_order_without_trade_cannot_establish_ownership(account, monkeypatch):
    """A filled order row can arrive before trades. Do not infer fills from net or status."""
    broker, client = account
    with monkeypatch.context() as patch:
        patch.setattr(broker, "tradebook", lambda data=None: {"s": "ok", "tradeBook": []})
        await enter(client)
        assert broker.net[SYMBOL] == 10
        await recover(client)
        assert not await positions() and not broker.working_stops
        assert len(broker.sent) == 1
    await recover(client)
    [live] = await positions()
    [stop] = broker.working_stops
    assert live.quantity == stop["qty"] == 10


@pytest.mark.parametrize("operation", ["cancel", "modify"])
async def test_manual_stop_is_read_only_at_order_boundary(account, operation):
    """Even a stale or mistaken command must never reach FYERS for a manual stop."""
    broker, client = account
    broker._accept(MARKET)
    stop = broker._accept(dict(MARKET, type=3, side=-1, stopPrice=98))
    before = deepcopy(broker.orders)
    if operation == "cancel":
        await orders.cancel(client, ACCOUNT_ID, stop["id"], "stale close")
    else:
        await orders.modify_stop(client, ACCOUNT_ID, stop["id"], 99)
    broker.cancel_order.assert_not_called()
    assert not broker.modified and broker.orders == before
