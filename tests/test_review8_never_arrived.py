"""REVIEW_8: a stop-loss for a position whose exit order "never arrived".

An order the user resolved as never arrived has no FYERS order id and isn't in
FYERS' books, so Rule 1 can't confirm it gone. A stop-loss (never a close) may
still be placed beside it, but only when ALL of these hold:

  1. the user resolved it as never arrived;
  2. NEVER_ARRIVED_WAIT_MINUTES have passed since it was sent;
  3. a fresh FYERS read shows the whole position held and NO working order of
     any kind in the symbol;
  4. a second typed confirmation, warning included;
  5. the order is a STOP-LOSS for exactly what FYERS holds, through orders.send.

The lost order stays watched for good; if it ever turns up it is a CRITICAL
alert, and the stop-loss beside it is cancelled (through cancel_and_confirm).

A stop-loss the user placed by hand in the FYERS app is detected, clears the
banner, and is never modified or cancelled by this app.
"""

from datetime import timedelta

import re
import secrets

import pytest
from sqlalchemy import text

from backend.core.config import get_settings
from backend.database import get_async_session
from backend.services import live_test_order, order_recovery, orders
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID
from tests.test_order_safety import (  # noqa: F401  (fixtures)
    SYMBOL, alerts, close, enter, positions, protected_once, recover, user_resolves, world,
)
from tests.test_review6 import api, every_alert  # noqa: F401

pytestmark = pytest.mark.database

PHRASE = "BOTH COULD FILL SIM"


# --- Setup -------------------------------------------------------------------------


async def lost_close():
    """Long 10, stop-loss cancelled for a close that never reached FYERS."""
    broker = FakeBroker()
    client = client_for(broker)
    await enter(client)
    broker.answers = ["lost_before"]
    assert await close(client) is False
    assert (await user_resolves(client, "never_arrived")).status_code == 200
    assert broker.working_stops == [] and broker.net == {SYMBOL: 10}
    broker.base = len(broker.sent)
    return broker, client


async def lost_stop():
    """Long 10 whose stop-loss never reached FYERS."""
    broker = FakeBroker("ok", "lost_before")
    client = client_for(broker)
    await enter(client)
    for _ in range(3):
        await recover(client)
    assert (await user_resolves(client, "never_arrived")).status_code == 200
    broker.base = len(broker.sent)
    return broker, client


async def sent_minutes_ago(minutes):
    async with get_async_session() as s:
        await s.execute(text("UPDATE order_intents SET created_at = NOW() - "
                             "make_interval(mins => :m) WHERE quarantined"), {"m": minutes})
        await s.commit()


async def place_stop(client, *, confirm=PHRASE, quantity=10, word="stop"):
    [p] = [p for p in await positions() if p.status == "OPEN"]
    body = {"confirm": f"{word.upper()} SIM", "quantity": quantity}
    if confirm is not None:
        body["lost_order_confirm"] = confirm
    return await api("POST", f"/orders/positions/{p.id}/{word}", client=client, **body)


async def lost_tags():
    async with get_async_session() as s:
        return list((await s.execute(text(
            "SELECT tag, quarantined, lost_watch FROM order_intents "
            "WHERE quarantined OR lost_watch ORDER BY created_at"))).all())


def stops_sent(broker):
    """Stop-losses sent since the order was lost."""
    return [o for o in broker.sent[broker.base:] if o["type"] == 3]


@pytest.fixture
def clients(monkeypatch):
    holder = {}
    monkeypatch.setattr(order_recovery, "_client_for", lambda account_id: holder.get("c"))
    return holder


# --- The five conditions ------------------------------------------------------------


