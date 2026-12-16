"""Every order reaches FYERS at most once, whatever the network does.

The real order code and FYERS client, against a fake broker.
"""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import stat
from sqlalchemy import select, text

from backend.api.routes import paper_trading as pt
from backend.core import crash_recovery
from backend.core.live_executor import LiveTradeRequest, execute_live_trade
from backend.database import close_engine, get_async_session
from backend.models.account import Account  # noqa: F401  (positions refer to it)
from backend.models.position import Position
from backend.services import critical_alert, order_recovery, orders
from backend.services.broker_api import OrderResponse
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID, reset_db

SYMBOL = "NSE:SIM-EQ"
MARKET = {"symbol": SYMBOL, "qty": 10, "type": 2, "side": 1, "stopPrice": 0}


@pytest.fixture
def alerts(monkeypatch):
    found = []

    async def alert(key, message):
        found.append(message)

    for module in (pt, orders, order_recovery, critical_alert):
        monkeypatch.setattr(module, "send_critical_alert", alert)
    import backend.core.live_executor as ex
    monkeypatch.setattr(ex, "send_critical_alert", alert)
    monkeypatch.setattr(pt, "_CLOSE_FILL_POLL_SECONDS", 0)
    return found


async def send(broker, purpose=orders.ENTRY, order=MARKET):
    return await orders.send(client_for(broker), ACCOUNT_ID, order, purpose)


class TestSend:
    async def test_normal(self, alerts, order_store):
        broker = FakeBroker()
        resp = await send(broker)
        assert resp.success and resp.order_id == "O1" and len(broker.sent) == 1
        [row] = order_store.rows.values()
        assert row.status == orders.ACCEPTED and alerts == []

    async def test_every_order_has_its_own_valid_tag(self, alerts):
        broker = FakeBroker()
        for _ in range(20):
            await send(broker)
        tags = [o["orderTag"] for o in broker.sent]
        assert len(set(tags)) == 20
        assert all(t.isalnum() and 1 <= len(t) <= 30 for t in tags)    # FYERS' rule

    async def test_recorded_before_it_is_sent(self, alerts, order_store):
        broker = FakeBroker()
        seen = []
        real = broker.place_order
        broker.place_order = lambda data: (seen.append(order_store.rows[data["orderTag"]].status),
                                           real(data))[1]
        await send(broker)
        assert seen == [orders.SENDING]

    @pytest.mark.parametrize("fault", ["lost_after", "raise_after", "502", "201"])
    @pytest.mark.parametrize("purpose", [orders.ENTRY, orders.CLOSE, orders.STOP_LOSS])
    async def test_fyers_got_it_no_duplicate(self, alerts, order_store, fault, purpose):
        broker = FakeBroker(fault)
        resp = await send(broker, purpose)
        assert len(broker.sent) == 1 and len(broker.orders) == 1
        assert resp.success and resp.order_id == "O1" and alerts == []
        [row] = order_store.rows.values()
        assert (row.status, row.order_id) == (orders.ACCEPTED, "O1")

    @pytest.mark.parametrize("purpose", [orders.ENTRY, orders.CLOSE, orders.STOP_LOSS])
    async def test_never_arrived_is_still_not_sent_again(self, alerts, order_store, purpose):
        """Not being in the book proves nothing: the book can lag."""
        broker = FakeBroker("lost_before")
        resp = await send(broker, purpose)
        assert len(broker.sent) == 1 and resp.unknown and not resp.success
        assert [r.status for r in order_store.rows.values()] == [orders.UNKNOWN]
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL) and len(alerts) == 1

    @pytest.mark.parametrize("arrived", ["lost_after", "lost_before"])
    @pytest.mark.parametrize("purpose", [orders.ENTRY, orders.CLOSE, orders.STOP_LOSS])
    async def test_order_book_unavailable_no_resend_and_alert(
            self, alerts, order_store, arrived, purpose):
        broker = FakeBroker(arrived)
        broker.book_up = False
        resp = await send(broker, purpose)
        assert len(broker.sent) == 1
        assert resp.unknown and not resp.success
        assert [r.status for r in order_store.rows.values()] == [orders.UNKNOWN]
        assert "NOT KNOWN whether FYERS has it" in alerts[0]
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        assert not await orders.is_blocked(ACCOUNT_ID, "NSE:OTHER-EQ")

    async def test_only_the_trade_book_unavailable_counts_as_unknown(self, alerts):
        broker = FakeBroker("lost_before")
        broker.tradebook = lambda data=None: {"s": "error"}
        assert (await send(broker)).unknown and len(broker.sent) == 1

    async def test_a_book_without_tags_proves_nothing(self, alerts):
        broker = FakeBroker("lost_before")
        broker.orderbook = lambda data=None: {"s": "ok", "orderBook": [{"id": "9", "symbol": SYMBOL}]}
        assert (await send(broker)).unknown and len(broker.sent) == 1

    async def test_a_real_rejection_is_final(self, alerts):
        """FYERS uses the same code (-99) the SDK invents for network faults."""
        broker = FakeBroker("reject")
        resp = await send(broker)
        assert not resp.success and not resp.unknown and "Margin" in resp.message
        assert len(broker.sent) == 1

    async def test_arrived_but_rejected_there(self, alerts):
        broker = FakeBroker("lost_after")
        accept = broker._accept

        def rejected(data):
            order = accept(data)
            order.update(status=5, filledQty=0)
            return order
        broker._accept = rejected
        resp = await send(broker)
        assert not resp.success and not resp.unknown and len(broker.sent) == 1

    async def test_late_orderbook_visibility_does_not_duplicate_an_accepted_order(
            self, alerts, monkeypatch):
        """A readable-but-stale order/trade book is not proof the order is absent."""
        broker = FakeBroker("lost_after", "ok")
        actual_orderbook, actual_tradebook = broker.orderbook, broker.tradebook
        lookups = 0

        def delayed_orderbook(data=None):
            nonlocal lookups
            lookups += 1
            if lookups <= 3:
                return {"s": "ok", "orderBook": []}
            return actual_orderbook(data)

        def delayed_tradebook(data=None):
            if lookups <= 3:
                return {"s": "ok", "tradeBook": []}
            return actual_tradebook(data)

        broker.orderbook = delayed_orderbook
        broker.tradebook = delayed_tradebook
        monkeypatch.setattr(orders, "_LOOK_UP_DELAYS", (0, 0, 0))
        monkeypatch.setattr(orders, "send_critical_alert", AsyncMock())

        response = await send(broker)

        assert response.success
        assert len(broker.sent) == 1, "an accepted order was retried while broker books lagged"
        assert len(broker.orders) == 1

    @pytest.mark.parametrize("purpose", [orders.ENTRY, orders.CLOSE, orders.STOP_LOSS])
    @pytest.mark.parametrize("step", ["record", "attempted"])
    async def test_nothing_is_sent_unless_saved_first(self, alerts, order_store, purpose, step):
        setattr(order_store, step, AsyncMock(side_effect=RuntimeError("db down")))
        broker = FakeBroker()
        resp = await send(broker, purpose)
        assert broker.sent == [] and not resp.success and not resp.unknown
        assert "could not save it" in alerts[0]

    async def test_saved_earlier_may_be_sent_though_the_database_has_failed_since(
            self, alerts, order_store):
        tag = await orders.prepare(ACCOUNT_ID, MARKET, orders.STOP_LOSS)
        order_store.attempted = AsyncMock(side_effect=RuntimeError("db down"))
        broker = FakeBroker()
        resp = await orders.send(client_for(broker), ACCOUNT_ID, MARKET, orders.STOP_LOSS,
                                 tag=tag, prepared=True)
        assert resp.success and broker.sent[0]["orderTag"] == tag
        # ...and isn't mistaken for one that was never sent.
        await orders.withdraw(tag)
        assert order_store.rows[tag].status == orders.ACCEPTED
        assert not orders.never_sent(order_store.rows[tag])

    async def test_sent_while_nothing_could_be_noted_is_not_taken_for_unsent(
            self, alerts, order_store, monkeypatch):
        tag = await orders.prepare(ACCOUNT_ID, MARKET, orders.STOP_LOSS)
        attempted, mark = order_store.attempted, order_store.mark
        order_store.attempted = order_store.mark = AsyncMock(side_effect=RuntimeError("db down"))
        await orders.send(client_for(FakeBroker()), ACCOUNT_ID, MARKET, orders.STOP_LOSS,
                          tag=tag, prepared=True)
        order_store.attempted, order_store.mark = attempted, mark    # back up again
        await orders.withdraw(tag)
        assert order_store.rows[tag].status == orders.CREATED
        assert not orders.never_sent(order_store.rows[tag])
        # A new process knows it too, and puts it on record.
        monkeypatch.setattr(orders, "_sent", set())
        assert not orders.never_sent(order_store.rows[tag])
        await orders.replay_journal()
        assert order_store.rows[tag].status == orders.SENDING

    async def test_blocked_if_state_cannot_be_read(self, order_store):
        order_store.unresolved = AsyncMock(side_effect=RuntimeError("db down"))
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)


def test_calls_to_fyers_have_a_time_limit():
    import requests
    broker = FakeBroker()
    session = requests.Session()
    seen = {}
    session.request = lambda *a, **kw: seen.update(kw)
    broker.service = SimpleNamespace(session=session)
    client_for(broker)
    session.post("http://x")
    assert seen["timeout"] == (5, 15)


# --- Entries, closes and recovery, on the database ---------------------------


@pytest.fixture
async def world(alerts, monkeypatch):
    await reset_db()
    from backend.core.config import get_settings
    monkeypatch.setattr(get_settings(), "order_reconcile_seconds", 0)   # no waiting
    yield alerts
    await reset_db()
    await close_engine()


