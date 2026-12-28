"""Working stop-losses never exceed what is held (REVIEW_16).

Three parts: the check made before a stop-loss is placed or changed, the sweep that
cancels what does not fit, and the one new stop that follows an oversized one.
"""

import ast
import json
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import text

from backend.api.routes import paper_trading as pt
from backend.database import get_async_session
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

pytestmark = pytest.mark.usefixtures("holdings_are_ours")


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


async def carry(quantity, symbol=SYMBOL):
    """The account carried ``quantity`` of the symbol into the day: today's snapshot says so
    (from now on, taken in the journal in use)."""
    async with get_async_session() as s:
        await s.execute(
            text("INSERT INTO carried_in_snapshots (account_id, trade_date, positions) "
                 "VALUES (:a, :d, CAST(:p AS jsonb)) "
                 "ON CONFLICT (account_id, trade_date) DO UPDATE SET positions = EXCLUDED.positions, "
                 "taken_at = NOW()"),
            {"p": json.dumps({symbol: quantity}), "a": ACCOUNT_ID,
             "d": datetime.fromisoformat(orders._day()).date()})
        await s.commit()


def hide_the_entry(broker):
    """What was bought was carried in: today's trade book does not show the entry."""
    real = broker.tradebook
    broker.tradebook = lambda data=None: {"s": "ok", "tradeBook": [
        t for t in real()["tradeBook"] if t["orderNumber"] != "O1"]}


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

    async def test_trade_book_down_the_extra_goes_on_the_positions(self, world, watch, monkeypatch):
        """REVIEW_17: one failed trade-book read must not leave 20 working against 10 held."""
        broker, client = await opened(monkeypatch)
        own = broker.stop()
        extra = put_stop(broker, SYMBOL, side=-1, qty=10)
        no_trade_book(broker)
        await cycle(client)
        assert extra["status"] == 1 and own["status"] == 6 and covered(broker) == 10

    @pytest.mark.parametrize("down", ["row missing", "positions down"])
    async def test_held_unknown_two_of_ours_all_but_the_attached_are_cancelled(
            self, world, watch, monkeypatch, down):
        """Nothing says what is held (the trade book is down and so is the positions row):
        more than one of OUR stops on a side could reverse it."""
        broker, client = await opened(monkeypatch)
        own = broker.stop()
        extras = [put_stop(broker, SYMBOL, side=-1, qty=10) for _ in range(2)]
        mine = put_stop(broker, SYMBOL, side=-1, qty=3, tag=None)         # the user's
        no_trade_book(broker)
        if down == "row missing":
            broker.net.pop(SYMBOL)
        else:
            broker.positions_up = False
        await cycle(client)
        assert [o["status"] for o in extras] == [1, 1] and own["status"] == 6
        assert mine["status"] == 6                                   # never the user's
        assert any("can't be confirmed" in a for a in watch)

    async def unattached(self, broker, quantity=None, partial=None):
        """Nothing owns the stops any more: the position's own is forgotten (and the recorded
        position is for ``quantity``, with ``partial`` of it exited)."""
        async with get_async_session() as s:
            await s.execute(text(
                "UPDATE positions SET sl_order_id = NULL, "
                "quantity = COALESCE(:q, quantity), partial_exit_qty = :p"),
                {"q": quantity, "p": partial})
            await s.commit()
        broker.net.pop(SYMBOL)
        no_trade_book(broker)

    async def test_held_unknown_none_attached_the_stop_matching_our_record_is_kept(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        own = broker.stop()                                      # 10: what our record says
        extra = put_stop(broker, SYMBOL, side=-1, qty=4)
        user = put_stop(broker, SYMBOL, side=-1, qty=3, tag=None)
        await self.unattached(broker)
        await cycle(client)
        assert own["status"] == 6 and extra["status"] == 1 and user["status"] == 6
        assert any("kept" in a and "can't be confirmed" in a for a in watch)

    async def test_held_unknown_none_attached_after_a_partial_exit_the_record_is_what_is_left(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        broker.stop()["status"] = 1
        right = put_stop(broker, SYMBOL, side=-1, qty=6)
        wrong = put_stop(broker, SYMBOL, side=-1, qty=10)
        await self.unattached(broker, partial=4)                 # 10 less 4: 6 open
        await cycle(client)
        assert right["status"] == 6 and wrong["status"] == 1

    @pytest.mark.parametrize("quantities", [(7, 4), (10, 10)])
    async def test_held_unknown_none_attached_no_single_match_all_of_ours_go(
            self, world, watch, monkeypatch, quantities):
        """Nothing of ours is the record's size, or two are: all of ours are cancelled."""
        broker, client = await opened(monkeypatch)
        broker.stop()["status"] = 1
        mine = [put_stop(broker, SYMBOL, side=-1, qty=q) for q in quantities]
        user = put_stop(broker, SYMBOL, side=-1, qty=3, tag=None)
        await self.unattached(broker)
        await cycle(client)
        assert [o["status"] for o in mine] == [1, 1] and user["status"] == 6
        assert any("all of ours are cancelled" in a for a in watch)

    async def test_positions_down_the_snapshot_and_trade_book_still_judge(
            self, world, watch, monkeypatch):
        """No positions at all: what was carried in plus today's fills is still exact."""
        broker, client = await opened(monkeypatch)
        own = broker.stop()
        extra = put_stop(broker, SYMBOL, side=-1, qty=10)
        broker.positions_up = False
        await cycle(client)
        assert extra["status"] == 1 and own["status"] == 6
        assert not any("can't be confirmed" in a for a in watch)

    async def test_a_carried_in_position_with_a_partial_exit_keeps_its_stop(
            self, world, watch, monkeypatch):
        """10 carried in, 4 sold today: the trade book shows only -4, the positions show 6."""
        broker, client = await opened(monkeypatch)
        await carry(10)
        own = broker.stop()
        own["qty"] = 6
        set_held(broker, 6)
        hide_the_entry(broker)
        assert await orders.held_from_fyers(client, ACCOUNT_ID, SYMBOL) == 6   # 10 - 4
        await cycle(client, 3)
        assert own["status"] == 6 and covered(broker) == 6
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is None

    async def test_a_carried_in_position_with_a_net_zero_day_keeps_its_stop(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        await carry(10)
        own = broker.stop()
        hide_the_entry(broker)
        for side in (1, -1):                       # bought 5 and sold 5 today: net 0
            broker._accept({"symbol": SYMBOL, "qty": 5, "type": 2, "side": side,
                            "stopPrice": 0})
        assert orders.traded_net_by_symbol(client)[SYMBOL] == 0
        assert await orders.held_from_fyers(client, ACCOUNT_ID, SYMBOL) == 10
        await cycle(client, 3)
        assert own["status"] == 6 and await orders.get_hold(ACCOUNT_ID, SYMBOL) is None

    @pytest.mark.parametrize("down", ["trade book", "both"])
    async def test_held_unknown_and_none_attached_all_of_ours_go(
            self, world, watch, monkeypatch, down):
        """No position of ours owns them: with more than one of ours on a side, all go."""
        broker, client = await opened(monkeypatch)
        strays = [put_stop(broker, STRAY, side=-1) for _ in range(2)]
        mine = put_stop(broker, STRAY, side=-1, qty=3, tag=None)          # the user's
        no_trade_book(broker)
        if down == "both":
            broker.positions_up = False
        await cycle(client)
        assert [o["status"] for o in strays] == [1, 1] and mine["status"] == 6

    async def test_a_carried_in_partial_exit_with_the_positions_unreadable_keeps_its_stop(
            self, world, watch, monkeypatch):
        """10 carried in, 4 sold today: the snapshot and the trade book say 6 on their own."""
        broker, client = await opened(monkeypatch)
        await carry(10)
        own = broker.stop()
        own["qty"] = 6
        set_held(broker, 6)
        hide_the_entry(broker)
        broker.positions_up = False
        await cycle(client, 3)
        assert own["status"] == 6 and await orders.get_hold(ACCOUNT_ID, SYMBOL) is None

    async def test_a_stray_needs_both_books_to_show_nothing(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        stray = put_stop(broker, STRAY, side=-1)
        set_held(broker, 5, STRAY)                  # the trade book shows an unexited fill
        broker.net[STRAY] = 0                       # positions already show nothing
        await cycle(client, 2)
        assert stray["status"] == 6                 # not both: kept, and alerted
        assert any("NOT cancelled" in a for a in watch)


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

    async def test_the_trade_book_gone_after_the_cancel_nothing_is_placed(
            self, world, watch, monkeypatch):
        broker, client, old = await self.partly_sold(monkeypatch)
        real = broker.tradebook
        broker.tradebook = lambda data=None: (
            real() if old["status"] == 6 else {"s": "error"})
        sent = len(broker.sent)
        await cycle(client, 3)
        assert len(broker.sent) == sent and working(broker) == []

    async def test_neither_book_after_the_cancel_leaves_the_banner(
            self, world, watch, monkeypatch):
        broker, client, old = await self.partly_sold(monkeypatch)
        real, real_positions = broker.tradebook, broker.positions
        broker.tradebook = lambda data=None: (
            real() if old["status"] == 6 else {"s": "error"})
        broker.positions = lambda: (
            real_positions() if old["status"] == 6 else {"s": "error"})
        await self.nothing_new(broker, client)
        assert (await orders.get_hold(ACCOUNT_ID, SYMBOL)).state == orders.NO_STOP
        assert (await only_position()).sl_order_id is None
        assert any("have NO STOP-LOSS" in a for a in watch)

    async def test_beside_a_partial_stop_of_the_users_only_the_rest_is_placed(
            self, world, watch, monkeypatch):
        broker, client, old = await self.partly_sold(monkeypatch)
        mine = put_stop(broker, SYMBOL, side=-1, qty=2, tag=None)       # 6 held, 2 by hand
        await cycle(client, 3)
        [_, new] = working(broker)
        assert old["status"] == 1 and _ is mine and (new["qty"], new["side"]) == (4, -1)
        assert covered(broker) == 6

    async def test_review_17_held_10_manual_4_ours_10(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        old = broker.stop()
        mine = put_stop(broker, SYMBOL, side=-1, qty=4, tag=None)
        await cycle(client, 3)
        assert old["status"] == 1 and mine["status"] == 6          # the user's is never touched
        [_, new] = working(broker)
        assert new["qty"] == 6 and covered(broker) == 10           # all 10 protected
        assert (await only_position()).sl_order_id == new["id"]
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is None    # 6 + 4 == 10: released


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

    async def test_a_carried_in_position_is_sized_from_the_snapshot_and_the_trade_book(
            self, world, watch, monkeypatch):
        """10 carried in, 4 sold today: the trade book shows -4, so 6 are held."""
        broker, client = await opened(monkeypatch)
        await carry(10)
        broker.stop()["status"] = 1
        set_held(broker, 6)
        hide_the_entry(broker)
        await self.refused(broker, client, sl(7), "only 6")
        assert (await orders.send_stop(client, ACCOUNT_ID, sl(6))).success

    async def test_stale_high_positions_after_a_partial_exit_do_not_make_room(
            self, world, watch, monkeypatch):
        """Sold 4 of 10 and the positions still say 10: the trade book is the word, so a
        stop for 7 is refused and one for 6 goes."""
        broker, client = await opened(monkeypatch)
        broker.stop()["status"] = 1
        broker._accept({"symbol": SYMBOL, "qty": 4, "type": 2, "side": -1, "stopPrice": 0})
        broker.net[SYMBOL] = 10                     # the positions have not caught up
        await self.refused(broker, client, sl(7), "only 6")
        assert (await orders.send_stop(client, ACCOUNT_ID, sl(6))).success

    async def test_the_oversized_stop_after_that_partial_exit_is_resized_at_once(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        own = broker.stop()
        broker._accept({"symbol": SYMBOL, "qty": 4, "type": 2, "side": -1, "stopPrice": 0})
        broker.net[SYMBOL] = 10                     # stale-high positions
        await cycle(client)                         # one cycle: the books are exact
        assert own["status"] == 1 and covered(broker) == 6

    async def test_a_same_day_re_entry_with_the_row_still_at_zero(
            self, world, watch, monkeypatch):
        """Bought and sold 10 earlier today, bought 10 again: the positions row still says 0
        for more than a moment, and the stop for 10 is still placed."""
        broker, client = await opened(monkeypatch)
        broker.stop()["status"] = 1
        broker._accept({"symbol": SYMBOL, "qty": 10, "type": 2, "side": -1, "stopPrice": 0})
        broker._accept({"symbol": SYMBOL, "qty": 10, "type": 2, "side": 1, "stopPrice": 0})
        broker.net[SYMBOL] = 0
        assert (await orders.send_stop(client, ACCOUNT_ID, sl(10))).success

    async def test_a_close_survives_the_trade_book_failing_after_its_cancel(
            self, world, watch, monkeypatch):
        """Ownership was proven before the stop was cancelled: the close still goes."""
        broker, client = await opened(monkeypatch)
        real, stop = broker.tradebook, broker.stop()
        broker.tradebook = lambda data=None: (
            {"s": "error"} if stop["status"] == 1 else real())
        monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: client})
        assert await pt.close_live_positions("KILL_SWITCH") == (1, 1)
        assert broker.net[SYMBOL] == 0 and working(broker) == []

    async def test_without_the_trade_book_no_stop_is_placed(self, world, watch, monkeypatch):
        """Positions and an earlier reading don't prove the shares are still ours."""
        broker, client = await opened(monkeypatch)
        broker.stop()["status"] = 1
        assert await orders.held_from_fyers(client, ACCOUNT_ID, SYMBOL) == 10
        no_trade_book(broker)
        await self.refused(broker, client, sl(10), "doesn't prove")

    async def test_two_checks_that_disagree_use_the_smaller_and_alert(
            self, world, watch, monkeypatch):
        """The positions say 6, the books 10: one cycle is a lag, the second is an alert,
        and from then on 6 is all there is room for."""
        broker, client = await opened(monkeypatch)
        broker.stop()["status"] = 1
        broker.net[SYMBOL] = 6
        await cycle(client)
        assert not any("positions show 6" in a for a in watch)
        assert await orders.held_from_fyers(client, ACCOUNT_ID, SYMBOL) == 10
        await cycle(client)
        assert any("positions show 6" in a and "smaller" in a for a in watch)
        assert await orders.held_from_fyers(client, ACCOUNT_ID, SYMBOL) == 6
        broker.net[SYMBOL] = 10                     # they agree again
        await cycle(client)
        assert await orders.held_from_fyers(client, ACCOUNT_ID, SYMBOL) == 10

    async def test_a_missing_positions_row_is_no_disagreement(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        broker.stop()["status"] = 1
        broker.net.pop(SYMBOL)
        await cycle(client, 3)
        assert await orders.held_from_fyers(client, ACCOUNT_ID, SYMBOL) == 10
        assert not any("positions show" in a for a in watch)

    async def test_a_row_still_missing_is_sized_from_the_trade_book(
            self, world, watch, monkeypatch):
        """Right after an entry the positions may not show it yet: the trade book does."""
        broker, client = await opened(monkeypatch)
        broker.stop()["status"] = 1
        broker.net.pop(SYMBOL)
        await self.refused(broker, client, sl(11), "only 10")
        assert (await orders.send_stop(client, ACCOUNT_ID, sl(10))).success

    @pytest.mark.parametrize("book", ["trade", "order"])
    async def test_a_book_that_cannot_be_read(self, world, watch, monkeypatch, book):
        broker, client = await opened(monkeypatch)
        broker.stop()["status"] = 1
        if book == "trade":
            no_trade_book(broker)
            broker.net.pop(SYMBOL)          # (with the positions row, they say 10 on their own)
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

    async def test_no_entry_beside_the_users_own_stop(self, world, watch, monkeypatch):
        broker = StopLimitBroker()
        put_stop(broker, SYMBOL, side=-1, qty=10, tag=None)
        sent = len(broker.sent)
        result = await enter(client_for(broker))
        assert not result.success and len(broker.sent) == sent
        assert await positions() == []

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


def hide_a_new_stop_for_a_few_reads(broker, reads=3):
    """FYERS' order book shows a new stop only after ``reads`` reads."""
    state = {"left": 0, "id": None}
    real_accept, real_book = broker._accept, broker.orderbook

    def accept(data):
        order = real_accept(data)
        if data["type"] == 3:
            state.update(left=reads, id=order["id"])
        return order

    def orderbook(data=None):
        book = real_book(data)
        if state["left"] > 0 and book.get("s") == "ok":
            state["left"] -= 1
            book["orderBook"] = [o for o in book["orderBook"] if o["id"] != state["id"]]
        return book
    broker._accept, broker.orderbook = accept, orderbook


@pytest.mark.database
class TestTwoStopDecisionsNeverRaceEachOther:
    async def test_two_placements_for_the_same_position_leave_one_stop(
            self, world, watch, monkeypatch):
        """REVIEW_17: both callers used to see the same free room before either stop showed."""
        import asyncio
        broker, client = await opened(monkeypatch)
        broker.stop()["status"] = 1                          # nothing protects the 10 now
        hide_a_new_stop_for_a_few_reads(broker)
        monkeypatch.setattr(orders, "_VISIBLE_PAUSE", 0)
        monkeypatch.setattr(orders, "_VISIBLE_POLLS", 8)
        first, second = await asyncio.gather(
            orders.send_stop(client, ACCOUNT_ID, sl(10)),
            orders.send_stop(client, ACCOUNT_ID, sl(10)))
        assert sorted([first.success, second.success]) == [False, True]
        assert [r.status for r in (first, second) if not r.success] == [orders.NO_ROOM]
        assert covered(broker) == 10 and len(working(broker)) == 1

    async def test_the_lock_is_one_holder_at_a_time_with_the_database_down(self, monkeypatch):
        import asyncio

        def down():
            raise OSError("no database")
        monkeypatch.setattr(orders, "get_async_session", down)
        inside, most = [0], [0]

        async def hold():
            async with orders.stop_lock("a", "S"):
                inside[0] += 1
                most[0] = max(most[0], inside[0])
                await asyncio.sleep(0.02)
                inside[0] -= 1
        await asyncio.gather(*(hold() for _ in range(4)))
        assert most[0] == 1

    async def test_it_is_re_entrant_for_the_task_that_holds_it(self, monkeypatch):
        import asyncio
        monkeypatch.setattr(orders, "STOP_LOCK_WAIT_SECONDS", 0.5)

        async def nested():
            async with orders.stop_lock("a", "S"):
                async with orders.stop_lock("a", "S"):
                    return True
        assert await asyncio.wait_for(nested(), 2)

    async def test_another_process_holding_it_in_the_database_is_waited_for(
            self, world, monkeypatch):
        """The advisory lock is the one that other processes share."""
        from sqlalchemy import text
        from backend.database import get_async_session
        monkeypatch.setattr(orders, "STOP_LOCK_WAIT_SECONDS", 0.3)
        async with get_async_session() as other:
            await other.execute(
                text("SELECT pg_advisory_xact_lock(:s, hashtext(:k))"),
                {"s": orders._STOP_LOCK_SPACE, "k": "a|S"})
            with pytest.raises(orders.StopLockBusy):
                async with orders.stop_lock("a", "S"):
                    pass
        async with orders.stop_lock("a", "S"):          # released with the other session
            pass