class TestNeverArrivedStop:
    async def test_allowed_when_all_five_hold(self, world):
        broker, client = await lost_close()
        await sent_minutes_ago(6)
        r = await place_stop(client)
        assert r.status_code == 200, r.text
        # Exactly one stop-loss, for all of it, sent through orders.send.
        protected_once(broker)
        [stop] = stops_sent(broker)
        assert (stop["qty"], stop["side"], stop["type"]) == (10, -1, 3)
        assert stop["orderTag"] in orders._journaled()
        [(tag, quarantined, watched)] = await lost_tags()
        assert (quarantined, watched) == (False, True)
        assert (await orders.store.by_order_id(ACCOUNT_ID, r.json()["stop_loss_order_id"])
                ).purpose == orders.STOP_LOSS

    async def test_refused_before_the_wait(self, world):
        broker, client = await lost_close()
        await sent_minutes_ago(2)
        sent = len(broker.sent)
        r = await place_stop(client)
        assert r.status_code == 409
        assert re.search("wait [34] more minutes", r.json()["detail"])
        assert len(broker.sent) == sent and broker.working_stops == []
        assert [(q, w) for _, q, w in await lost_tags()] == [(True, False)]

    async def test_the_wait_is_configurable(self, world, monkeypatch):
        broker, client = await lost_close()
        await sent_minutes_ago(2)
        monkeypatch.setattr(get_settings(), "never_arrived_wait_minutes", 1)
        assert (await place_stop(client)).status_code == 200

    async def test_default_wait_is_five_minutes(self):
        assert get_settings().never_arrived_wait_minutes == 5

    async def test_refused_if_fyers_shows_a_working_order(self, world):
        broker, client = await lost_close()
        await sent_minutes_ago(6)
        # Any kind: here somebody's limit order, nothing to do with us.
        broker._accept({"symbol": SYMBOL, "qty": 3, "side": 1, "type": 1, "stopPrice": 0})
        sent = len(broker.sent)
        r = await place_stop(client)
        assert r.status_code == 409
        assert "FYERS shows a working order for SIM" in r.json()["detail"]
        assert len(broker.sent) == sent

    async def test_a_dead_order_is_not_a_working_one(self, world):
        broker, client = await lost_close()
        await sent_minutes_ago(6)
        broker._accept({"symbol": SYMBOL, "qty": 3, "side": 1, "type": 1,
                        "stopPrice": 0})["status"] = 1          # cancelled
        assert (await place_stop(client)).status_code == 200

    @pytest.mark.parametrize("held", [7, 13, -10, 0])
    async def test_refused_unless_the_whole_position_is_held(self, world, held):
        broker, client = await lost_close()
        await sent_minutes_ago(6)
        broker.net[SYMBOL] = held
        r = await place_stop(client, quantity=abs(held) or 10)
        assert r.status_code == 409 and stops_sent(broker) == []

    @pytest.mark.parametrize("what", ["book_up", "positions_up"])
    async def test_refused_if_fyers_cannot_be_read(self, world, what):
        broker, client = await lost_close()
        await sent_minutes_ago(6)
        setattr(broker, what, False)
        r = await place_stop(client)
        assert r.status_code == 409 and "can't be read" in r.json()["detail"]
        assert stops_sent(broker) == []

    @pytest.mark.parametrize("typed", [None, "", "yes", "BOTH COULD FILL", "BOTH COULD FILL SBI"])
    async def test_refused_without_the_second_confirmation(self, world, typed):
        broker, client = await lost_close()
        await sent_minutes_ago(6)
        r = await place_stop(client, confirm=typed)
        assert r.status_code == 409
        detail = r.json()["detail"]
        assert "If the lost order turns up later, both could fill." in detail and PHRASE in detail
        assert stops_sent(broker) == []
        assert [(q, w) for _, q, w in await lost_tags()] == [(True, False)]

    async def test_the_preview_shows_the_warning_and_the_wait(self, world):
        broker, client = await lost_close()
        await sent_minutes_ago(2)
        [p] = await positions()
        pre = (await api("GET", f"/orders/positions/{p.id}/manual", client=client)).json()
        assert pre["lost_order_confirm"] == PHRASE
        assert "both could fill" in pre["lost_order_warning"]
        [lost] = pre["lost_orders"]
        assert lost["purpose"] == "CLOSE" and 2.5 < lost["wait_minutes_left"] < 3.5

    async def test_never_a_close(self, world):
        broker, client = await lost_close()
        await sent_minutes_ago(60)
        sent = len(broker.sent)
        r = await place_stop(client, word="close")
        assert r.status_code == 409 and len(broker.sent) == sent
        assert "can't be cancelled or confirmed gone" in r.json()["detail"]

    async def test_the_order_book_has_to_be_readable_to_call_it_absent(self, world):
        broker, client = await lost_close()
        await sent_minutes_ago(6)
        broker.book_up = False
        assert (await place_stop(client)).status_code == 409

    async def test_the_entrys_lost_stop_is_covered_too(self, world):
        broker, client = await lost_stop()
        await sent_minutes_ago(6)
        sent = len(broker.sent)
        assert (await place_stop(client)).status_code == 200
        protected_once(broker)
        assert len(broker.sent) == sent + 1

    async def test_a_failed_stop_puts_the_lost_order_back_in_quarantine(self, world):
        broker, client = await lost_close()
        await sent_minutes_ago(6)
        broker.answers = ["reject"]
        r = await place_stop(client)
        assert r.status_code == 200 and r.json()["stop_loss_order_id"] is None
        assert [(q, w) for _, q, w in await lost_tags()] == [(True, False)]
        # ...so the conditions apply again, in full.
        r = await place_stop(client, confirm=None)
        assert r.status_code == 409

    async def test_the_decision_is_logged_with_both_confirmations(self, world):
        broker, client = await lost_close()
        await sent_minutes_ago(6)
        assert (await place_stop(client)).status_code == 200
        async with get_async_session() as s:
            [(detail,)] = (await s.execute(text(
                "SELECT detail FROM order_decisions WHERE action = 'MANUAL_STOP'"))).all()
        assert detail["never_arrived_confirmed"] == PHRASE
        assert "both could fill" in detail["warning"]
        assert len(detail["never_arrived"]) == 1

    async def test_the_banner_and_alerts_go_on_until_a_stop_is_live(self, world):
        broker, client = await lost_close()
        for _ in range(2):
            [banner] = (await api("GET", "/orders/unprotected", client=client)).json()["positions"]
            assert "NO STOP-LOSS" in banner["warning"]
            await order_recovery.alert_unprotected("test")
            order_recovery._unprotected_alerted.clear()
        assert sum("NO STOP-LOSS" in a for a in world) >= 2
        await sent_minutes_ago(6)
        assert (await place_stop(client)).status_code == 200
        assert (await api("GET", "/orders/unprotected", client=client)).json()["positions"] == []