REQUEST = LiveTradeRequest(
    account_id=ACCOUNT_ID, symbol=SYMBOL, timeframe="15M", direction="LONG", quantity=10,
    entry_price=100.0, stop_loss_price=98.0, pattern_name="Hammer", confidence_score=80)


async def enter(client):
    async with get_async_session() as s:
        return await execute_live_trade(client, REQUEST, s)


async def recover(client):
    await order_recovery.resolve_orders({ACCOUNT_ID: client}, "Test")


async def positions():
    async with get_async_session() as s:
        return list((await s.execute(select(Position).order_by(Position.id))).scalars())


async def statuses():
    """Of the orders that were sent."""
    async with get_async_session() as s:
        return [tuple(r) for r in await s.execute(text(
            "SELECT purpose, status FROM order_intents "
            "WHERE NOT (status = 'CANCELLED' AND order_id IS NULL) ORDER BY purpose"))]


async def user_resolves(client, outcome):
    """Through the dashboard's API, as the admin."""
    from httpx import ASGITransport, AsyncClient
    from unittest.mock import patch
    from backend.api.auth import create_access_token
    from backend.main import app
    auth = SimpleNamespace(_managers={ACCOUNT_ID: client})
    headers = {"Authorization": f"Bearer {create_access_token({'sub': 'admin'})}"}
    with patch("backend.api.routes.orders.get_account_auth_manager", lambda: auth):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as ac:
            [order] = (await ac.get("/api/v1/orders/unresolved", headers=headers)).json()["orders"]
            assert order["needs_you"]
            return await ac.post(f"/api/v1/orders/{order['tag']}/resolve", headers=headers,
                                 json={"outcome": outcome, "confirm": "I CHECKED FYERS"})


async def admin_places_stop(client, *, lost_order_confirm=None):
    """Resolve sends nothing: the admin's own button, previewed then confirmed."""
    from httpx import ASGITransport, AsyncClient
    from unittest.mock import patch
    from backend.api.auth import create_access_token
    from backend.main import app
    auth = SimpleNamespace(_managers={ACCOUNT_ID: client})
    headers = {"Authorization": f"Bearer {create_access_token({'sub': 'admin'})}"}
    [p] = [p for p in await positions() if p.status == "OPEN"]
    with patch("backend.api.routes.orders.get_account_auth_manager", lambda: auth):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as ac:
            plan = (await ac.get(f"/api/v1/orders/positions/{p.id}/manual",
                                 headers=headers)).json()
            body = {"confirm": plan["stop_confirm"], "quantity": plan["quantity"]}
            if lost_order_confirm is not None:
                body["lost_order_confirm"] = lost_order_confirm
            return await ac.post(f"/api/v1/orders/positions/{p.id}/stop", headers=headers,
                                 json=body)


async def assert_manual_stop_requires_wait_and_clean_book(client, broker, quantity=10):
    """A resolved lost send needs delay, a fresh empty book and both phrases."""
    phrase = order_recovery.lost_order_phrase(SYMBOL)
    initial_sends = len(broker.sent)

    # Even a fully typed second confirmation cannot waive the configured wait.
    too_early = await admin_places_stop(client, lost_order_confirm=phrase)
    assert too_early.status_code == 409 and len(broker.sent) == initial_sends

    # The entire symbol book must be clear of every working order.
    foreign = broker._accept({"symbol": SYMBOL, "qty": 1, "side": 1,
                              "type": 1, "stopPrice": 0})
    async with get_async_session() as s:
        await s.execute(text("UPDATE order_intents SET created_at = NOW() - "
                             "INTERVAL '6 minutes' WHERE quarantined"))
        await s.commit()
    blocked = await admin_places_stop(client, lost_order_confirm=phrase)
    assert blocked.status_code == 409 and len(broker.sent) == initial_sends
    foreign["status"] = 1

    allowed = await admin_places_stop(client, lost_order_confirm=phrase)
    assert allowed.status_code == 200 and len(broker.sent) == initial_sends + 1
    [stop] = [order for order in broker.sent[initial_sends:] if order["type"] == 3]
    assert (stop["qty"], stop["type"], stop["side"]) == (quantity, 3, -1)
    assert len(broker.working_stops) == 1
    return allowed


async def add_position(**kw):
    values = dict(account_id=ACCOUNT_ID, symbol=SYMBOL, timeframe="15M", direction="LONG",
                  entry_price=100, quantity=10, sl_price=98, status="OPEN",
                  initial_sl_distance=2, opened_at=datetime.now(timezone.utc))
    async with get_async_session() as s:
        s.add(Position(**{**values, **kw}))
        await s.commit()


async def close(client, part=None):
    async with get_async_session() as s:
        [p] = (await s.execute(select(Position).where(Position.status == "OPEN"))).scalars()
        async with pt._position_lock:
            return await pt._close_live_position(client, p, "TEST", 101.0, s, part)


def protected_once(broker, qty=10):
    """Long ``qty`` with exactly one stop-loss for all of it."""
    assert broker.net == {SYMBOL: qty}
    assert [o["qty"] for o in broker.working_stops] == [qty]


@pytest.mark.database
class TestEntry:
    async def test_normal(self, world):
        broker = FakeBroker()
        assert (await enter(client_for(broker))).success
        protected_once(broker)
        assert await statuses() == [("ENTRY", "FILLED"), ("STOP_LOSS", "ACCEPTED")]
        assert not await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    async def test_both_answers_lost_still_one_position(self, world):
        broker = FakeBroker("lost_after", "lost_after")
        assert (await enter(client_for(broker))).success
        protected_once(broker)
        [p] = await positions()
        assert p.sl_order_id == broker.working_stops[0]["id"]

    async def test_unknown_entry_is_found_and_protected_once_the_book_is_back(self, world):
        broker = FakeBroker("lost_after")
        broker.book_up = False
        client = client_for(broker)
        result = await enter(client)
        assert result.error_code == "ENTRY_UNKNOWN" and await positions() == []
        await recover(client)                        # still down: nothing is sent
        assert len(broker.sent) == 1

        broker.book_up = True
        await recover(client)
        protected_once(broker)
        [p] = await positions()
        assert (p.quantity, p.direction, float(p.sl_price)) == (10, "LONG", 98.0)
        assert p.sl_order_id == broker.working_stops[0]["id"]
        assert not await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        await recover(client)                        # and that's the end of it
        protected_once(broker)

    async def test_unknown_entry_that_never_arrived_waits_for_the_user(self, world):
        broker = FakeBroker("lost_before")
        client = client_for(broker)
        await enter(client)
        for _ in range(3):
            await recover(client)
        assert broker.orders == [] and len(broker.sent) == 1
        assert await statuses() == [("ENTRY", "UNKNOWN")]
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        assert any("press Resolve" in a for a in world)

        assert (await user_resolves(client, "never_arrived")).status_code == 200
        assert not await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        assert len(broker.sent) == 1                 # resolving sends nothing for it

    async def test_found_by_its_position_when_the_books_lag(self, world):
        broker = FakeBroker("lost_after")
        client = client_for(broker)
        books = broker.orderbook, broker.tradebook
        broker.orderbook = lambda data=None: {"s": "ok", "orderBook": []}
        broker.tradebook = lambda data=None: {"s": "ok", "tradeBook": []}
        assert (await enter(client)).error_code == "ENTRY_UNKNOWN"
        await recover(client)
        protected_once(broker)
        broker.orderbook, broker.tradebook = books
        await recover(client)
        protected_once(broker)
        assert len(broker.of_type(2)) == 1

    async def test_unknown_stop_loss_is_attached_not_duplicated(self, world):
        broker = FakeBroker("ok", "lost_after")
        real = broker.place_order

        def book_fails_after_entry(data):
            broker.book_up = data["type"] == 2
            return real(data)
        broker.place_order = book_fails_after_entry
        client = client_for(broker)
        await enter(client)
        [p] = await positions()
        assert p.status == "OPEN" and p.sl_order_id is None
        assert len(broker.of_type(2)) == 1           # no panic exit

        broker.place_order, broker.book_up = real, True
        await recover(client)
        protected_once(broker)
        [p] = await positions()
        assert p.sl_order_id == broker.working_stops[0]["id"]

    async def test_unknown_stop_loss_is_never_placed_twice(self, world):
        broker = FakeBroker("ok", "lost_before")
        client = client_for(broker)
        await enter(client)
        for _ in range(3):
            await recover(client)
        assert len(broker.sent) == 2 and broker.working_stops == []
        assert len(await positions()) == 1           # recorded, and alerted on
        assert any("press Resolve" in a for a in world)

        # The user has looked: it isn't there. Resolving sends nothing...
        assert (await user_resolves(client, "never_arrived")).status_code == 200
        assert len(broker.sent) == 2 and broker.working_stops == []
        # ...the admin's separate button places its stop.
        assert (await assert_manual_stop_requires_wait_and_clean_book(
            client, broker)).status_code == 200
        protected_once(broker)

    async def test_failed_emergency_exit_is_not_forgotten(self, world):
        broker = FakeBroker("ok", "reject", "reject")     # entry, SL, emergency exit
        client = client_for(broker)
        assert (await enter(client)).error_code == "SL_REJECTED"
        assert any("NO STOP-LOSS" in a for a in world)
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        await recover(client)
        protected_once(broker)
        assert len(await positions()) == 1

    @pytest.mark.parametrize("held,sold", [(10, 10), (4, 4), (0, 0), (-10, 0)])
    async def test_emergency_exit_never_sells_more_than_is_held(self, world, held, sold):
        broker = FakeBroker("ok", "reject")
        real = broker.place_order

        def then_held(data):
            result = real(data)
            if len(broker.sent) == 2:       # after the stop-loss was refused
                broker.net = {SYMBOL: held} if held else {}
            return result
        broker.place_order = then_held
        await enter(client_for(broker))
        assert [o["qty"] for o in broker.sent[2:]] == ([sold] if sold else [])

    async def test_successful_emergency_exit_leaves_nothing(self, world):
        broker = FakeBroker("ok", "reject")
        client = client_for(broker)
        await enter(client)
        await recover(client)
        assert broker.net == {SYMBOL: 0} and await positions() == []
        assert len(broker.orders) == 2 and not await orders.is_blocked(ACCOUNT_ID, SYMBOL)


