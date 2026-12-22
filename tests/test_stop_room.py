"""Working stop-losses never exceed what is held (REVIEW_16).

Three parts: the check made before a stop-loss is placed or changed, the sweep that
cancels what does not fit, and the one new stop that follows an oversized one.
"""

import ast
from pathlib import Path

import pytest

from backend.api.routes import paper_trading as pt
from backend.services import orders, stop_watchdog
from tests.fake_broker import client_for
from tests.market_sim import ACCOUNT_ID
from tests.test_order_safety import (  # noqa: F401
    SYMBOL, alerts, enter, positions, recover, world,
)
from tests.test_stop_limit import (
    STRAY, StopLimitBroker, fresh_state, only_position, opened, put_stop, set_held,  # noqa: F401
    watch,
)


async def cycle(client, times=1):
    for _ in range(times):
        await stop_watchdog.check_stops(ACCOUNT_ID, client, {SYMBOL: 100.0})


def working(broker, symbol=SYMBOL):
    return [o for o in broker.orders
            if o["symbol"] == symbol and o["type"] in (3, 4) and o["status"] == 6]


def covered(broker, symbol=SYMBOL):
    return sum(o["qty"] - o["filledQty"] for o in working(broker, symbol))


def sl(qty, side=-1, trigger=97.0):
    return {"symbol": SYMBOL, "qty": qty, "side": side, "type": 3, "stopPrice": trigger,
            "limitPrice": 0, "productType": "INTRADAY", "validity": "DAY",
            "disclosedQty": 0, "offlineOrder": False}


def no_trade_book(broker):
    broker.tradebook = lambda data=None: {"s": "error", "message": "down"}


def test_every_stop_loss_is_sent_through_the_check():
    """`orders.send` itself does not count the stops, so nothing may send one through it."""
    found = []
    for path in Path("backend").rglob("*.py"):
        if path.name == "orders.py":
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "send" \
                    and getattr(node.func.value, "id", "") == "orders":
                text = ast.unparse(node)
                if "orders.CLOSE" not in text and "orders.ENTRY" not in text:
                    found.append(f"{path}:{node.lineno}: {text}")
    assert found == []