# --- It turns up after all -----------------------------------------------------------


def turns_up(broker, tag, *, side=-1, qty=10, type_=2, status=6):
    """The lost order reaches FYERS late, under its own tag."""
    pending, broker.pending_market = broker.pending_market, True
    order = broker._accept({"symbol": SYMBOL, "qty": qty, "side": side, "type": type_,
                            "stopPrice": 0, "orderTag": tag})
    broker.pending_market = pending
    if status == 2:
        order.update(status=2, filledQty=qty, tradedPrice=99.0)
        broker._fill(order)
    else:
        order["status"] = status
    return order


class TestLostOrderTurnsUp:
    async def _placed(self, lost=lost_close):
        broker, client = await lost()
        await sent_minutes_ago(6)
        r = await place_stop(client)
        assert r.status_code == 200
        [(tag, _, _)] = await lost_tags()
        return broker, client, tag, r.json()["stop_loss_order_id"]

    async def test_it_stays_watched_without_holding_the_close_slot(self, world):
        broker, client, tag, stop_id = await self._placed()
        assert [t.tag for t in await orders.store.lost_watched()] == [tag]
        assert await orders.store.quarantined() == []
        await recover(client)
        assert [o["status"] for o in broker.working_stops] == [6]      # nothing happened

    async def test_working_beside_our_stop_cancels_our_stop(self, world):
        broker, client, tag, stop_id = await self._placed()
        turns_up(broker, tag)
        await recover(client)
        assert any("CRITICAL" in a and "NEVER ARRIVED" in a and tag in a for a in world)
        assert broker.working_stops == []                       # ours was cancelled...
        assert [o["status"] for o in broker.of_type(2)[1:]] == [6]   # ...theirs left working
        [p] = await positions()
        assert p.sl_order_id is None

    async def test_our_stop_goes_through_cancel_and_confirm(self, world, monkeypatch):
        broker, client, tag, stop_id = await self._placed()
        calls = []
        real = orders.cancel_and_confirm

        async def spy(*a, **kw):
            calls.append(a[2])
            return await real(*a, **kw)
        monkeypatch.setattr(orders, "cancel_and_confirm", spy)
        turns_up(broker, tag)
        await recover(client)
        assert calls == [stop_id]

    async def test_an_unconfirmed_cancel_is_left_in_doubt_and_alerted(self, world):
        broker, client, tag, stop_id = await self._placed()
        broker.cancel_order = lambda data: {"s": "ok", "message": "cancel accepted"}
        turns_up(broker, tag)
        await recover(client)
        assert any("CRITICAL" in a and "TWO exit orders" in a for a in world)
        assert (await orders.store.by_order_id(ACCOUNT_ID, stop_id)).in_doubt

    async def test_filled_closes_the_position_and_cancels_our_stop(self, world):
        broker, client, tag, stop_id = await self._placed()
        turns_up(broker, tag, status=2)
        await recover(client)
        assert any("CRITICAL" in a and "(filled)" in a for a in world)
        assert broker.working_stops == [] and broker.net == {SYMBOL: 0}
        [p] = await positions()
        assert p.status == "CLOSED"

    async def test_turning_up_already_cancelled_only_alerts(self, world):
        broker, client, tag, stop_id = await self._placed()
        turns_up(broker, tag, status=1)
        await recover(client)
        assert any("CRITICAL" in a and tag in a for a in world)
        protected_once(broker)                                  # our stop is untouched

    async def test_a_lost_stop_that_turns_up_becomes_the_position_stop(self, world):
        broker, client, tag, stop_id = await self._placed(lost_stop)
        late = turns_up(broker, tag, type_=3, status=6)
        late["stopPrice"] = 98.0
        await recover(client)
        assert [o["id"] for o in broker.working_stops] == [late["id"]]
        [p] = await positions()
        assert p.sl_order_id == late["id"]

    async def test_it_is_watched_on_later_days_too(self, world):
        broker, client, tag, stop_id = await self._placed()
        async with get_async_session() as s:
            await s.execute(text("UPDATE order_intents SET created_at = created_at - "
                                 "INTERVAL '3 days' WHERE tag = :t"), {"t": tag})
            await s.commit()
        assert [t.tag for t in await orders.store.lost_watched()] == [tag]
        await recover(client)                   # not expired, not released
        assert [t.tag for t in await orders.store.lost_watched()] == [tag]

    async def test_alone_it_is_not_a_second_exit(self, world):
        """Nothing beside it: a late working close is just the position's exit."""
        broker, client, tag, stop_id = await self._placed()
        await order_recovery.resolve_orders({}, "no clients")     # nothing readable: no harm