@pytest.mark.database
class TestRestartMidOrder:
    """The process dies at each point of an entry; startup recovery runs."""

    async def _crash(self, monkeypatch, broker, purpose, when):
        class Died(BaseException):
            pass
        client = client_for(broker)
        real = client.place_order

        async def dying(payload):
            is_it = (payload["type"] == 2) == (purpose == "entry")
            if is_it and when == "before":
                raise Died
            resp = await real(payload)
            if is_it and when == "after":
                raise Died
            return resp

        client.place_order = dying
        with pytest.raises(Died):
            await enter(client)
        return client_for(broker)       # a new process

    async def _restart(self, client):
        async with get_async_session() as s:
            await crash_recovery.CrashRecoveryManager().run_startup_recovery(
                [ACCOUNT_ID], s, {ACCOUNT_ID: client})

    async def test_saved_but_never_sent(self, world):
        """Died before the first order was even attempted: nothing to ask anyone."""
        orders._ensure_journal()        # (as orders.prepare does first)
        request = {"direction": "LONG", "quantity": 10}
        await orders.store.record("T1", ACCOUNT_ID, SYMBOL, orders.ENTRY, {}, None, request)
        broker = FakeBroker()
        await self._restart(client_for(broker))
        assert broker.sent == [] and not await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    async def test_while_the_entry_was_being_sent(self, world, monkeypatch):
        broker = FakeBroker()
        client = await self._crash(monkeypatch, broker, "entry", "before")
        await self._restart(client)
        # It can't be known that it wasn't sent, so it isn't sent again.
        assert broker.orders == [] and await positions() == []
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    @pytest.mark.parametrize("purpose,when", [("entry", "after"), ("sl", "after")])
    async def test_after_the_entry_was_sent(self, world, monkeypatch, purpose, when):
        broker = FakeBroker()
        client = await self._crash(monkeypatch, broker, purpose, when)
        await self._restart(client)
        # One entry, one stop-loss, one row — and not sold off as an orphan.
        protected_once(broker)
        assert len(broker.of_type(2)) == 1 and len(broker.of_type(3)) == 1
        [p] = await positions()
        assert p.status == "OPEN" and p.sl_order_id == broker.of_type(3)[0]["id"]

    async def test_while_the_stop_loss_was_being_sent(self, world, monkeypatch):
        broker = FakeBroker()
        client = await self._crash(monkeypatch, broker, "sl", "before")
        await self._restart(client)
        [p] = await positions()
        assert (p.status, p.sl_order_id) == ("OPEN", None) and broker.net == {SYMBOL: 10}
        assert len(broker.sent) == 1 and any("UNCONFIRMED" in a for a in world)
        await user_resolves(client, "never_arrived")
        assert len(broker.sent) == 1                 # Resolve sends nothing
        assert (await assert_manual_stop_requires_wait_and_clean_book(
            client, broker)).status_code == 200
        protected_once(broker)

    async def test_book_unreadable_at_startup_sends_nothing(self, world, monkeypatch):
        broker = FakeBroker()
        client = await self._crash(monkeypatch, broker, "entry", "after")
        broker.book_up = False
        await self._restart(client)
        assert len(broker.sent) == 1                 # only the entry
        assert any("sends NO orders until" in a for a in world)
        broker.book_up = True
        await recover(client)
        protected_once(broker)

    @pytest.mark.parametrize("what", ["book_up", "positions_up"])
    async def test_no_order_at_all_until_the_broker_has_been_read(
            self, world, monkeypatch, what):
        monkeypatch.setattr(orders, "_ready", set())         # a new process
        broker = FakeBroker()
        client = client_for(broker)
        setattr(broker, what, False)
        assert not (await enter(client)).success
        for purpose in (orders.ENTRY, orders.CLOSE, orders.STOP_LOSS):
            assert not (await orders.send(client, ACCOUNT_ID, MARKET, purpose)).success
        assert broker.sent == [] and any("since the restart" in a for a in world)
        setattr(broker, what, True)
        await reset_db()
        assert (await enter(client)).success
        protected_once(broker)

    async def test_closed_at_the_broker_while_we_were_down(self, world):
        """FYERS lists a position closed today with quantity 0."""
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        for o in broker.working_stops:
            o["status"] = 1
        sent = len(broker.sent)
        broker.net = {SYMBOL: 0}
        await self._restart(client)
        assert (await positions())[0].status == "CLOSED" and len(broker.sent) == sent

    async def test_not_listed_at_the_broker_is_not_closed(self, world):
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        sent = len(broker.sent)
        broker.net = {}
        await self._restart(client)
        await recover(client)
        assert await close(client) is False
        assert (await positions())[0].status == "OPEN" and len(broker.sent) == sent
        assert len(broker.working_stops) == 1
        assert any("doesn't list it. NOT assuming" in a for a in world)

    async def test_not_listed_but_from_an_earlier_day_is_closed(self, world):
        """An intraday position can't have outlived its day."""
        await add_position(opened_at=datetime.now(timezone.utc) - timedelta(days=1))
        broker = FakeBroker()
        await self._restart(client_for(broker))
        assert (await positions())[0].status == "CLOSED" and broker.sent == []

    @pytest.mark.parametrize("purpose,when", [("entry", "after"), ("sl", "after")])
    async def test_killed_outright(self, world, monkeypatch, purpose, when):
        """No chance to tidy up: the prepared orders are left behind as CREATED."""
        with monkeypatch.context() as m:
            m.setattr(orders, "withdraw", AsyncMock())
            broker = FakeBroker()
            client = await self._crash(m, broker, purpose, when)
        monkeypatch.setattr(orders, "_sent", set())
        await self._restart(client)
        await recover(client)
        protected_once(broker)
        assert not await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    async def test_partly_closed_while_we_were_down(self, world, monkeypatch):
        monkeypatch.setattr(orders, "_ready", set())
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        monkeypatch.setattr(orders, "_ready", set())
        broker.net = {SYMBOL: 3}                             # 7 were sold by hand
        await self._restart(client)
        assert any("FYERS has 3" in a for a in world)
        await close(client)
        assert broker.sent[-1]["qty"] == 3 and broker.net == {SYMBOL: 0}

    async def test_ordinary_orphan_is_still_closed(self, world):
        broker = FakeBroker()
        broker.net = {"NSE:ORPHAN-EQ": 5}
        await self._restart(client_for(broker))
        [order] = broker.orders
        assert (order["symbol"], order["qty"], order["side"]) == ("NSE:ORPHAN-EQ", 5, -1)

    async def test_orphans_own_stop_is_cancelled_first(self, world):
        broker = FakeBroker()
        broker.net = {"NSE:ORPHAN-EQ": 5}
        broker._accept({"symbol": "NSE:ORPHAN-EQ", "qty": 5, "side": -1, "type": 3,
                        "stopPrice": 98, "orderTag": "SAold"})
        await self._restart(client_for(broker))
        assert broker.net == {"NSE:ORPHAN-EQ": 0} and broker.working_stops == []

    async def test_orphan_with_an_unresolved_order_is_left_alone(self, world):
        broker = FakeBroker()
        broker.net = {"NSE:ORPHAN-EQ": 5}
        await orders.store.record("T1", ACCOUNT_ID, "NSE:ORPHAN-EQ", orders.CLOSE, {}, None, None)
        await orders.store.attempted("T1")
        await self._restart(client_for(broker))
        assert broker.sent == [] and any("NOT closing" in a for a in world)

    async def test_orphan_with_someone_elses_order_is_left_alone(self, world):
        broker = FakeBroker()
        broker.net = {"NSE:ORPHAN-EQ": 5}
        broker._accept({"symbol": "NSE:ORPHAN-EQ", "qty": 5, "side": -1, "type": 3,
                        "stopPrice": 98})
        await self._restart(client_for(broker))
        assert broker.sent == [] and any("NOT closing" in a for a in world)

    async def test_mid_close(self, world, monkeypatch):
        """Dies just after the close order went out."""
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)

        class Died(BaseException):
            pass
        real = client.place_order

        async def dying(payload):
            await real(payload)
            raise Died
        client.place_order = dying
        with pytest.raises(Died):
            await close(client)
        assert broker.net == {SYMBOL: 0}

        sent = len(broker.sent)
        await self._restart(client_for(broker))
        # It's done: recorded as closed, nothing more is sent.
        assert len(broker.sent) == sent and broker.working_stops == []
        [p] = await positions()
        assert p.status == "CLOSED" and float(p.exit_price) == 100.0
        assert not await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    async def test_restart_after_close_ack_recovers_working_close_before_retry(
            self, world, monkeypatch):
        """The process can die after the intent is PLACED but before the row links it."""
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        broker.pending_market = True
        actual_send = orders.send

        class Died(BaseException):
            pass

        async def die_after_ack(*args, **kwargs):
            response = await actual_send(*args, **kwargs)
            if args[3] == orders.CLOSE:
                raise Died
            return response

        monkeypatch.setattr(orders, "send", die_after_ack)
        with pytest.raises(Died):
            await close(client)

        monkeypatch.setattr(orders, "send", actual_send)
        client = client_for(broker)  # a new process, same broker
        await recover(client)
        assert any(i.purpose == orders.CLOSE and i.status == orders.ACCEPTED
                   for i in await orders.store.unresolved(ACCOUNT_ID, SYMBOL))
        await close(client)

        working_closes = [o for o in broker.of_type(2) if o["status"] in orders.ORDER_LIVE]
        assert len(working_closes) == 1, "restart retry left duplicate working close orders"

    @pytest.mark.database
    async def test_db_outage_after_prepare_cannot_make_sent_close_look_unsent(
            self, world, monkeypatch, order_store):
        """A restart must not clear an accepted close when journaling the attempt failed."""
        broker = FakeBroker("lost_after")
        broker.pending_market = True
        broker.net[SYMBOL] = 10
        client = client_for(broker)
        await add_position(sl_order_id=None)
        close_payload = {**MARKET, "side": -1}
        # FYERS accepted the order, but its eventually consistent books hide it.
        broker.orderbook = lambda data=None: {"s": "ok", "orderBook": []}
        broker.tradebook = lambda data=None: {"s": "ok", "tradeBook": []}
        tag = await orders.prepare(ACCOUNT_ID, close_payload, orders.CLOSE)
        attempted, mark = order_store.attempted, order_store.mark
        monkeypatch.setattr(order_store, "attempted", AsyncMock(side_effect=RuntimeError("db down")))
        monkeypatch.setattr(order_store, "mark", AsyncMock(side_effect=RuntimeError("db down")))

        response = await orders.send(client, ACCOUNT_ID, close_payload, orders.CLOSE,
                                     tag=tag, prepared=True)
        assert response.unknown and len(broker.sent) == 1

        # A fresh process has neither the in-memory sent set nor durable evidence
        # that attempts was incremented. The broker books still lag.
        monkeypatch.setattr(order_store, "attempted", attempted)
        monkeypatch.setattr(order_store, "mark", mark)
        monkeypatch.setattr(orders, "_sent", set())
        monkeypatch.setattr(orders, "_ready", set())
        await order_recovery.resolve_orders({ACCOUNT_ID: client}, "restart")

        row = await order_store.get(tag)
        await close(client)       # loss-limit/square-off retry after recovery
        working_closes = [o for o in broker.of_type(2) if o["status"] in orders.ORDER_LIVE]
        assert len(working_closes) == 1, (
            f"restart treated {row.status} intent as unsent; working closes: {working_closes}")


