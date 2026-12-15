"""REVIEW_7's three rules, everywhere they apply.

RULE 1  An order that may still be working is replaced only once FYERS
        POSITIVELY shows it cancelled, rejected or filled. A cancel's "ok", or
        an order missing from the books, proves nothing.
RULE 2  A close FYERS explicitly REJECTS, after its stop-loss was cancelled to
        make way, gets the stop put back at once for what FYERS holds. A close
        whose answer is lost gets no stop (banner, Telegram, Resolve).
RULE 3  A stop-loss only ever tightens, enforced in orders.modify_stop.
"""

import pytest
from sqlalchemy import select, text

from backend.api.routes import paper_trading as pt
from backend.core.config import get_settings
from backend.database import get_async_session
from backend.models.position import Position
from backend.services import order_recovery, orders
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID
from tests.test_order_safety import (  # noqa: F401  (fixtures)
    SYMBOL, alerts, close, enter, positions, protected_once, world,
)
from tests.test_review6 import api

pytestmark = pytest.mark.database


async def opened(*answers):
    broker = FakeBroker()
    client = client_for(broker)
    await enter(client)                      # long 10 at 100, stop 98
    broker.answers = list(answers)
    [stop] = broker.working_stops
    return broker, client, stop


def closes(broker):
    return [o for o in broker.sent if o["type"] == 2 and o["side"] == -1]


# --- RULE 1: before a close, the stop must be shown ended ------------------------