# --- A stop-loss the user placed by hand --------------------------------------------


def by_hand(broker, qty=10, trigger=97.0, tag=None, side=-1):
    order = {"symbol": SYMBOL, "qty": qty, "side": side, "type": 3, "stopPrice": trigger}
    if tag:
        order["orderTag"] = tag
    return broker._accept(order)


class TestStopPlacedByHand:
    async def _unprotected(self, clients):
        broker, client = await lost_close()
        clients["c"] = client
        return broker, client

    async def test_it_clears_the_banner_and_is_shown_as_manual(self, world, clients):
        broker, client = await self._unprotected(clients)
        assert len((await api("GET", "/orders/unprotected", client=client)).json()["positions"]) == 1
        world.clear()
        mine = by_hand(broker)
        assert (await api("GET", "/orders/unprotected", client=client)).json()["positions"] == []
        [p] = (await api("GET", "/positions", client=client)).json()["positions"]
        assert (p["stop_loss_manual"], p["stop_loss_live"]) == (True, False)
        await order_recovery.alert_unprotected("test")
        assert not any("NO STOP-LOSS" in a for a in world)
        assert mine["status"] == 6

    async def test_without_it_the_banner_stays(self, world, clients):
        broker, client = await self._unprotected(clients)
        [p] = (await api("GET", "/positions", client=client)).json()["positions"]
        assert p["stop_loss_manual"] is False
        by_hand(broker).update(status=1)             # cancelled
        assert len((await api("GET", "/orders/unprotected", client=client)).json()["positions"]) == 1

    @pytest.mark.parametrize("make", [
        lambda b: by_hand(b, qty=4),                  # not all of it
        lambda b: by_hand(b, side=1),                 # the wrong way round
        lambda b: b._accept({"symbol": SYMBOL, "qty": 10, "side": -1, "type": 1,
                             "stopPrice": 0}),        # a limit order is not a stop
    ])
    async def test_only_a_stop_for_all_of_it_counts(self, world, clients, make):
        broker, client = await self._unprotected(clients)
        make(broker)
        assert len((await api("GET", "/orders/unprotected", client=client)).json()["positions"]) == 1

    async def test_one_of_ours_is_not_a_manual_stop(self, world, clients):
        broker, client = await self._unprotected(clients)
        by_hand(broker, tag=orders.new_tag())          # looks like ours: not "placed by hand"
        assert len((await api("GET", "/orders/unprotected", client=client)).json()["positions"]) == 1

    async def test_it_is_never_modified_or_cancelled(self, world, clients, monkeypatch):
        broker, client = await self._unprotected(clients)
        mine = by_hand(broker)
        sent = len(broker.sent)
        cancelled, modified = [], []
        real_cancel = broker.cancel_order
        broker.cancel_order = lambda d: (cancelled.append(d), real_cancel(d))[1]
        broker.update_order = lambda d: (modified.append(d), {"s": "ok"})[1]
        for _ in range(3):
            await recover(client)
        # A trailing move, a square-off, a loss-limit exit: none touches it.
        change = await orders.modify_stop(client, ACCOUNT_ID, mine["id"], 99.0)
        assert change.status == "not_sent" and not change.success
        assert await close(client) is False
        assert (await api("POST", f"/orders/positions/{(await positions())[0].id}/close",
                          client=client, confirm="CLOSE SIM", quantity=10)).status_code == 409
        assert cancelled == [] and modified == [] and len(broker.sent) == sent
        assert mine["status"] == 6 and mine["stopPrice"] == 97.0
        assert any("stop-loss you placed yourself" in a for a in world)

    async def test_this_app_does_not_place_a_second_stop_beside_it(self, world, clients):
        broker, client = await self._unprotected(clients)
        await sent_minutes_ago(6)
        by_hand(broker)
        sent = len(broker.sent)
        r = await place_stop(client)
        assert r.status_code == 409 and "you placed yourself" in r.json()["detail"]
        assert len(broker.sent) == sent

    async def test_a_stop_put_back_after_a_rejection_is_not_added_beside_it(self, world, clients):
        broker, client = await self._unprotected(clients)
        by_hand(broker)
        sent = len(broker.sent)
        assert await order_recovery.restore_stop_after_rejection(
            client, ACCOUNT_ID, SYMBOL, "LONG", 98.0, why="test") is None
        assert len(broker.sent) == sent

    @pytest.mark.parametrize("by_the_user", [False, True])
    async def test_recovery_does_not_restore_a_stop_beside_it(
            self, world, clients, by_the_user):
        broker = FakeBroker()
        client = client_for(broker)
        clients["c"] = client
        await enter(client)
        [stop] = broker.working_stops
        stop["status"] = 1                           # cancelled at FYERS...
        await orders.store.mark((await orders.store.by_order_id(
            ACCOUNT_ID, stop["id"])).tag, orders.CANCELLED)
        [p] = await positions()
        p.sl_order_id = None                         # ...and no longer our exit
        if by_the_user:
            by_hand(broker)
        sent = len(broker.sent)
        await order_recovery._restore_stop(client, p, 10)
        # Control: with nothing else working, recovery puts one back.
        assert len(broker.sent) == sent + (0 if by_the_user else 1)