@pytest.mark.database
class TestClose:
    async def _open(self, *answers):
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        broker.answers = list(answers)
        return broker, client

    async def test_lost_answer_found_in_the_book(self, world):
        broker, client = await self._open("lost_after")
        assert await close(client) is True
        assert broker.net == {SYMBOL: 0} and broker.working_stops == []
        await recover(client)
        assert not await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    async def test_close_that_never_arrived_is_neither_sent_again_nor_given_a_stop(self, world):
        """With a new stop, a close that does turn up would sell twice."""
        broker, client = await self._open("lost_before")
        assert await close(client) is False
        assert broker.net == {SYMBOL: 10} and broker.working_stops == []
        assert any("NO STOP-LOSS" in a and "Resolve" in a for a in world)
        sent = len(broker.sent)
        for _ in range(3):                           # e.g. square-off retries
            assert await close(client) is False
            await recover(client)
        assert len(broker.sent) == sent
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)

        # The user decides it did not fill. That sends nothing...
        assert (await user_resolves(client, "never_arrived")).status_code == 200
        assert len(broker.sent) == sent and broker.working_stops == []
        # ...the admin places a stop with its own button; then it can be closed.
        assert (await assert_manual_stop_requires_wait_and_clean_book(
            client, broker)).status_code == 200
        protected_once(broker)
        assert await close(client) is True
        assert broker.net == {SYMBOL: 0} and broker.working_stops == []

    @pytest.mark.parametrize("state", ["working", "filled"])
    async def test_close_that_turns_up_late(self, world, state):
        broker, client = await self._open("lost_after")
        broker.pending_market = True
        books = broker.orderbook, broker.tradebook
        # Keep the existing stop visible so its cancellation can be confirmed;
        # only the newly submitted close is hidden by the lagging books.
        visible_ids = {str(row["id"]) for row in broker.orderbook()["orderBook"]}
        broker.orderbook = lambda data=None: {"s": "ok", "orderBook": [
            row for row in books[0](data)["orderBook"] if str(row["id"]) in visible_ids]}
        broker.tradebook = lambda data=None: {"s": "ok", "tradeBook": [
            row for row in books[1](data)["tradeBook"] if str(row["orderNumber"]) in visible_ids]}
        assert await close(client) is False
        for _ in range(3):
            await recover(client)
        broker.orderbook, broker.tradebook = books
        late = broker.of_type(2)[-1]
        if state == "filled":
            late.update(status=2, filledQty=10, tradedPrice=100.0)
            broker._fill(late)
        sent = len(broker.sent)
        for _ in range(3):
            await recover(client)
        assert len(broker.sent) == sent and broker.working_stops == []
        [p] = await positions()
        if state == "filled":
            assert broker.net == {SYMBOL: 0} and p.status == "CLOSED"
            assert not await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        else:
            assert p.sl_order_id == late["id"]       # its standing exit
            broker.pending_market = False
            assert await close(client) is True       # cancels that, then sells once
            assert late["status"] == 1 and broker.net == {SYMBOL: 0}

    async def test_accepted_but_not_listed_is_not_taken_for_filled(self, world):
        broker, client = await self._open()
        broker.pending_market = True
        books = broker.orderbook
        broker.orderbook = lambda data=None: {"s": "ok", "orderBook": [
            o for o in books()["orderBook"] if o["type"] == 3]}
        assert await close(client) is False
        assert (await positions())[0].status == "OPEN"
        assert len([o for o in broker.of_type(2) if o["status"] == 6]) == 1
        assert await close(client) is False          # can't be cancelled for sure? no second one
        assert len([o for o in broker.of_type(2) if o["status"] == 6]) <= 1

    async def test_unknown_close_that_did_fill_is_recorded_from_the_position(self, world):
        """The books are down, but FYERS shows no position any more."""
        broker, client = await self._open("lost_after")
        real = broker.place_order

        def book_fails(data):
            broker.book_up = False
            return real(data)
        broker.place_order = book_fails
        assert await close(client) is False
        sent = len(broker.sent)
        assert await close(client) is True
        assert len(broker.sent) == sent and broker.net == {SYMBOL: 0}

    async def test_unjournaled_unknown_close_is_not_resent_while_database_is_down(
            self, world, monkeypatch):
        """With no database to save it in, no close is sent at all.

        Codex wrote this expecting one close; the rule is now none.
        """
        broker, client = await self._open("lost_after", "lost_after")
        broker.pending_market = True
        broker.book_up = False
        real_record = orders.store.record

        async def fail_close_record(tag, account_id, symbol, purpose, payload, parent, request):
            if purpose == orders.CLOSE:
                raise RuntimeError("database unavailable")
            await real_record(tag, account_id, symbol, purpose, payload, parent, request)

        monkeypatch.setattr(orders.store, "record", fail_close_record)
        assert await close(client) is False
        assert await close(client) is False

        working_closes = [o for o in broker.of_type(2) if o["status"] in orders.ORDER_LIVE]
        assert len(working_closes) == 0, "a close was sent without being saved first"
        assert len(broker.working_stops) == 1, "its stop-loss must stay at the broker"

    async def test_readable_book_without_the_close_is_no_reason_for_a_stop(self, world):
        broker, client = await self._open("lost_before")
        real = broker.place_order

        def book_fails(data):
            broker.book_up = False
            return real(data)
        broker.place_order = book_fails
        await close(client)
        broker.place_order, broker.book_up = real, True
        sent = len(broker.sent)
        for _ in range(3):
            await recover(client)
        assert len(broker.sent) == sent and broker.working_stops == []

    async def test_closing_works_with_an_order_already_filled_as_the_standing_exit(self, world):
        """A filled exit can't be cancelled, and is no reason to refuse."""
        broker, client = await self._open()
        stop = broker.working_stops[0]
        stop.update(status=2, filledQty=4, tradedPrice=98.0)
        broker.net[SYMBOL] = 6
        assert await close(client) is True
        assert broker.net == {SYMBOL: 0}


@pytest.mark.database
class TestNewTradesBlocked:
    async def test_symbol_takes_no_new_trades(self, world, monkeypatch):
        await orders.store.record("T1", ACCOUNT_ID, SYMBOL, orders.CLOSE, {}, None, None)
        await orders.store.attempted("T1")
        await orders.store.mark("T1", orders.UNKNOWN)
        monkeypatch.setattr(pt, "evaluate_preflight",
                            AsyncMock(return_value=SimpleNamespace(allowed=True, reason="")))
        ex = AsyncMock(return_value=SimpleNamespace(success=True, entry_order_id="1"))
        monkeypatch.setattr(pt, "execute_live_trade", ex)
        from backend.core.live_preflight import PreflightConfig
        from backend.core.trade_gate import TradePlan
        from tests.test_trade_gate import S
        D = Decimal
        plan = TradePlan(10, D(100), D(98), D(104), D(1), D(39), D(21), D(2))
        skipped = []

        async def place(symbol):
            return await pt._place_live(
                pt._Book(ACCOUNT_ID, S, None), {}, plan, symbol, "15M", "LONG", "Hammer",
                datetime.now(), 80, lambda code, why: skipped.append(code),
                PreflightConfig.defaults())

        assert await place(SYMBOL) is False and skipped == ["order_unresolved"]
        assert await place("NSE:OTHER-EQ") is True
        await orders.store.mark("T1", orders.RESOLVED)
        assert await place(SYMBOL) is True

    async def test_yesterdays_order_does_not_block_today(self, world):
        await orders.store.record("T1", ACCOUNT_ID, SYMBOL, orders.CLOSE, {}, None, None)
        async with get_async_session() as s:
            await s.execute(text("UPDATE order_intents SET created_at = NOW() - INTERVAL '1 day'"))
            await s.commit()
        assert not await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    async def test_an_entry_being_placed_right_now_is_left_alone(self, world):
        await orders.store.record("T1", ACCOUNT_ID, SYMBOL, orders.ENTRY, {}, None, {})
        await orders.store.attempted("T1")
        with orders.in_progress("T1"):
            await recover(client_for(FakeBroker()))
        assert await statuses() == [("ENTRY", "SENDING")]


