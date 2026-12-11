"""Every order reaches FYERS at most once, whatever the network does.

The real order code and FYERS client, against a fake broker.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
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
        assert row.status == orders.PLACED and alerts == []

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
        assert seen == [orders.PENDING]

    @pytest.mark.parametrize("fault", ["lost_after", "raise_after", "502", "201"])
    @pytest.mark.parametrize("purpose", [orders.ENTRY, orders.CLOSE, orders.STOP_LOSS])
    async def test_fyers_got_it_no_duplicate(self, alerts, order_store, fault, purpose):
        broker = FakeBroker(fault)
        resp = await send(broker, purpose)
        assert len(broker.sent) == 1 and len(broker.orders) == 1
        assert resp.success and resp.order_id == "O1" and alerts == []
        [row] = order_store.rows.values()
        assert (row.status, row.order_id) == (orders.PLACED, "O1")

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
        await orders.release(tag)
        assert order_store.rows[tag].status == orders.PLACED
        assert not orders.never_sent(order_store.rows[tag])

    async def test_sent_while_nothing_could_be_noted_is_not_taken_for_unsent(
            self, alerts, order_store):
        tag = await orders.prepare(ACCOUNT_ID, MARKET, orders.STOP_LOSS)
        attempted, mark = order_store.attempted, order_store.mark
        order_store.attempted = order_store.mark = AsyncMock(side_effect=RuntimeError("db down"))
        await orders.send(client_for(FakeBroker()), ACCOUNT_ID, MARKET, orders.STOP_LOSS,
                          tag=tag, prepared=True)
        order_store.attempted, order_store.mark = attempted, mark    # back up again
        await orders.release(tag)
        assert order_store.rows[tag].status == orders.PENDING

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
    monkeypatch.setattr(order_recovery, "MIN_AGE_TO_WRITE_OFF", 0)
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
            "SELECT purpose, status FROM order_intents WHERE attempts > 0 ORDER BY purpose"))]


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
        assert await statuses() == [("ENTRY", "DONE"), ("STOP_LOSS", "PLACED")]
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

        # The user has looked: it isn't there. Now it gets one.
        assert (await user_resolves(client, "never_arrived")).status_code == 200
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

    @pytest.mark.parametrize("listed", [True, False])
    async def test_closed_at_the_broker_while_we_were_down(self, world, listed):
        """FYERS lists a position closed today with quantity 0."""
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        for o in broker.working_stops:
            o["status"] = 1
        sent = len(broker.sent)
        broker.net = {}
        if listed:
            broker.positions = lambda: {"s": "ok", "netPositions": [{"symbol": SYMBOL, "netQty": 0}]}
        await self._restart(client)
        assert (await positions())[0].status == "CLOSED" and len(broker.sent) == sent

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
        assert any(i.purpose == orders.CLOSE and i.status == orders.PLACED
                   for i in await orders.store.unresolved(ACCOUNT_ID, SYMBOL))
        await close(client)

        working_closes = [o for o in broker.of_type(2) if o["status"] in orders.ORDER_LIVE]
        assert len(working_closes) == 1, "restart retry left duplicate working close orders"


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

    async def test_close_that_never_arrived_is_not_sent_again_and_keeps_its_stop(self, world):
        broker, client = await self._open("lost_before")
        assert await close(client) is False
        protected_once(broker)                       # its stop is back
        sent = len(broker.sent)
        for _ in range(3):                           # e.g. square-off retries
            assert await close(client) is False
            await recover(client)
        assert len(broker.sent) == sent
        protected_once(broker)
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        assert any("press Resolve" in a for a in world)

        # The user confirms; then it can be closed.
        assert (await user_resolves(client, "never_arrived")).status_code == 200
        protected_once(broker)
        assert await close(client) is True
        assert broker.net == {SYMBOL: 0} and broker.working_stops == []

    @pytest.mark.parametrize("state", ["working", "filled"])
    async def test_close_that_turns_up_after_its_stop_is_back(self, world, state):
        broker, client = await self._open("lost_after")
        broker.pending_market = True
        books = broker.orderbook, broker.tradebook
        broker.orderbook = lambda data=None: {"s": "ok", "orderBook": []}
        broker.tradebook = lambda data=None: {"s": "ok", "tradeBook": []}
        assert await close(client) is False
        broker.orderbook, broker.tradebook = books
        late = broker.of_type(2)[-1]
        assert len(broker.working_stops) == 1
        if state == "filled":
            late.update(status=2, filledQty=10, tradedPrice=100.0)
            broker._fill(late)
        sent = len(broker.sent)
        for _ in range(3):
            await recover(client)
        assert len(broker.sent) == sent
        if state == "filled":
            assert broker.net == {SYMBOL: 0} and broker.working_stops == []
            assert (await positions())[0].status == "CLOSED"
        else:
            protected_once(broker)                   # the late close is cancelled
            assert late["status"] == 1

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

    async def test_stop_goes_back_once_the_book_is_readable(self, world):
        broker, client = await self._open("lost_before")
        real = broker.place_order

        def book_fails(data):
            broker.book_up = False
            return real(data)
        broker.place_order = book_fails
        await close(client)
        assert broker.working_stops == []            # could be sold twice
        broker.place_order, broker.book_up = real, True
        await recover(client)
        protected_once(broker)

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
        await orders.store.mark("T1", orders.NOT_PLACED)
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
        assert await statuses() == [("ENTRY", "PENDING")]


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

    @pytest.mark.parametrize("fault,left", [("lost_after", 5), ("lost_before", 10)])
    async def test_lost_answer(self, world, fault, left):
        broker, client = await self._open(fault)
        await close(client, part=5)
        protected_once(broker, qty=left)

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
        for name in ("record", "mark", "attempted", "release", "unresolved", "unfinished",
                     "get", "finish_order", "last_child"):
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
        ("services/fyers_client.py", "exit_positions"),     # defined there, called nowhere
        ("services/fyers_client.py", "place_order"),
        ("services/orders.py", "place_order"),
    ]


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

    async def test_fyers_is_believed_over_the_user(self, world):
        broker, client, order = await self._unknown()
        broker._accept({**MARKET, "orderTag": order["tag"]})     # it has turned up
        r = await self._call("POST", f"/{order['tag']}/resolve", client=client,
                             outcome="never_arrived", confirm="I CHECKED FYERS")
        assert r.status_code == 409 and "does list this order" in r.json()["detail"]
        await recover(client)
        protected_once(broker)

    async def test_arrived(self, world):
        broker, client, order = await self._unknown()
        r = await self._call("POST", f"/{order['tag']}/resolve", client=client,
                             outcome="arrived", confirm="I CHECKED FYERS")
        assert r.status_code == 200 and not await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        assert len(broker.sent) == 1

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
        assert message == "resolved by admin: never arrived"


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