# --- The conditions, one by one, as the function itself judges them ------------------


class _Setup:
    """A lost order as a real row (its wait comes from the database's clock),
    and order_recovery.never_arrived_problems with its own fresh FYERS read."""

    @pytest.fixture(autouse=True)
    def _db(self, world):
        yield

    async def setup(self, **kw):
        from types import SimpleNamespace
        broker = FakeBroker()
        broker.net[SYMBOL] = kw.get("net", 10)
        broker.book_up = kw.get("book_up", True)
        broker.positions_up = kw.get("positions_up", True)
        position = SimpleNamespace(symbol=SYMBOL, direction=kw.get("direction", "LONG"),
                                   quantity=10)
        tag = "SA" + secrets.token_hex(12)
        await orders.store.record(tag, ACCOUNT_ID, SYMBOL, orders.CLOSE, {}, None, None)
        await orders.store.attempted(tag)
        async with get_async_session() as session:
            await session.execute(text(
                "UPDATE order_intents SET created_at = NOW() - make_interval(secs => :s) "
                "WHERE tag = :t"), {"s": kw.get("age", 600), "t": tag})
            await session.commit()
        lost = [await orders.store.get(tag)]
        return broker, position, lost

    async def problem(self, broker, position, lost, typed=PHRASE):
        return await order_recovery.never_arrived_problems(
            client_for(broker), position, lost, typed)