@pytest.mark.database
class TestTheSweepNeverLeavesMoreStopThanShares:
    async def test_review_16_an_extra_stop_while_positions_lag(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        own = broker.stop()
        extra = put_stop(broker, SYMBOL, side=-1, qty=10, trigger=97.0)
        broker.net.pop(SYMBOL)
        await cycle(client)
        assert extra["status"] == 1 and own["status"] == 6      # the position's own is kept
        assert covered(broker) == 10
        assert any("is for 10" in a for a in watch)

    async def test_several_extras(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        for qty in (4, 10, 3):
            put_stop(broker, SYMBOL, side=-1, qty=qty)
        await cycle(client, 2)
        assert covered(broker) == 10

    async def test_extras_that_fit_are_kept(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        broker.stop()["qty"] = 6
        extra = put_stop(broker, SYMBOL, side=-1, qty=4)
        await cycle(client, 2)
        assert extra["status"] == 6 and covered(broker) == 10

    async def test_ours_goes_when_the_users_already_covers_it(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        own = broker.stop()
        mine = put_stop(broker, SYMBOL, side=-1, qty=10, tag=None)
        await cycle(client, 2)
        assert own["status"] == 1 and mine["status"] == 6
        assert working(broker) == [mine]                 # and nothing was put beside it
        assert not any("placed by hand" in a for a in watch)

    async def test_the_users_alone_too_large_is_only_alerted(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        own = broker.stop()
        mine = [put_stop(broker, SYMBOL, side=-1, qty=8, tag=None) for _ in range(2)]
        await cycle(client, 2)
        assert own["status"] == 1
        assert [o["status"] for o in mine] == [6, 6]
        assert any("placed by hand" in a and "nothing was changed" in a for a in watch)

    async def test_no_quantity_cancel_without_the_trade_book(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        extra = put_stop(broker, SYMBOL, side=-1, qty=10)
        no_trade_book(broker)
        await cycle(client, 3)
        assert extra["status"] == 6 and covered(broker) == 20
        assert any("trade book can't be read to confirm" in a for a in watch)


@pytest.mark.database
class TestOneNewStopAfterAnOversizedOne:
    async def partly_sold(self, monkeypatch):
        """10 bought, 4 sold outside the app; the stop is still for 10."""
        broker, client = await opened(monkeypatch)
        old = broker.stop()
        set_held(broker, 6)
        return broker, client, old

    async def test_cancelled_then_one_stop_for_what_is_held(self, world, watch, monkeypatch):
        broker, client, old = await self.partly_sold(monkeypatch)
        await cycle(client, 3)
        assert old["status"] == 1
        [new] = working(broker)
        assert (new["qty"], new["side"], new["stopPrice"]) == (6, -1, old["stopPrice"])
        assert (await only_position()).sl_order_id == new["id"]
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is None      # FYERS shows it covered
        assert any("a new one for 6" in a for a in watch)

    async def nothing_new(self, broker, client):
        sent = len(broker.sent)
        await cycle(client, 3)
        assert len(broker.sent) == sent and working(broker) == []

    async def test_filled_during_the_cancel(self, world, watch, monkeypatch):
        broker, client, _ = await self.partly_sold(monkeypatch)
        broker.race_on_cancel = True
        await self.nothing_new(broker, client)
        assert (await orders.get_hold(ACCOUNT_ID, SYMBOL)).state == orders.REVERSED

    async def test_cancel_not_confirmed(self, world, watch, monkeypatch):
        broker, client, old = await self.partly_sold(monkeypatch)
        broker.cancel_order = lambda data: {"s": "ok"}              # acknowledged, not done
        monkeypatch.setattr(orders, "_CANCEL_POLL_SECONDS", 0)
        from backend.core.config import get_settings
        monkeypatch.setattr(get_settings(), "order_cancel_confirm_seconds", 0)
        sent = len(broker.sent)
        await cycle(client)
        assert old["status"] == 6 and len(broker.sent) == sent
        assert (await orders.get_hold(ACCOUNT_ID, SYMBOL)).state == orders.OVERSIZED

    async def test_trade_book_gone_after_the_cancel(self, world, watch, monkeypatch):
        broker, client, old = await self.partly_sold(monkeypatch)
        real = broker.tradebook
        broker.tradebook = lambda data=None: (
            real() if old["status"] == 6 else {"s": "error"})
        await self.nothing_new(broker, client)
        assert (await orders.get_hold(ACCOUNT_ID, SYMBOL)).state == orders.NO_STOP
        assert (await only_position()).sl_order_id is None
        assert any("have NO STOP-LOSS" in a for a in watch)

    async def test_not_beside_the_users_own(self, world, watch, monkeypatch):
        broker, client, old = await self.partly_sold(monkeypatch)
        mine = put_stop(broker, SYMBOL, side=-1, qty=2, tag=None)
        sent = len(broker.sent)
        await cycle(client, 2)
        assert old["status"] == 1 and working(broker) == [mine] and len(broker.sent) == sent

    async def test_a_rejected_new_one_leaves_the_banner(self, world, watch, monkeypatch):
        broker, client, _ = await self.partly_sold(monkeypatch)
        broker.answers = ["reject"]
        sent = len(broker.sent)
        await cycle(client, 3)
        assert len(broker.sent) == sent + 1 and working(broker) == []   # ONE try
        assert (await orders.get_hold(ACCOUNT_ID, SYMBOL)).state == orders.NO_STOP


@pytest.mark.database
class TestTheCheckBeforePlacing:
    async def refused(self, broker, client, order, why):
        sent = len(broker.sent)
        resp = await orders.send_stop(client, ACCOUNT_ID, order)
        assert resp.status == orders.NO_ROOM and why in resp.message
        assert len(broker.sent) == sent

    async def test_beside_a_stop_that_already_covers(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        await self.refused(broker, client, sl(1), "would cover 11")
        assert any("NOT sent" in a for a in world)

    async def test_more_than_the_trade_book_shows_with_positions_lagging(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        broker.stop()["status"] = 1
        set_held(broker, 6)
        broker.net[SYMBOL] = 10                              # positions have not caught up
        await self.refused(broker, client, sl(10), "only 6")
        assert (await orders.send_stop(client, ACCOUNT_ID, sl(6))).success

    @pytest.mark.parametrize("book", ["trade", "order"])
    async def test_a_book_that_cannot_be_read(self, world, watch, monkeypatch, book):
        broker, client = await opened(monkeypatch)
        broker.stop()["status"] = 1
        if book == "trade":
            no_trade_book(broker)
        else:
            broker.orderbook = lambda data=None: {"s": "error"}
        await self.refused(broker, client, sl(10), "can't be read")

    async def test_a_stop_that_would_open_a_position(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        await self.refused(broker, client, {**sl(5), "symbol": STRAY}, "only 0")
        await self.refused(broker, client, sl(1, side=1, trigger=103.0), "only 0")

    async def test_restore_after_a_rejection(self, world, watch, monkeypatch):
        from backend.services.order_recovery import restore_stop_after_rejection
        broker, client = await opened(monkeypatch)
        sent = len(broker.sent)
        assert await restore_stop_after_rejection(
            client, ACCOUNT_ID, SYMBOL, "LONG", 98.0, why="test") is None
        assert len(broker.sent) == sent

    async def test_a_trigger_is_not_moved_while_stops_exceed_the_shares(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        stop_id = broker.stop()["id"]
        put_stop(broker, SYMBOL, side=-1, qty=10)
        change = await orders.modify_stop(client, ACCOUNT_ID, stop_id, 99.0)
        assert not change.success and "would cover 20" in change.message
        assert broker.modified == []

    async def test_a_trigger_is_moved_when_they_fit(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        assert (await orders.modify_stop(client, ACCOUNT_ID, broker.stop()["id"], 99.0)).success

    async def test_the_entry_stop_beside_the_users_own_closes_nothing(
            self, world, watch, monkeypatch):
        """A stop is working already: an exit beside it could sell twice."""
        broker = StopLimitBroker()
        put_stop(broker, SYMBOL, side=-1, qty=10, tag=None)
        client = client_for(broker)
        monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: client})
        result = await enter(client)
        assert result.success and result.sl_order_id is None
        assert [o["type"] for o in broker.orders] == [4, 2]      # the user's, and our entry
        [position] = await positions()
        assert position.sl_order_id is None

    async def test_the_entry_stop_waits_for_the_trade_book(self, world, watch, monkeypatch):
        broker = StopLimitBroker()
        real, reads = broker.tradebook, []

        def slow(data=None):
            reads.append(1)
            return {"s": "ok", "tradeBook": []} if len(reads) < 3 else real()
        broker.tradebook = slow
        monkeypatch.setattr(broker, "positions", lambda: {"s": "ok", "netPositions": []})
        result = await enter(client_for(broker))
        assert result.success and result.sl_order_id


def entry_fills_only(broker, filled):
    """The market entry stays working with ``filled`` of its 10 filled so far."""
    broker.pending_market = True
    real = broker._accept

    def accept(data):
        order = real(data)
        if data["type"] == 2 and data["side"] == 1:
            order["filledQty"] = filled
            broker.net[data["symbol"]] = filled
        return order
    broker._accept = accept


def entries(broker):
    return [o for o in broker.orders if o["type"] == 2]


@pytest.mark.database
class TestAnEntryStillFillingAtStopTime:
    async def test_nothing_filled_is_cancelled_and_needs_no_stop(self, world, watch, monkeypatch):
        broker = StopLimitBroker()
        entry_fills_only(broker, 0)
        client = client_for(broker)
        result = await enter(client)
        assert not result.success and result.error_code == "ENTRY_CANCELLED"
        [entry] = entries(broker)
        assert entry["status"] == 1 and broker.of_type(3) == [] and broker.of_type(4) == []
        assert len(broker.sent) == 1 and await positions() == []     # no stop, no exit

    async def test_half_filled_cancels_the_rest_and_stops_what_is_held(
            self, world, watch, monkeypatch):
        broker = StopLimitBroker()
        entry_fills_only(broker, 5)
        client = client_for(broker)
        result = await enter(client)
        assert result.success
        [entry] = entries(broker)
        assert (entry["status"], entry["filledQty"]) == (1, 5)
        [stop] = working(broker)
        assert (stop["qty"], stop["side"]) == (5, -1)
        [position] = await positions()
        assert (position.quantity, position.sl_order_id) == (5, stop["id"])
        assert len(broker.sent) == 2                                  # the entry and ONE stop
        await recover(client)
        assert covered(broker) == 5 and len(broker.sent) == 2         # recovery adds nothing

    async def test_the_rest_fills_during_the_cancel_so_the_stop_is_for_all(
            self, world, watch, monkeypatch):
        broker = StopLimitBroker()
        entry_fills_only(broker, 5)

        def fills_first(data):
            for o in broker.orders:
                if o["id"] == data["id"]:
                    o["status"], o["filledQty"], broker.net[o["symbol"]] = 2, 10, 10
            return {"s": "ok"}
        broker.cancel_order = fills_first
        result = await enter(client_for(broker))
        assert result.success
        [stop] = working(broker)
        assert stop["qty"] == 10
        assert (await positions())[0].quantity == 10

    async def test_a_cancel_not_shown_holds_and_places_no_stop(self, world, watch, monkeypatch):
        broker = StopLimitBroker()
        entry_fills_only(broker, 5)
        broker.cancel_order = lambda data: {"s": "ok"}              # acknowledged, not done
        monkeypatch.setattr(orders, "_CANCEL_POLL_SECONDS", 0)
        from backend.core.config import get_settings
        monkeypatch.setattr(get_settings(), "order_cancel_confirm_seconds", 0)
        result = await enter(client_for(broker))
        assert not result.success and result.error_code == "ENTRY_CANCEL_UNCLEAR"
        assert working(broker) == [] and len(broker.sent) == 1       # no stop, no exit
        assert (await orders.get_hold(ACCOUNT_ID, SYMBOL)).state == orders.OVERSIZED
        assert any("NO STOP-LOSS" in a for a in world)