@pytest.mark.database
class TestLivePartialExit:
    """Sell half at 1R: the stop always covers exactly what is left."""

    async def _open(self, *answers):
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        broker.answers = list(answers)
        broker.price = 102.0
        return broker, client

    async def test_sells_half_and_moves_the_stop_to_entry(self, world):
        broker, client = await self._open()
        assert await close(client, part=5) is False
        protected_once(broker, qty=5)
        assert broker.working_stops[0]["stopPrice"] == 100.0
        [p] = await positions()
        assert (p.status, p.quantity, p.partial_exit_qty) == ("OPEN", 5, 5)
        assert p.sl_order_id == broker.working_stops[0]["id"]

        broker.price = 104.0
        assert await close(client) is True
        [p] = await positions()
        assert broker.net == {SYMBOL: 0} and broker.working_stops == []
        assert p.quantity == 10 and float(p.pnl) == 5 * 2 + 5 * 4

    async def test_lost_answer(self, world):
        broker, client = await self._open("lost_after")
        await close(client, part=5)
        protected_once(broker, qty=5)

    async def test_never_arrived(self, world):
        broker, client = await self._open("lost_before")
        await close(client, part=5)
        for _ in range(3):
            await recover(client)
        assert broker.net == {SYMBOL: 10} and broker.working_stops == []
        await user_resolves(client, "never_arrived")
        assert broker.working_stops == []            # Resolve sends nothing
        assert (await assert_manual_stop_requires_wait_and_clean_book(
            client, broker)).status_code == 200
        protected_once(broker, qty=10)

    async def test_unknown_then_found(self, world):
        broker, client = await self._open("lost_after")
        real = broker.place_order

        def book_fails(data):
            broker.book_up = False
            return real(data)
        broker.place_order = book_fails
        await close(client, part=5)
        broker.place_order, broker.book_up = real, True
        await recover(client)
        protected_once(broker, qty=5)
        assert (await positions())[0].partial_exit_qty == 5

    async def test_rejected_leaves_it_whole_and_protected(self, world):
        broker, client = await self._open("reject")
        await close(client, part=5)
        protected_once(broker, qty=10)
        assert broker.working_stops[0]["stopPrice"] == 98.0

    async def test_stuck_order_is_cancelled(self, world):
        broker, client = await self._open()
        broker.pending_market = True
        await close(client, part=5)
        protected_once(broker, qty=10)


class DatabaseDown:
    """Every database call fails, from now on."""

    def __init__(self, monkeypatch):
        async def fail(*a, **kw):
            raise RuntimeError("database is down")
        for name in ("record", "mark", "attempted", "by_order_id", "unresolved", "unfinished",
                     "get", "finish_order", "last_child", "expired"):
            monkeypatch.setattr(orders.store, name, fail)

        def no_session():
            raise RuntimeError("database is down")
        from backend.services import loss_limit
        for module in (pt, orders, order_recovery, loss_limit):
            monkeypatch.setattr(module, "get_async_session", no_session)


@pytest.mark.database
class TestDatabaseDown:
    """No order of any kind goes out; stops at the broker stay; the user is told."""

    async def _open(self, monkeypatch):
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: client})
        return broker, client

    async def test_entry(self, world, monkeypatch):
        broker = FakeBroker()
        async with get_async_session() as s:
            DatabaseDown(monkeypatch)
            result = await execute_live_trade(client_for(broker), REQUEST, s)
        assert result.error_code == "NOT_SAVED" and broker.sent == [] and world

    @pytest.mark.parametrize("part", [None, 5], ids=["close", "partial exit at 1R"])
    async def test_close(self, world, monkeypatch, part):
        broker, client = await self._open(monkeypatch)
        async with get_async_session() as s:
            [p] = (await s.execute(select(Position))).scalars()
            DatabaseDown(monkeypatch)
            s.commit = AsyncMock(side_effect=RuntimeError("database is down"))
            # (Finding earlier exits needs the database, so it stops there.)
            assert await pt._close_live_position(client, p, "STOP_LOSS", 98.0, s, part) is False
        protected_once(broker)
        assert len(broker.sent) == 2 and any("still OPEN" in a for a in world)

    async def test_close_when_only_saving_fails(self, world, monkeypatch):
        broker, client = await self._open(monkeypatch)
        monkeypatch.setattr(orders.store, "record", AsyncMock(side_effect=RuntimeError("disk full")))
        assert await close(client) is False
        protected_once(broker)                       # the stop wasn't touched
        assert len(broker.sent) == 2 and any("could not save its close order" in a for a in world)

    async def test_square_off_at_1520(self, world, monkeypatch):
        broker, client = await self._open(monkeypatch)
        DatabaseDown(monkeypatch)
        await pt._execute_auto_squareoff()
        protected_once(broker)
        assert len(broker.sent) == 2 and any("SQUARE-OFF FAILED" in a for a in world)

    async def test_loss_limit_and_quote_outage_monitor(self, world, monkeypatch):
        from backend.services import loss_limit

        async def alert(key, message):
            world.append(message)
        monkeypatch.setattr(loss_limit, "send_critical_alert", alert)
        broker, client = await self._open(monkeypatch)
        DatabaseDown(monkeypatch)
        await loss_limit.check_loss_limits()
        protected_once(broker)
        assert len(broker.sent) == 2 and any("safety monitor can't run" in a for a in world)

    async def test_kill_switch(self, world, monkeypatch):
        broker, client = await self._open(monkeypatch)
        DatabaseDown(monkeypatch)
        with pytest.raises(RuntimeError):            # main.py and accounts.py alert on it
            await pt.close_live_positions("KILL_SWITCH")
        with pytest.raises(RuntimeError):
            await order_recovery.sweep_account(client, ACCOUNT_ID)
        protected_once(broker)
        assert len(broker.sent) == 2

    async def test_orphan(self, world, monkeypatch):
        broker = FakeBroker()
        broker.net = {"NSE:ORPHAN-EQ": 5}
        broker._accept({"symbol": "NSE:ORPHAN-EQ", "qty": 5, "side": -1, "type": 3,
                        "stopPrice": 98, "orderTag": "SAold"})
        monkeypatch.setattr(orders.store, "record", AsyncMock(side_effect=RuntimeError("db down")))
        await order_recovery.close_orphan(
            client_for(broker), ACCOUNT_ID, {"symbol": "NSE:ORPHAN-EQ", "netQty": 5}, "Test")
        assert broker.sent == [] and len(broker.working_stops) == 1 and world

    async def test_restoring_a_stop(self, world, monkeypatch):
        broker, client = await self._open(monkeypatch)
        async with get_async_session() as s:
            [p] = (await s.execute(select(Position))).scalars()
            DatabaseDown(monkeypatch)
            await pt._replace_protective_sl(client, p)
        assert len(broker.sent) == 2 and any("NO STOP-LOSS" in a for a in world)

    async def test_recovered_entry(self, world, monkeypatch):
        from backend.core.live_executor import protect_entry
        broker = FakeBroker()
        async with get_async_session() as s:
            DatabaseDown(monkeypatch)
            result = await protect_entry(client_for(broker), REQUEST, s, "T", "O1")
        assert result.error_code == "NOT_SAVED" and broker.sent == []

    async def test_failing_between_entry_and_stop_loss(self, world, monkeypatch):
        """The stop-loss was saved along with the entry, so it still goes out."""
        broker = FakeBroker()
        real = broker.place_order

        def then_fails(data):
            if data["type"] == 2:
                DatabaseDown(monkeypatch)
            return real(data)
        broker.place_order = then_fails
        async with get_async_session() as s:
            await execute_live_trade(client_for(broker), REQUEST, s)
        protected_once(broker)

    async def test_new_trades(self, world, monkeypatch):
        monkeypatch.setattr(pt, "_get_fyers_client", lambda: None)
        DatabaseDown(monkeypatch)
        assert await pt._load_books("LIVE", {ACCOUNT_ID: None}, {"errors": []}) == {}
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)


def test_every_order_goes_through_the_one_place_that_saves_it_first():
    """Any new code that talks to FYERS directly has to be noticed here."""
    import ast
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "backend"
    found = []
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Attribute) and node.attr in (
                    "place_order", "place_basket_orders", "exit_positions", "place_gtt_order",
                    "convert_position", "place_multileg_order"):
                found.append((path.relative_to(root).as_posix(), node.attr))
    assert sorted(found) == [
        ("services/fyers_client.py", "place_order"),
        ("services/orders.py", "place_order"),
    ]   # (exit_positions is gone; see tests/test_order_path_guard.py for the rest)