class TestNeverArrivedProblems(_Setup):
    """Each condition directly: the route checks some of them first."""

    async def test_all_five_hold(self):
        broker, position, lost = await self.setup()
        assert await self.problem(broker, position, lost) is None

    async def test_the_wait(self):
        broker, position, lost = await self.setup(age=240)
        assert "wait 1 more minute" in await self.problem(broker, position, lost)

    @pytest.mark.parametrize("net", [9, 11, 0, -10])
    async def test_the_whole_position_must_be_held(self, net):
        broker, position, lost = await self.setup(net=net)
        assert "not the full LONG 10" in await self.problem(broker, position, lost)

    async def test_a_short_must_be_held_short(self):
        broker, position, lost = await self.setup(net=-10, direction="SHORT")
        assert await self.problem(broker, position, lost) is None
        await orders.store.mark(lost[0].tag, orders.REJECTED)    # frees the close slot
        broker, position, lost = await self.setup(net=10, direction="SHORT")
        assert "not the full SHORT" in await self.problem(broker, position, lost)

    async def test_positions_must_be_readable(self):
        broker, position, lost = await self.setup(positions_up=False)
        assert "positions can't be read" in await self.problem(broker, position, lost)

    async def test_the_order_book_must_be_readable(self):
        broker, position, lost = await self.setup(book_up=False)
        assert "order book can't be read" in await self.problem(broker, position, lost)

    async def test_no_working_order_of_any_kind(self):
        broker, position, lost = await self.setup()
        broker._accept({"symbol": SYMBOL, "qty": 1, "side": 1, "type": 1, "stopPrice": 0})
        assert "working order" in await self.problem(broker, position, lost)

    async def test_a_working_order_in_another_symbol_does_not_matter(self):
        broker, position, lost = await self.setup()
        broker._accept({"symbol": "NSE:OTHER-EQ", "qty": 1, "side": 1, "type": 1, "stopPrice": 0})
        assert await self.problem(broker, position, lost) is None

    async def test_the_second_confirmation(self):
        broker, position, lost = await self.setup()
        assert "both could fill" in await self.problem(broker, position, lost, None)


# --- The wait: the database's clock, from the send attempt ---------------------------