class TestStopBeforeClose:
    async def test_an_acknowledged_cancel_alone_sends_no_close(self, world):
        broker, client, stop = await opened()
        broker.cancel_order = lambda data: {"s": "ok", "message": "cancel accepted"}
        assert await close(client) is False
        assert closes(broker) == [] and broker.net == {SYMBOL: 10}
        # In doubt: not a live stop, listed for Resolve, on the red banner.
        [p] = (await api("GET", "/positions")).json()["positions"]
        assert p["stop_loss_live"] is False
        [unprotected] = (await api("GET", "/orders/unprotected")).json()["positions"]
        assert "NO STOP-LOSS" in unprotected["warning"]
        listed = (await api("GET", "/orders/unresolved")).json()["orders"]
        assert [o["purpose"] for o in listed] == ["STOP_LOSS"]
        assert any("NO close was sent" in a and "Resolve" in a for a in world)
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    async def test_a_stop_missing_from_the_book_sends_no_close(self, world):
        broker, client, stop = await opened()
        real_book = broker.orderbook
        broker.orderbook = lambda data=None: {"s": "ok", "orderBook": [
            o for o in real_book()["orderBook"] if o["id"] != stop["id"]]}
        assert await close(client) is False
        assert closes(broker) == []

    async def test_filled_while_the_cancel_was_on_its_way(self, world):
        broker, client, stop = await opened()

        def fills_instead(data):
            stop.update(status=2, filledQty=10, tradedPrice=97.9)
            broker._fill(stop)
            return {"s": "ok"}
        broker.cancel_order = fills_instead
        assert await close(client) is True
        assert closes(broker) == [] and broker.net == {SYMBOL: 0}
        [p] = await positions()
        assert (p.status, float(p.exit_price)) == ("CLOSED", 97.9)
        assert any("closed by its stop-loss" in a for a in world)

    async def test_partly_filled_then_cancelled_closes_only_the_rest(self, world):
        broker, client, stop = await opened()

        def part_then_cancel(data):
            stop.update(status=1, filledQty=4, tradedPrice=97.9)
            broker.net[SYMBOL] -= 4
            return {"s": "ok"}
        broker.cancel_order = part_then_cancel
        assert await close(client) is True
        assert [o["qty"] for o in closes(broker)] == [6] and broker.net == {SYMBOL: 0}

    async def test_the_trade_book_counts_as_fyers_showing_it_filled(self, world):
        broker, client, stop = await opened()

        def fills_and_leaves_the_book(data):
            stop.update(status=2, filledQty=10, tradedPrice=97.9)
            broker._fill(stop)
            return {"s": "ok"}
        broker.cancel_order = fills_and_leaves_the_book
        real_book = broker.orderbook
        broker.orderbook = lambda data=None: {"s": "ok", "orderBook": [
            o for o in real_book()["orderBook"] if o["id"] != stop["id"]]}
        assert await close(client) is True and closes(broker) == []

    @pytest.mark.parametrize("wait,closed", [(0.2, True), (0, False)])
    async def test_it_waits_for_fyers_as_configured(self, world, monkeypatch, wait, closed):
        broker, client, stop = await opened()
        monkeypatch.setattr(get_settings(), "order_cancel_confirm_seconds", wait)
        monkeypatch.setattr(orders, "_CANCEL_POLL_SECONDS", 0.01)
        reads, real_book = [], broker.orderbook

        def lagging(data=None):            # shows the cancel on the 4th read
            reads.append(1)
            book = real_book()
            if len(reads) < 4:
                for o in book["orderBook"]:
                    if o["id"] == stop["id"]:
                        o["status"] = 6
            return book
        broker.orderbook = lagging
        assert await close(client) is closed
        assert len(closes(broker)) == (1 if closed else 0)

    async def test_once_fyers_shows_it_working_again_it_is_a_stop_again(self, world):
        broker, client, stop = await opened()
        broker.cancel_order = lambda data: {"s": "ok"}       # didn't take
        assert await close(client) is False
        await order_recovery.resolve_orders({ACCOUNT_ID: client}, "Test")
        [p] = (await api("GET", "/positions")).json()["positions"]
        assert p["stop_loss_live"] is True
        assert not await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    async def test_the_same_rule_for_square_off_loss_limit_and_quote_outage(
            self, world, monkeypatch):
        """They all close through close_live_positions."""
        broker, client, stop = await opened()
        broker.cancel_order = lambda data: {"s": "ok"}
        monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: client})
        for reason in ("AUTO_SQUAREOFF", "DAILY_LOSS_LIMIT", "QUOTE_OUTAGE"):
            await pt.close_live_positions(reason)
        assert closes(broker) == [] and broker.net == {SYMBOL: 10}

    async def test_review8_stop_filled_during_cancel_is_not_replaced(self, world):
        broker, client, stop = await opened()

        def fills_during_cancel(data):
            stop.update(status=2, filledQty=10, tradedPrice=97.9)
            broker._fill(stop)
            return {"s": "ok", "message": "cancel accepted"}

        broker.cancel_order = fills_during_cancel
        assert await close(client) is True
        assert closes(broker) == []
        assert broker.net == {SYMBOL: 0}

    async def test_review8_partial_stop_fill_closes_only_broker_remainder(self, world):
        broker, client, stop = await opened()

        def partially_fills_then_cancels(data):
            stop.update(status=1, filledQty=4, tradedPrice=97.9)
            broker.net[SYMBOL] -= 4
            return {"s": "ok", "message": "cancel accepted"}

        broker.cancel_order = partially_fills_then_cancels
        assert await close(client) is True
        assert [order["qty"] for order in closes(broker)] == [6]
        assert broker.net == {SYMBOL: 0}

    async def test_review8_unconfirmed_stop_cancel_is_unknown_and_alerted(
            self, world, monkeypatch):
        broker, client, stop = await opened()
        broker.cancel_order = lambda data: {"s": "ok", "message": "cancel accepted"}
        monkeypatch.setattr(get_settings(), "order_cancel_confirm_seconds", 0)

        assert await close(client) is False
        assert closes(broker) == [] and broker.net == {SYMBOL: 10}
        intent = await orders.store.by_order_id(ACCOUNT_ID, stop["id"])
        assert intent is not None and intent.in_doubt and intent.cancel_unconfirmed
        [banner] = (await api("GET", "/orders/unprotected")).json()["positions"]
        assert "NO STOP-LOSS" in banner["warning"]
        await order_recovery.alert_unprotected("Review 8 cancel confirmation")
        assert any("NO STOP-LOSS" in alert for alert in world)