@pytest.mark.database
class TestResolveButton:
    async def _call(self, method, path="", user="admin", client=None, **body):
        from unittest.mock import patch
        from httpx import ASGITransport, AsyncClient
        from backend.api.auth import create_access_token
        from backend.main import app
        auth = SimpleNamespace(_managers={ACCOUNT_ID: client})
        headers = {"Authorization": f"Bearer {create_access_token({'sub': user})}"}
        with patch("backend.api.routes.orders.get_account_auth_manager", lambda: auth):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as ac:
                return await ac.request(method, f"/api/v1/orders{path}", headers=headers,
                                        json=body or None)

    async def _unknown(self):
        broker = FakeBroker("lost_before")
        client = client_for(broker)
        await enter(client)
        [order] = (await self._call("GET", "/unresolved")).json()["orders"]
        return broker, client, order

    async def test_listed(self, world):
        _, _, order = await self._unknown()
        assert (order["symbol"], order["purpose"], order["side"], order["quantity"]) == (
            SYMBOL, "ENTRY", "BUY", 10)

    async def test_nothing_listed_normally(self, world):
        await enter(client_for(FakeBroker()))
        assert (await self._call("GET", "/unresolved")).json()["orders"] == []

    @pytest.mark.parametrize("user,confirm,status", [
        ("viewer", "I CHECKED FYERS", 403), ("admin", "", 400), ("admin", "yes", 400)])
    async def test_admin_and_confirmation(self, world, user, confirm, status):
        _, client, order = await self._unknown()
        r = await self._call("POST", f"/{order['tag']}/resolve", user, client,
                             outcome="never_arrived", confirm=confirm)
        assert r.status_code == status and await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    async def test_not_before_the_window_is_over(self, world, monkeypatch):
        from backend.core.config import get_settings
        _, client, order = await self._unknown()
        monkeypatch.setattr(get_settings(), "order_reconcile_seconds", 60)
        assert (await self._call("GET", "/unresolved")).json()["orders"][0]["needs_you"] is False
        r = await self._call("POST", f"/{order['tag']}/resolve", client=client,
                             outcome="never_arrived", confirm="I CHECKED FYERS")
        assert r.status_code == 409

    async def test_fyers_is_shown_but_does_not_decide(self, world):
        """Resolve is the user's decision: FYERS' books are information only."""
        broker, client, order = await self._unknown()
        broker._accept({**MARKET, "orderTag": order["tag"]})     # it has turned up
        shown = (await self._call("GET", f"/{order['tag']}/fyers", client=client)).json()
        assert "can lag" in shown["note"]
        assert [o["orderTag"] for o in shown["orders"]] == [f"1:{order['tag']}"]
        r = await self._call("POST", f"/{order['tag']}/resolve", client=client,
                             outcome="not_filled", confirm="I CHECKED FYERS", shown=shown)
        assert r.status_code == 200 and len(broker.sent) == 1
        assert (await orders.store.get(order["tag"])).status == orders.RESOLVED

    async def test_filled(self, world):
        broker, client, order = await self._unknown()
        r = await self._call("POST", f"/{order['tag']}/resolve", client=client,
                             outcome="filled", confirm="I CHECKED FYERS", fill_price=100.5)
        assert r.status_code == 200 and not await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        assert len(broker.sent) == 1                 # nothing sent
        # Recorded, and shown as having no stop-loss until the admin places one.
        [p] = await positions()
        assert (p.status, p.sl_order_id, float(p.entry_price)) == ("OPEN", None, 100.5)
        [warning] = (await self._call("GET", "/unprotected")).json()["positions"]
        assert warning["warning"] == (
            "⚠ SIM has NO STOP-LOSS. Check FYERS, then place one or close it.")

    async def test_only_once(self, world):
        _, client, order = await self._unknown()
        for status in (200, 404):
            r = await self._call("POST", f"/{order['tag']}/resolve", client=client,
                                 outcome="never_arrived", confirm="I CHECKED FYERS")
            assert r.status_code == status

    async def test_who_resolved_it_is_recorded(self, world):
        _, client, order = await self._unknown()
        await self._call("POST", f"/{order['tag']}/resolve", client=client,
                         outcome="never_arrived", confirm="I CHECKED FYERS")
        async with get_async_session() as s:
            message = (await s.execute(text(
                "SELECT message FROM order_intents WHERE tag = :t"), {"t": order["tag"]})).scalar()
        assert message == "resolved by admin: did not fill"
        async with get_async_session() as s:
            [row] = (await s.execute(text(
                "SELECT action, choice, username, fyers_shown FROM order_decisions"))).all()
        assert row[:3] == ("RESOLVE", "did not fill", "admin")
        assert "can lag" in row[3]["at_decision"]["note"]

    async def test_late_broker_visibility_after_resolve_cannot_allow_another_close(
            self, world, monkeypatch):
        """A stale empty book at Resolve must not untrack a close that appears later."""
        broker, client = await TestClose()._open()
        broker.pending_market = True
        broker.answers = ["lost_after"]
        visible_orderbook, visible_tradebook = broker.orderbook, broker.tradebook
        # Show the original entry and its cancelled stop; hide only the close
        # that appears after this snapshot, simulating broker-book lag.
        visible_ids = {str(row["id"]) for row in visible_orderbook()["orderBook"]}
        broker.orderbook = lambda data=None: {"s": "ok", "orderBook": [
            row for row in visible_orderbook(data)["orderBook"]
            if str(row["id"]) in visible_ids]}
        broker.tradebook = lambda data=None: {"s": "ok", "tradeBook": [
            row for row in visible_tradebook(data)["tradeBook"]
            if str(row["orderNumber"]) in visible_ids]}

        assert await close(client) is False
        assert len([o for o in broker.of_type(2) if o["status"] in orders.ORDER_LIVE]) == 1
        [old_close] = [i for i in await orders.store.unfinished(ACCOUNT_ID, SYMBOL)
                       if i.purpose == orders.CLOSE]
        sent = len(broker.sent)
        assert (await user_resolves(client, "never_arrived")).status_code == 200
        assert len(broker.sent) == sent                # Resolve itself sends nothing
        [quarantined] = await orders.store.quarantined(ACCOUNT_ID, SYMBOL)
        assert (quarantined.tag, quarantined.purpose) == (old_close.tag, orders.CLOSE)
        assert broker.working_stops == []
        [warning] = (await self._call("GET", "/unprotected", client=client)).json()["positions"]
        assert "NO STOP-LOSS" in warning["warning"]

        # The unprotected-position Telegram alert repeats every five minutes.
        clock = [1000.0]
        monkeypatch.setattr("time.monotonic", lambda: clock[0])
        world.clear()
        await order_recovery.alert_unprotected("Test")
        assert sum("NO STOP-LOSS" in a for a in world) == 1
        clock[0] += 300
        await order_recovery.alert_unprotected("Test")
        assert sum("NO STOP-LOSS" in a for a in world) == 2

        # The old close now appears after Resolve's readable-but-stale lookup.
        broker.orderbook, broker.tradebook = visible_orderbook, visible_tradebook
        [position] = await positions()
        plan = (await self._call("GET", f"/positions/{position.id}/manual",
                                 client=client)).json()
        assert (await self._call(
            "POST", f"/positions/{position.id}/stop", client=client,
            confirm=plan["stop_confirm"], quantity=plan["quantity"])).status_code == 409
        assert (await self._call(
            "POST", f"/positions/{position.id}/close", client=client,
            confirm=plan["close_confirm"], quantity=plan["quantity"])).status_code == 409
        assert len(broker.sent) == sent
        await recover(client)
        await close(client)       # e.g. 3:20 square-off retries the open position
        working = [o for o in broker.of_type(2) if o["status"] in orders.ORDER_LIVE]
        assert len(working) == 1, f"Resolve allowed another close: {working}"

    async def test_lost_journal_record_cannot_reopen_a_close_slot(self, world, monkeypatch):
        """A missing fallback file must not let recovery replace an accepted close."""
        broker, client = await TestClose()._open()
        broker.pending_market = True
        broker.answers = ["lost_after"]
        visible_orderbook, visible_tradebook = broker.orderbook, broker.tradebook
        # The standing stop must be confirmed cancelled before the close is
        # sent; make only that later close invisible to the lagging book.
        visible_ids = {str(row["id"]) for row in visible_orderbook()["orderBook"]}
        broker.orderbook = lambda data=None: {"s": "ok", "orderBook": [
            row for row in visible_orderbook(data)["orderBook"]
            if str(row["id"]) in visible_ids]}
        broker.tradebook = lambda data=None: {"s": "ok", "tradeBook": [
            row for row in visible_tradebook(data)["tradeBook"]
            if str(row["orderNumber"]) in visible_ids]}
        store = orders.store
        attempted, mark = store.attempted, store.mark
        monkeypatch.setattr(store, "attempted", AsyncMock(side_effect=RuntimeError("db down")))
        monkeypatch.setattr(store, "mark", AsyncMock(side_effect=RuntimeError("db down")))

        assert await close(client) is False
        close_intent = next(i for i in await store.unfinished(ACCOUNT_ID, SYMBOL)
                            if i.purpose == orders.CLOSE)
        path = orders._journal_file()
        assert close_intent.tag in path.read_text()

        # File loss between a successful fsync and process restart.
        monkeypatch.setattr(store, "attempted", attempted)
        monkeypatch.setattr(store, "mark", mark)
        monkeypatch.setattr(orders, "_sent", set())
        path.unlink()
        await recover(client)

        broker.orderbook, broker.tradebook = visible_orderbook, visible_tradebook
        await close(client)       # retry after recovery
        working = [o for o in broker.of_type(2) if o["status"] in orders.ORDER_LIVE]
        assert len(working) == 1, f"missing journal let recovery send a second close: {working}"