class TestTheWaitIsTheDatabasesFromTheSend(_Setup):
    """REVIEW_9: the app's clock can't move it; creating an order long before
    sending it can't shorten it; a restart can't reset it."""

    async def test_the_app_clock_jumped_forward_is_refused_and_alerted(
            self, every_alert, monkeypatch):
        broker, position, lost = await self.setup(age=10)
        real = order_recovery.datetime

        class Ahead(real):
            @classmethod
            def now(cls, tz=None):
                return real.now(tz) + timedelta(minutes=10)
        monkeypatch.setattr(order_recovery, "datetime", Ahead)
        monkeypatch.setattr(orders, "datetime", Ahead)
        before = len(every_alert)
        reason = await self.problem(broker, position, lost)
        assert "differ" in reason
        assert len(every_alert) == before + 1 and "CRITICAL" in every_alert[-1]

    async def test_the_app_clock_jumped_backward_is_refused_and_alerted(
            self, every_alert, monkeypatch):
        broker, position, lost = await self.setup(age=600)    # the wait is over
        real = order_recovery.datetime

        class Behind(real):
            @classmethod
            def now(cls, tz=None):
                return real.now(tz) - timedelta(minutes=10)
        monkeypatch.setattr(order_recovery, "datetime", Behind)
        reason = await self.problem(broker, position, lost)
        assert "differ" in reason and len(every_alert) >= 1

    async def test_a_small_skew_is_tolerated(self, monkeypatch):
        broker, position, lost = await self.setup(age=600)
        real = order_recovery.datetime

        class Slightly(real):
            @classmethod
            def now(cls, tz=None):
                return real.now(tz) + timedelta(seconds=3)
        monkeypatch.setattr(order_recovery, "datetime", Slightly)
        assert await self.problem(broker, position, lost) is None

    async def test_a_jumped_app_clock_never_shortens_the_wait(self, monkeypatch):
        """Even with the skew check out of the picture, elapsed time is the
        database's: only the database's NOW() decides."""
        broker, position, lost = await self.setup(age=10)
        real = order_recovery.datetime

        class Ahead(real):
            @classmethod
            def now(cls, tz=None):
                return real.now(tz) + timedelta(minutes=10)
        monkeypatch.setattr(order_recovery, "datetime", Ahead)
        monkeypatch.setattr(order_recovery, "CLOCK_SKEW_SECONDS", 10 ** 6)
        monkeypatch.setattr(orders, "datetime", Ahead)
        assert "wait" in await self.problem(broker, position, lost)
        assert (await order_recovery.wait_left_seconds(lost))[lost[0].tag] > 250

    async def test_an_old_created_at_with_a_recent_send_still_waits(self):
        from types import SimpleNamespace
        tag = "SA" + "cd34" * 6
        await orders.store.record(tag, ACCOUNT_ID, SYMBOL, orders.CLOSE, {}, None, None)
        async with get_async_session() as session:
            await session.execute(text(
                "UPDATE order_intents SET created_at = NOW() - INTERVAL '30 minutes' "
                "WHERE tag = :t"), {"t": tag})
            await session.commit()
        await orders.store.attempted(tag)      # sent now, recorded half an hour ago
        lost = [await orders.store.get(tag)]
        broker = FakeBroker()
        broker.net[SYMBOL] = 10
        position = SimpleNamespace(symbol=SYMBOL, direction="LONG", quantity=10)
        assert "wait 5 more minutes" in await self.problem(broker, position, lost)

    async def test_the_send_moment_is_set_once_by_the_database(self):
        tag = "SA" + "ef56" * 6
        await orders.store.record(tag, ACCOUNT_ID, SYMBOL, orders.CLOSE, {}, None, None)
        async with get_async_session() as session:
            [before] = (await session.execute(text(
                "SELECT sent_after FROM order_intents WHERE tag = :t"), {"t": tag})).first()
        assert before is None                  # recorded, not yet sent
        await orders.store.attempted(tag)
        await orders.store.mark(tag, orders.UNKNOWN)
        async with get_async_session() as session:
            [first] = (await session.execute(text(
                "SELECT sent_after FROM order_intents WHERE tag = :t"), {"t": tag})).first()
        assert first is not None
        await orders.store.mark(tag, orders.RESOLVED)
        async with get_async_session() as session:
            [later] = (await session.execute(text(
                "SELECT sent_after FROM order_intents WHERE tag = :t"), {"t": tag})).first()
        assert later == first                  # later statuses never move it

    async def test_a_send_moment_that_was_never_recorded_is_refused(self):
        broker, position, lost = await self.setup()
        async with get_async_session() as session:
            await session.execute(text(
                "UPDATE order_intents SET sent_after = NULL WHERE tag = :t"),
                {"t": lost[0].tag})
            await session.commit()
        assert "isn't recorded" in await self.problem(broker, position, lost)

    async def test_the_wait_survives_a_restart(self, monkeypatch):
        """Nothing about it is in memory: a fresh process reads the same row."""
        broker, position, lost = await self.setup(age=120)
        assert re.search("wait [34] more minutes", await self.problem(broker, position, lost))
        monkeypatch.setattr(orders, "store", type(orders.store)())   # a new process
        assert re.search("wait [34] more minutes", await self.problem(broker, position, lost))