class TestHeldCloseReplaced:
    """Manual close/stop with a close the user resolved as "did not fill"."""

    async def _held(self, accepted=True):
        broker, client, stop = await opened()
        broker.pending_market = True
        assert await close(client) is False          # the close works on, pending
        [held] = [i for i in await orders.store.unfinished(ACCOUNT_ID, SYMBOL)
                  if i.purpose == orders.CLOSE]
        async with get_async_session() as s:     # resolved, by the user, as not filled
            await orders.store.resolve(held.tag, True, "test", s)
            await s.execute(text("UPDATE positions SET sl_order_id = NULL"))
            await s.commit()
        broker.pending_market = False
        return broker, client, held

    async def _manual_close(self, client):
        [p] = await positions()
        plan = (await api("GET", f"/orders/positions/{p.id}/manual", client=client)).json()
        return await api("POST", f"/orders/positions/{p.id}/close", client=client,
                         confirm=plan["close_confirm"], quantity=plan["quantity"])

    async def test_working_at_fyers_is_refused(self, world):
        broker, client, held = await self._held()
        r = await self._manual_close(client)
        assert r.status_code == 409 and "working" in r.json()["detail"]
        assert len(closes(broker)) == 1

    async def test_cancelled_first_and_replaced_once_fyers_shows_it(self, world):
        broker, client, held = await self._held()
        real_book = broker.orderbook
        broker.orderbook = lambda data=None: {"s": "ok", "orderBook": [
            o for o in real_book()["orderBook"] if o["id"] != held.order_id
            or o["status"] != 6]}               # hidden while working; shown once ended
        sent = len(closes(broker))
        r = await self._manual_close(client)
        assert r.status_code == 200, r.json()
        old = [o for o in broker.orders if o["id"] == held.order_id][0]
        assert old["status"] == 1 and len(closes(broker)) == sent + 1
        assert broker.net == {SYMBOL: 0}

    async def test_an_acknowledged_cancel_is_not_enough(self, world):
        broker, client, held = await self._held()
        broker.cancel_order = lambda data: {"s": "ok", "message": "cancel accepted"}
        real_book = broker.orderbook
        broker.orderbook = lambda data=None: {"s": "ok", "orderBook": [
            o for o in real_book()["orderBook"] if o["id"] != held.order_id]}
        sent = len(closes(broker))
        r = await self._manual_close(client)
        assert r.status_code == 409 and "even after a cancel" in r.json()["detail"]
        assert len(closes(broker)) == sent
        [still] = await orders.store.quarantined(ACCOUNT_ID, SYMBOL)
        assert still.tag == held.tag


    async def test_not_listed_and_no_order_id_is_refused(self, world):
        """Blocker 1: its answer was lost and FYERS' books lag. Not listed proves
        nothing, and without its order id it can't even be cancelled."""
        broker, client, stop = await opened("lost_after")
        broker.pending_market = True
        hide_from = len(broker.orders)                 # the stop stays visible
        real_book, real_trades = broker.orderbook, broker.tradebook
        broker.orderbook = lambda data=None: {"s": "ok", "orderBook": real_book()[
            "orderBook"][:hide_from]}
        broker.tradebook = lambda data=None: {"s": "ok", "tradeBook": [
            t for t in real_trades()["tradeBook"]
            if t["orderNumber"] in {o["id"] for o in broker.orders[:hide_from]}]}
        assert await close(client) is False           # sent; answer lost; not listed
        [held] = [i for i in await orders.store.unresolved(ACCOUNT_ID, SYMBOL)
                  if i.purpose == orders.CLOSE]
        assert held.order_id is None
        async with get_async_session() as s:
            await orders.store.resolve(held.tag, True, "test", s)
            await s.commit()
        sent = len(broker.sent)
        r = await self._manual_close(client)
        assert r.status_code == 409 and "can't be cancelled" in r.json()["detail"]
        assert len(broker.sent) == sent and [i.tag for i in
                                             await orders.store.quarantined()] == [held.tag]


class TestOrphanClose:
    ORPHAN = "NSE:ORPHAN-EQ"

    def _orphan(self, broker):
        broker.net[self.ORPHAN] = 5
        return broker._accept({"symbol": self.ORPHAN, "qty": 5, "type": 3, "side": -1,
                               "stopPrice": 95.0, "orderTag": "SAorphanstop"})

    async def test_its_stop_must_be_shown_cancelled(self, world):
        broker = FakeBroker()
        client = client_for(broker)
        self._orphan(broker)
        broker.cancel_order = lambda data: {"s": "ok"}
        assert not await order_recovery.close_orphan(
            client, ACCOUNT_ID, {"symbol": self.ORPHAN, "netQty": 5}, "TEST")
        assert broker.sent == [] and broker.net[self.ORPHAN] == 5

    async def test_a_rejected_close_gets_its_stop_back(self, world):
        broker = FakeBroker("reject")
        client = client_for(broker)
        old = self._orphan(broker)
        assert not await order_recovery.close_orphan(
            client, ACCOUNT_ID, {"symbol": self.ORPHAN, "netQty": 5}, "TEST")
        assert old["status"] == 1
        [stop] = [o for o in broker.working_stops if o["symbol"] == self.ORPHAN]
        assert (stop["qty"], stop["stopPrice"]) == (5, 95.0)