@pytest.mark.database
class TestKillSwitchSweep:
    async def test_closes_what_is_not_ours_once(self, world):
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        broker.net["NSE:OTHER-EQ"] = -4
        await order_recovery.sweep_account(client, ACCOUNT_ID)
        assert broker.net == {SYMBOL: 10, "NSE:OTHER-EQ": 0}
        await order_recovery.sweep_account(client, ACCOUNT_ID)
        assert broker.net == {SYMBOL: 10, "NSE:OTHER-EQ": 0}


ALL = (orders.CREATED, orders.SENDING, orders.ACCEPTED, orders.REJECTED, orders.UNKNOWN,
       orders.FILLED, orders.CANCELLED, orders.RESOLVED)
LEGAL = {
    (orders.CREATED, orders.SENDING), (orders.CREATED, orders.CANCELLED),
    (orders.SENDING, orders.ACCEPTED), (orders.SENDING, orders.REJECTED),
    (orders.SENDING, orders.UNKNOWN),
    (orders.ACCEPTED, orders.FILLED), (orders.ACCEPTED, orders.CANCELLED),
    (orders.ACCEPTED, orders.RESOLVED),
    (orders.UNKNOWN, orders.ACCEPTED), (orders.UNKNOWN, orders.REJECTED),
    (orders.UNKNOWN, orders.FILLED), (orders.UNKNOWN, orders.CANCELLED),
    (orders.UNKNOWN, orders.RESOLVED),
}


async def put(tag, status, purpose=orders.CLOSE, symbol=SYMBOL, position_id=None):
    """An order in exactly this status."""
    await orders.store.record(tag, ACCOUNT_ID, symbol, purpose, {}, None, None, position_id)
    async with get_async_session() as s:
        await s.execute(text("UPDATE order_intents SET status = :s WHERE tag = :t"),
                        {"s": status, "t": tag})
        await s.commit()


@pytest.mark.database
class TestStateMachine:
    @pytest.mark.parametrize("old", ALL)
    @pytest.mark.parametrize("new", ALL)
    @pytest.mark.parametrize("in_session", [False, True])
    async def test_every_move(self, world, old, new, in_session):
        await put("T1", old)
        async with get_async_session() as s:
            move = orders.store.mark("T1", new, session=s if in_session else None)
            if old == new or (old, new) in LEGAL:
                await move
                await s.commit()
                expected = new
            else:
                with pytest.raises(orders.IllegalTransition, match=f"{old} -> {new}"):
                    await move
                expected = old
        assert (await orders.store.get("T1")).status == expected

    @pytest.mark.parametrize("status", [st for st in ALL if st != orders.CREATED])
    @pytest.mark.parametrize("purpose", [orders.ENTRY, orders.CLOSE, orders.STOP_LOSS])
    async def test_nothing_is_ever_sent_twice(self, world, status, purpose):
        await put("T1", status, purpose)
        broker = FakeBroker()
        resp = await orders.send(client_for(broker), ACCOUNT_ID, MARKET, purpose,
                                 tag="T1", prepared=True)
        assert broker.sent == [] and not resp.success
        assert (await orders.store.get("T1")).status == status
        assert any("can't be sent again" in a for a in world)

    @pytest.mark.parametrize("status", [orders.SENDING, orders.UNKNOWN, orders.ACCEPTED])
    @pytest.mark.parametrize("purpose", [orders.ENTRY, orders.CLOSE, orders.STOP_LOSS])
    async def test_not_found_at_the_broker_never_finishes_an_order(self, world, status, purpose):
        """Empty order book, empty trade book, no position: proves nothing."""
        await put("T1", status, purpose)
        broker = FakeBroker()
        client = client_for(broker)
        for _ in range(5):
            await recover(client)
            async with get_async_session() as s:
                await crash_recovery.CrashRecoveryManager().run_startup_recovery(
                    [ACCOUNT_ID], s, {ACCOUNT_ID: client})
        now = (await orders.store.get("T1")).status
        assert now == (status if status == orders.ACCEPTED else orders.UNKNOWN)
        assert broker.sent == []
        if purpose != orders.STOP_LOSS or status != orders.ACCEPTED:
            assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    async def test_only_fyers_own_rejection_of_that_order_means_not_placed(self, world):
        await put("T1", orders.UNKNOWN, orders.ENTRY)
        broker = FakeBroker()
        for tag in ("OTHER", "T1"):
            assert (await orders.store.get("T1")).status == orders.UNKNOWN
            broker._accept({**MARKET, "orderTag": tag}).update(status=5, filledQty=0)
            broker.net = {SYMBOL: 0}
            await recover(client_for(broker))
        assert (await orders.store.get("T1")).status == orders.REJECTED
        assert not await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    async def test_unknown_order_number(self, world):
        with pytest.raises(LookupError):
            await orders.store.mark("NOPE", orders.FILLED)

    async def test_an_earlier_days_orders_expire_with_their_day(self, world):
        await put("T1", orders.UNKNOWN)
        async with get_async_session() as s:
            await s.execute(text("UPDATE order_intents SET created_at = NOW() - INTERVAL '2 days'"))
            await s.commit()
        await recover(client_for(FakeBroker()))
        assert (await orders.store.get("T1")).status == orders.RESOLVED


def test_status_is_changed_in_one_place_only():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "backend"
    found = [p.relative_to(root).as_posix() for p in root.rglob("*.py")
             for _ in range(p.read_text().count("UPDATE order_intents"))]
    assert set(found) == {"services/orders.py"}
    statuses = [p.relative_to(root).as_posix() for p in root.rglob("*.py")
                for _ in range(p.read_text().count("UPDATE order_intents SET status"))]
    assert statuses == ["services/orders.py"]


def test_the_memory_store_has_the_same_rules():
    """Tests without a database must not be more forgiving."""
    assert {(a, b) for a, allowed in orders.TRANSITIONS.items() for b in allowed} == LEGAL


class TestJournal:
    """Sending is on record before it happens, even if the database fails."""

    async def _send(self, store, broker):
        tag = await orders.prepare(ACCOUNT_ID, MARKET, orders.CLOSE)
        store.attempted = AsyncMock(side_effect=RuntimeError("db down"))
        resp = await orders.send(client_for(broker), ACCOUNT_ID, MARKET, orders.CLOSE,
                                 tag=tag, prepared=True)
        return tag, resp

    async def test_written_before_it_is_sent(self, alerts, order_store):
        broker = FakeBroker()
        seen = []
        real = broker.place_order
        broker.place_order = lambda data: (seen.append(data["orderTag"] in orders._journaled()),
                                           real(data))[1]
        await self._send(order_store, broker)
        assert seen == [True]

    async def test_new_journal_entry_and_directory_are_durable_before_send(
            self, alerts, order_store, monkeypatch):
        fsynced = []
        real_fsync = orders.os.fsync

        def track_fsync(fd):
            fsynced.append(stat.S_ISDIR(orders.os.fstat(fd).st_mode))
            return real_fsync(fd)

        monkeypatch.setattr(orders.os, "fsync", track_fsync)
        broker = FakeBroker()
        real_send = broker.place_order
        visible_before_send = []

        def send(data):
            visible_before_send.append((orders._journaled(), tuple(fsynced)))
            return real_send(data)

        broker.place_order = send
        await self._send(order_store, broker)
        assert visible_before_send and visible_before_send[0][0]
        assert any(visible_before_send[0][1]), "journal directory entry wasn't fsynced"

    @pytest.mark.parametrize("damage", ["missing", "partial", "invalid_utf8"])
    async def test_damaged_journal_never_says_an_order_was_not_sent(
            self, alerts, order_store, monkeypatch, damage):
        """A torn or lost fallback record must remain a possible broker order."""
        tag = await orders.prepare(ACCOUNT_ID, MARKET, orders.CLOSE)
        monkeypatch.setattr(order_store, "attempted", AsyncMock(side_effect=RuntimeError("db down")))
        monkeypatch.setattr(order_store, "mark", AsyncMock(side_effect=RuntimeError("db down")))
        broker = FakeBroker("lost_before")
        await orders.send(client_for(broker), ACCOUNT_ID, MARKET, orders.CLOSE,
                          tag=tag, prepared=True)
        assert len(broker.sent) == 1

        # Simulate a process restart: memory cannot supply the missing evidence.
        monkeypatch.setattr(orders, "_sent", set())
        path = orders._journal_file()
        if damage == "missing":
            path.unlink()
        elif damage == "partial":
            path.write_text(tag[:8])
        else:
            path.write_bytes(bytes([255]))

        intent = await order_store.get(tag)
        assert not orders.never_sent(intent)

    async def test_replay_does_not_overwrite_a_record_appended_during_replace(
            self, alerts, order_store, monkeypatch):
        """The append-only journal cannot lose an order in its read/replace window."""
        orders._journal("T1")
        real_replace = Path.replace

        def append_then_replace(path, target):
            orders._journal("T2")
            return real_replace(path, target)

        monkeypatch.setattr(Path, "replace", append_then_replace)
        await orders.replay_journal()
        assert "T2" in orders._journaled()

    async def test_nowhere_to_record_it_means_not_sent(self, alerts, order_store, monkeypatch):
        monkeypatch.setattr(orders, "_journal", lambda tag: (_ for _ in ()).throw(OSError("disk full")))
        broker = FakeBroker()
        _, resp = await self._send(order_store, broker)
        assert broker.sent == [] and not resp.success
        assert any("can't be recorded anywhere" in a for a in alerts)

    async def test_unreadable_journal_means_possibly_sent(self, alerts, order_store, monkeypatch):
        tag = await orders.prepare(ACCOUNT_ID, MARKET, orders.CLOSE)
        assert orders.never_sent(order_store.rows[tag])
        monkeypatch.setattr(orders, "_journaled", lambda: (_ for _ in ()).throw(OSError("bad disk")))
        assert not orders.never_sent(order_store.rows[tag])

    async def test_sent_by_an_earlier_process_is_not_withdrawn(
            self, alerts, order_store, monkeypatch):
        tag, _ = await self._send(order_store, FakeBroker("raise_after"))
        order_store.rows[tag] = replace(order_store.rows[tag], status=orders.CREATED)
        monkeypatch.setattr(orders, "_sent", set())
        await orders.withdraw(tag)
        assert order_store.rows[tag].status == orders.CREATED

    async def test_replay_keeps_what_is_added_meanwhile(self, alerts, order_store, monkeypatch):
        orders._journal("T1")
        real = order_store.get

        async def get(tag):
            orders._journal("T2")
            return await real(tag)
        order_store.get = get
        await orders.replay_journal()
        assert orders._journaled() == {"T1", "T2"}      # append-only: nothing removed

    @pytest.mark.database
    async def test_replayed_by_recovery(self, world):
        await orders.store.record("T1", ACCOUNT_ID, SYMBOL, orders.CLOSE, {}, None, None)
        orders._journal("T1")
        await recover(client_for(FakeBroker()))
        assert (await orders.store.get("T1")).status == orders.UNKNOWN
        assert orders._journaled() == {"T1"}            # kept as evidence

    async def test_every_order_is_journaled(self, alerts, order_store):
        await send(FakeBroker())
        assert list(orders._journaled()) == list(order_store.rows)


