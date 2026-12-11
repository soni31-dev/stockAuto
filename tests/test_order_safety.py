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
        assert resp.success and resp.order_id == "O1"
        [row] = order_store.rows.values()
        assert (row.status, row.order_id) == (orders.PLACED, "O1")

    @pytest.mark.parametrize("purpose", [orders.ENTRY, orders.CLOSE, orders.STOP_LOSS])
    async def test_fyers_did_not_exactly_one_resend(self, alerts, order_store, purpose):
        broker = FakeBroker("lost_before")
        resp = await send(broker, purpose)
        assert len(broker.sent) == 2 and len(broker.orders) == 1
        assert broker.sent[0]["orderTag"] == broker.sent[1]["orderTag"]
        assert resp.success and list(order_store.attempts.values()) == [2]

    async def test_never_a_third_try(self, alerts, order_store):
        broker = FakeBroker(*["lost_before"] * 5)
        resp = await send(broker)
        assert len(broker.sent) == 2 and resp.unknown and not resp.success
        assert [r.status for r in order_store.rows.values()] == [orders.UNKNOWN]
        assert len(alerts) == 1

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

    async def test_entry_is_not_sent_if_it_cannot_be_recorded(self, alerts, order_store):
        order_store.record = AsyncMock(side_effect=RuntimeError("db down"))
        broker = FakeBroker()
        assert not (await send(broker)).success and broker.sent == []

    async def test_an_exit_still_is_and_alerts(self, alerts, order_store):
        order_store.record = AsyncMock(side_effect=RuntimeError("db down"))
        broker = FakeBroker()
        assert (await send(broker, orders.CLOSE)).success and alerts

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
    async with get_async_session() as s:
        return [tuple(r) for r in await s.execute(text(
            "SELECT purpose, status FROM order_intents ORDER BY created_at"))]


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

    async def test_unknown_entry_that_never_arrived_is_written_off(self, world):
        broker = FakeBroker("lost_before")
        broker.book_up = False
        client = client_for(broker)
        await enter(client)
        broker.book_up = True
        await recover(client)
        assert broker.orders == [] and await statuses() == [("ENTRY", "NOT_PLACED")]
        assert not await orders.is_blocked(ACCOUNT_ID, SYMBOL)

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

    async def test_unknown_stop_loss_that_never_arrived_is_placed(self, world):
        broker = FakeBroker("ok", "lost_before")
        real = broker.place_order

        def book_fails_after_entry(data):
            broker.book_up = data["type"] == 2
            return real(data)
        broker.place_order = book_fails_after_entry
        client = client_for(broker)
        await enter(client)
        broker.place_order, broker.book_up = real, True
        await recover(client)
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

    async def test_before_the_entry_was_sent(self, world, monkeypatch):
        broker = FakeBroker()
        client = await self._crash(monkeypatch, broker, "entry", "before")
        await self._restart(client)
        assert broker.orders == [] and await positions() == []
        assert not await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    @pytest.mark.parametrize("purpose,when", [
        ("entry", "after"), ("sl", "before"), ("sl", "after")])
    async def test_after_the_entry_was_sent(self, world, monkeypatch, purpose, when):
        broker = FakeBroker()
        client = await self._crash(monkeypatch, broker, purpose, when)
        await self._restart(client)
        # One entry, one stop-loss, one row — and not sold off as an orphan.
        protected_once(broker)
        assert len(broker.of_type(2)) == 1 and len(broker.of_type(3)) == 1
        [p] = await positions()
        assert p.status == "OPEN" and p.sl_order_id == broker.of_type(3)[0]["id"]

    async def test_book_unreadable_at_startup_sends_nothing(self, world, monkeypatch):
        broker = FakeBroker()
        client = await self._crash(monkeypatch, broker, "entry", "after")
        broker.book_up = False
        await self._restart(client)
        assert len(broker.sent) == 1                 # only the entry
        assert any("NOT closing" in a for a in world)
        broker.book_up = True
        await recover(client)
        protected_once(broker)

    async def test_ordinary_orphan_is_still_closed(self, world):
        broker = FakeBroker()
        broker.net = {"NSE:ORPHAN-EQ": 5}
        await self._restart(client_for(broker))
        [order] = broker.orders
        assert (order["symbol"], order["qty"], order["side"]) == ("NSE:ORPHAN-EQ", 5, -1)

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

        client = client_for(broker)
        await recover(client)
        assert len(broker.of_type(2)) == 2 and broker.working_stops == []
        # The next close sees it's done; nothing more is sent.
        assert await close(client) is True
        assert len(broker.of_type(2)) == 2 and broker.net == {SYMBOL: 0}


@pytest.mark.database
class TestClose:
    async def _open(self, *answers):
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        broker.answers = list(answers)
        return broker, client

    @pytest.mark.parametrize("fault", ["lost_after", "lost_before"])
    async def test_lost_answer_sells_once(self, world, fault):
        broker, client = await self._open(fault)
        assert await close(client) is True
        assert broker.net == {SYMBOL: 0} and broker.working_stops == []

    @pytest.mark.parametrize("fault", ["lost_after", "lost_before"])
    async def test_unknown_close_sends_nothing_more_until_settled(self, world, fault):
        broker, client = await self._open(fault)
        real = broker.place_order

        def book_fails(data):
            broker.book_up = False
            return real(data)
        broker.place_order = book_fails
        assert await close(client) is False
        sent = len(broker.sent)
        assert await close(client) is False          # e.g. the next square-off retry
        assert len(broker.sent) == sent and (await positions())[0].status == "OPEN"

        broker.place_order, broker.book_up = real, True
        assert await close(client) is True
        assert broker.net == {SYMBOL: 0} and broker.working_stops == []

    async def test_unknown_close_that_never_arrived_gets_its_stop_back(self, world):
        broker, client = await self._open("lost_before")
        real = broker.place_order

        def book_fails(data):
            broker.book_up = False
            return real(data)
        broker.place_order = book_fails
        await close(client)
        assert broker.working_stops == []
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

    @pytest.mark.parametrize("fault", ["lost_after", "lost_before"])
    async def test_lost_answer(self, world, fault):
        broker, client = await self._open(fault)
        await close(client, part=5)
        protected_once(broker, qty=5)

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