class TestPartialExitStandingOrder:
    async def test_its_cancel_must_be_shown_before_a_stop_goes_in(self, world):
        broker, client, stop = await opened()
        real_cancel = broker.cancel_order
        broker.cancel_order = lambda data: (real_cancel(data) if data["id"] == stop["id"]
                                            else {"s": "ok", "message": "cancel accepted"})
        broker.pending_market = True
        assert await close(client, part=5) is False      # the partial exit sits there
        [partial] = [o for o in broker.of_type(2) if o["side"] == -1]
        [p] = await positions()
        # Not shown ended: it stays the standing exit, and no stop goes in beside it.
        assert partial["status"] == 6 and p.sl_order_id == partial["id"]
        assert broker.working_stops == []


# --- RULE 2: a rejected close puts the stop back -------------------------------


class TestRejectedClose:
    async def test_stop_back_for_what_fyers_holds(self, world):
        broker, client, stop = await opened("reject")
        broker.net[SYMBOL] = 7                       # FYERS holds 7 of our 10
        assert await close(client) is False
        assert stop["status"] == 1
        assert [o["qty"] for o in broker.working_stops] == [7]
        [p] = await positions()
        assert p.sl_order_id == broker.working_stops[0]["id"]

    async def test_a_lost_answer_gets_no_stop(self, world):
        broker, client, stop = await opened("lost_before")
        assert await close(client) is False
        assert broker.working_stops == []
        assert any("NO STOP-LOSS" in a and "Resolve" in a for a in world)

    async def test_through_the_square_off(self, world, monkeypatch):
        broker, client, stop = await opened("reject")
        monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: client})
        await pt.close_live_positions("AUTO_SQUAREOFF")
        protected_once(broker)

    async def test_through_a_manual_close(self, world):
        broker, client, stop = await opened("reject")
        [p] = await positions()
        plan = (await api("GET", f"/orders/positions/{p.id}/manual", client=client)).json()
        r = await api("POST", f"/orders/positions/{p.id}/close", client=client,
                      confirm=plan["close_confirm"], quantity=plan["quantity"])
        assert r.status_code == 200 and r.json()["closed"] is False
        protected_once(broker)


class TestLiveTestOrderSell:
    async def _run(self, broker):
        from backend.services import live_test_order
        live_test_order.POLL_SECONDS = 0
        return await api("POST", "/orders/live-test", client=client_for(broker),
                         account_id=ACCOUNT_ID, symbol=SYMBOL, confirm="BUY 1 SIM")

    async def test_lost_sell_gets_no_stop(self, world, monkeypatch):
        from backend.services import live_test_order
        monkeypatch.setattr(live_test_order, "POLL_SECONDS", 0)
        broker = FakeBroker("ok", "ok", "lost_before")
        r = await self._run(broker)
        assert r.status_code == 200 and not r.json()["passed"]
        assert broker.net == {SYMBOL: 1} and broker.working_stops == []
        [p] = await positions()
        assert p.sl_order_id is None

    async def test_sell_rejected_after_acceptance_gets_its_stop_back(self, world, monkeypatch):
        from backend.services import live_test_order
        monkeypatch.setattr(live_test_order, "POLL_SECONDS", 0)
        broker = FakeBroker()
        real = broker._accept

        def accept(data):
            if data["type"] == 2 and data["side"] == -1:     # the sell
                broker.pending_market = True
                order = real(data)
                broker.pending_market = False
                order["status"] = 5                          # rejected by the exchange
                return order
            return real(data)
        broker._accept = accept
        r = await self._run(broker)
        assert not r.json()["passed"]
        assert broker.net == {SYMBOL: 1} and len(broker.working_stops) == 1
        [p] = await positions()
        assert p.sl_order_id == broker.working_stops[0]["id"]

    async def test_stop_that_fills_during_its_cancel_sends_no_sell(self, world, monkeypatch):
        from backend.services import live_test_order
        monkeypatch.setattr(live_test_order, "POLL_SECONDS", 0)
        broker = FakeBroker()

        def fills_instead(data):
            [stop] = broker.working_stops
            stop.update(status=2, filledQty=1, tradedPrice=99.0)
            broker._fill(stop)
            return {"s": "ok"}
        broker.cancel_order = fills_instead
        r = await self._run(broker)
        assert not r.json()["passed"]
        assert broker.net == {SYMBOL: 0} and closes(broker) == []
        assert await positions() == []


class TestLiveTestOrderStop:
    async def test_its_stop_must_be_shown_cancelled_before_the_sell(self, world, monkeypatch):
        from backend.services import live_test_order
        monkeypatch.setattr(live_test_order, "POLL_SECONDS", 0)
        broker = FakeBroker()
        broker.cancel_order = lambda data: {"s": "ok", "message": "cancel accepted"}
        r = await api("POST", "/orders/live-test", client=client_for(broker),
                      account_id=ACCOUNT_ID, symbol=SYMBOL, confirm="BUY 1 SIM")
        assert not r.json()["passed"]
        assert closes(broker) == [] and broker.net == {SYMBOL: 1}
        [p] = await positions()
        [stop] = broker.working_stops
        assert p.sl_order_id == stop["id"]
        [row] = (await api("GET", "/positions")).json()["positions"]
        assert row["stop_loss_live"] is False           # in doubt: on the banner
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)