@pytest.mark.database
class TestOneActiveClose:
    """Enforced by the database, whatever the code does."""

    ACTIVE = [orders.CREATED, orders.SENDING, orders.ACCEPTED, orders.UNKNOWN]
    FINISHED = [orders.REJECTED, orders.FILLED, orders.CANCELLED, orders.RESOLVED]

    async def _position_id(self):
        await add_position()
        return (await positions())[0].id

    @pytest.mark.parametrize("status", ACTIVE)
    @pytest.mark.parametrize("symbol", [SYMBOL, "NSE:RENAMED-EQ"])
    async def test_second_for_the_same_position_is_refused(self, world, status, symbol):
        position = await self._position_id()
        await put("T1", status, position_id=position)
        with pytest.raises(orders.ActiveCloseExists):
            await orders.store.record("T2", ACCOUNT_ID, symbol, orders.CLOSE, {}, None, None, position)

    @pytest.mark.parametrize("status", ACTIVE)
    async def test_second_for_the_same_symbol_without_a_position_is_refused(self, world, status):
        await put("T1", status)
        with pytest.raises(orders.ActiveCloseExists):
            await orders.store.record("T2", ACCOUNT_ID, SYMBOL, orders.CLOSE, {}, None, None)

    @pytest.mark.parametrize("status", FINISHED)
    async def test_allowed_once_the_first_is_finished(self, world, status):
        position = await self._position_id()
        await put("T1", status, position_id=position)
        await orders.store.record("T2", ACCOUNT_ID, SYMBOL, orders.CLOSE, {}, None, None, position)

    async def test_other_symbols_accounts_and_purposes_are_free(self, world):
        await put("T1", orders.UNKNOWN)
        for i, (account, symbol, purpose) in enumerate([
                (ACCOUNT_ID, "NSE:OTHER-EQ", orders.CLOSE), ("other", SYMBOL, orders.CLOSE),
                (ACCOUNT_ID, SYMBOL, orders.STOP_LOSS), (ACCOUNT_ID, SYMBOL, orders.ENTRY)]):
            await orders.store.record(f"N{i}", account, symbol, purpose, {}, None, None)

    async def test_two_at_the_same_moment(self, world):
        import asyncio
        results = await asyncio.gather(*[
            orders.prepare(ACCOUNT_ID, {"symbol": SYMBOL}, orders.CLOSE) for _ in range(8)
        ], return_exceptions=True)
        assert sum(isinstance(r, str) for r in results) == 1
        assert sum(isinstance(r, orders.ActiveCloseExists) for r in results) == 7

    async def test_it_stops_a_close_even_if_nothing_else_does(self, world, monkeypatch):
        """With every other safeguard switched off."""
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        await put("T1", orders.UNKNOWN)
        monkeypatch.setattr(pt, "settle_position_exits", AsyncMock(return_value=True))
        sent = len(broker.sent)
        assert await close(client) is False
        assert len(broker.sent) == sent
        protected_once(broker)                       # and the stop wasn't touched
        assert any("isn't finished" in a for a in world)

    async def test_the_close_names_its_position(self, world):
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        await close(client)
        async with get_async_session() as s:
            rows = (await s.execute(text(
                "SELECT position_id, status FROM order_intents "
                "WHERE purpose = 'CLOSE' AND position_id IS NOT NULL"))).all()
        assert [tuple(r) for r in rows] == [((await positions())[0].id, orders.FILLED)]

    async def test_loss_quote_and_1520_closes_racing_leave_one_working_order(
            self, world, monkeypatch):
        import asyncio

        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        broker.pending_market = True
        monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: client})

        await asyncio.gather(
            pt.close_live_positions("DAILY_LOSS_LIMIT"),
            pt.close_live_positions("QUOTE_OUTAGE"),
            pt._execute_auto_squareoff(),
        )

        working = [o for o in broker.of_type(2) if o["status"] in orders.ORDER_LIVE]
        assert len(working) == 1 and working[0]["qty"] == 10


@pytest.mark.database
class TestNotFoundIsNotProof:
    """Every other place where FYERS not showing something could mislead."""

    async def test_entry_that_filled_but_whose_position_is_not_listed(self, world):
        broker = FakeBroker("lost_after")
        broker.book_up = False
        client = client_for(broker)
        await enter(client)
        broker.book_up, broker.net = True, {}
        for _ in range(3):
            await recover(client)
        assert len(broker.sent) == 1 and await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        assert any("doesn't list the position" in a for a in world)
        broker.net = {SYMBOL: 10}
        await recover(client)
        protected_once(broker)

    async def test_leftover_stop_is_kept_unless_the_position_is_known_to_be_closed(self, world):
        broker = FakeBroker()
        client = client_for(broker)
        await put("T1", orders.ACCEPTED, orders.STOP_LOSS)
        broker._accept({"symbol": SYMBOL, "qty": 10, "side": -1, "type": 3, "stopPrice": 98,
                        "orderTag": "T1"})
        await recover(client)
        assert len(broker.working_stops) == 1        # not listed
        broker.net = {SYMBOL: 0}
        await recover(client)
        assert broker.working_stops == []            # listed, and closed

    @pytest.mark.parametrize("entry,kept", [
        (orders.UNKNOWN, True), (orders.ACCEPTED, True), (orders.REJECTED, False)])
    async def test_stop_of_an_entry_still_in_doubt_is_kept(self, world, entry, kept):
        broker = FakeBroker()
        broker.net = {SYMBOL: 0}
        await orders.store.record("T1", ACCOUNT_ID, SYMBOL, orders.STOP_LOSS, {}, "ENTRY1", None)
        await put("ENTRY1", entry, orders.ENTRY)
        broker._accept({"symbol": SYMBOL, "qty": 10, "side": -1, "type": 3, "stopPrice": 98,
                        "orderTag": "T1"})
        await recover(client_for(broker))
        assert bool(broker.working_stops) is kept

    async def test_emergency_exit_in_doubt_is_left_to_finish(self, world):
        """A stop-loss next to it could sell twice."""
        broker = FakeBroker("ok", "reject", "lost_before")   # entry, stop-loss, exit
        client = client_for(broker)
        await enter(client)
        for _ in range(3):
            await recover(client)
        assert len(broker.sent) == 3 and broker.net == {SYMBOL: 10}
        assert any("emergency exit hasn't completed" in a for a in world)

    async def test_orphan_that_disappears_from_the_list_is_not_taken_for_closed(self, world):
        broker = FakeBroker()
        client = client_for(broker)
        assert await order_recovery.close_orphan(
            client, ACCOUNT_ID, {"symbol": "NSE:ORPHAN-EQ", "netQty": 5}, "Test") is False
        assert broker.sent == [] and any("can't be confirmed" in a for a in world)

    async def test_flat_position_does_not_settle_an_unknown_close(self, world):
        """It may still be on its way, and would then sell short."""
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        await put("T1", orders.UNKNOWN)
        broker.net = {SYMBOL: 0}
        await recover(client)
        assert (await positions())[0].status == "CLOSED"
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    @pytest.mark.parametrize("reason", ["AUTO_SQUAREOFF", "DAILY_LOSS_LIMIT", "QUOTE_OUTAGE",
                                        "NO_PRICE", "KILL_SWITCH"])
    async def test_no_kind_of_close_overrides_an_unknown_one(self, world, monkeypatch, reason):
        broker = FakeBroker("ok", "ok", "lost_before")
        client = client_for(broker)
        monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: client})
        await enter(client)
        await pt.close_live_positions("TARGET_2R")
        sent = len(broker.sent)
        for _ in range(3):
            assert await pt.close_live_positions(reason) == (0, 1)
        assert len(broker.sent) == sent

    async def test_an_error_while_sending_may_have_left_the_machine(self, world):
        from backend.services.broker_api import AuthenticationError, BrokerName
        client = client_for(FakeBroker())
        client.place_order = AsyncMock(side_effect=AuthenticationError(BrokerName.FYERS, "expired"))
        resp = await orders.send(client, ACCOUNT_ID, MARKET, orders.ENTRY)
        assert resp.unknown and await orders.is_blocked(ACCOUNT_ID, SYMBOL)