# --- The live test order tightens its stop -------------------------------------------


class TestLiveTestOrderModifies:
    @pytest.fixture(autouse=True)
    def fast(self, monkeypatch):
        monkeypatch.setattr(live_test_order, "POLL_SECONDS", 0)
        monkeypatch.setattr(orders, "_LOOK_UP_DELAYS", (0, 0, 0))

    async def run(self, broker):
        r = await api("POST", "/orders/live-test", client=client_for(broker),
                      account_id=ACCOUNT_ID, symbol=SYMBOL, confirm="BUY 1 SIM")
        assert r.status_code == 200
        return r.json()

    async def test_the_stop_is_tightened_by_one_tick_and_fyers_shows_it(
            self, world, every_alert):
        broker = FakeBroker()
        result = await self.run(broker)
        assert result["passed"], result
        steps = [s["step"] for s in result["steps"]]
        assert steps == [
            "buy 1 at market", "buy filled", "stop-loss placed", "stop-loss working",
            "stop-loss tightened by one tick", "stop-loss cancelled", "sell 1 at market",
            "sell filled", "FYERS shows it flat"]
        tick = result["steps"][4]
        assert tick["was"] == 98.0 and tick["wanted"] == 98.01 and tick["fyers_shows"] == 98.01
        # Through orders.modify_stop, to the SDK's modify call: one call, the stop's id.
        [change] = broker.modified
        assert (change["id"], change["type"], change["stopPrice"]) == ("O2", 3, 98.01)
        assert broker.net == {SYMBOL: 0}

    async def test_it_goes_through_orders_modify_stop(self, world, every_alert, monkeypatch):
        seen = []
        real = orders.modify_stop

        async def spy(client, account_id, order_id, price):
            seen.append((order_id, price))
            return await real(client, account_id, order_id, price)
        monkeypatch.setattr(orders, "modify_stop", spy)
        assert (await self.run(FakeBroker()))["passed"]
        assert seen == [("O2", 98.01)]

    async def test_a_failed_change_keeps_the_original_stop_and_says_so(
            self, world, every_alert):
        broker = FakeBroker()
        broker.update_order = lambda d: {"s": "error", "message": "RED:Modification failed"}
        result = await self.run(broker)
        assert not result["passed"]
        tick = next(s for s in result["steps"] if s["step"] == "stop-loss tightened by one tick")
        assert tick["ok"] is False and "original stop-loss (98.0) is kept" in tick["message"]
        # ...and the cycle went on: cancelled, sold, flat.
        assert [s["ok"] for s in result["steps"] if s["step"] != tick["step"]] == [True] * 8
        assert broker.orders[1]["stopPrice"] == 98.0 and broker.net == {SYMBOL: 0}

    async def test_a_change_fyers_does_not_show_is_a_failure(self, world, every_alert):
        broker = FakeBroker()
        broker.update_order = lambda d: {"s": "ok", "id": d["id"], "message": "modified"}
        result = await self.run(broker)            # "ok", but the trigger didn't move
        tick = next(s for s in result["steps"] if s["step"] == "stop-loss tightened by one tick")
        assert tick["ok"] is False and not result["passed"]

    async def test_a_rejected_sell_puts_back_the_tightened_stop(self, world, every_alert):
        broker = FakeBroker("ok", "ok", "reject")
        result = await self.run(broker)
        assert not result["passed"]
        [back] = broker.working_stops
        assert back["stopPrice"] == 98.01 and back["qty"] == 1