# --- RULE 3: stops only tighten -------------------------------------------------


class TestStopsOnlyTighten:
    async def _move(self, client, stop, price):
        return await orders.modify_stop(client, ACCOUNT_ID, stop["id"], price)

    async def test_never_weaker_than_recorded(self, world):
        broker, client, stop = await opened()
        for price in (97.5, 98.0):
            assert not (await self._move(client, stop, price)).success
        assert broker.modified == []

    async def test_never_weaker_than_an_attempt_fyers_refused(self, world):
        broker, client, stop = await opened()
        broker.update_order = lambda data: {"s": "error", "message": "RMS"}
        assert not (await self._move(client, stop, 99.5)).success
        broker.update_order = FakeBroker.update_order.__get__(broker)
        assert not (await self._move(client, stop, 99.0)).success      # weaker than 99.5
        assert (await self._move(client, stop, 99.6)).success
        assert stop["stopPrice"] == 99.6

    async def test_never_weaker_than_fyers_shows(self, world):
        broker, client, stop = await opened()
        stop["stopPrice"] = 99.3                  # moved at FYERS by hand
        assert not (await self._move(client, stop, 99.0)).success
        assert broker.modified == []

    async def test_short_stops_tighten_downwards(self, world):
        broker, client, stop = await opened()
        async with get_async_session() as s:
            await s.execute(text("UPDATE order_intents SET payload = jsonb_set(payload, "
                                 "'{side}', '1') WHERE purpose = 'STOP_LOSS'"))
            await s.commit()
        assert not (await self._move(client, stop, 98.5)).success       # higher: weaker
        assert (await self._move(client, stop, 97.5)).success

    async def test_unknown_trigger_blocks_until_fyers_shows_it(self, world):
        broker, client, stop = await opened()

        def lost(data):
            raise TimeoutError("read timed out")
        broker.update_order = lost
        assert (await self._move(client, stop, 99.0)).unknown
        broker.update_order = FakeBroker.update_order.__get__(broker)
        hidden = broker.orderbook
        broker.orderbook = lambda data=None: {"s": "ok", "orderBook": [
            o for o in hidden()["orderBook"] if o["id"] != stop["id"]]}
        resp = await self._move(client, stop, 99.5)
        assert not resp.success and "doesn't show its trigger" in resp.message
        broker.orderbook = hidden
        resp = await self._move(client, stop, 99.5)        # FYERS shows 98: synced, then moved
        assert resp.success and stop["stopPrice"] == 99.5

    async def test_unknown_survives_a_restart(self, world, monkeypatch):
        broker, client, stop = await opened()
        broker.update_order = lambda data: (_ for _ in ()).throw(TimeoutError("lost"))
        await self._move(client, stop, 99.0)
        monkeypatch.setattr(orders, "_sent", set())        # a new process
        [intent] = [i for i in await orders.store.unfinished(ACCOUNT_ID, SYMBOL)
                    if i.purpose == orders.STOP_LOSS]
        assert intent.trigger_unknown and intent.trigger_attempted == 99.0

    async def test_each_attempt_is_journaled_with_its_price_first(self, world):
        broker, client, stop = await opened()
        seen = []
        real = broker.update_order

        def modify(data):
            seen.append(f"MODIFY {stop['id']} 99.0000".encode() in
                        orders._journal_file().read_bytes())
            return real(data)
        broker.update_order = modify
        assert (await self._move(client, stop, 99.0)).success and seen == [True]
        assert not orders._journaled().damaged

    async def test_the_trail_syncs_our_record_to_fyers(self, world):
        broker, client, stop = await opened()
        broker.update_order = lambda data: (stop.update(stopPrice=data["stopPrice"]),
                                            (_ for _ in ()).throw(TimeoutError()))[1]
        async with get_async_session() as s:
            [p] = (await s.execute(select(Position))).scalars().all()
            assert not await pt._trail_live_stop(client, p, [0, 100, 101, 99.0, 100, 0])
            assert not await pt._trail_live_stop(client, p, [0, 100, 101, 98.5, 100, 0])
            assert float(p.sl_price) == 99.0
            await s.commit()
