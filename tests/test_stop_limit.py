"""The stop-loss as FYERS really holds it, and the first live test's step 9.

The first live test (2026-12-18, TATASTEEL, 1 share) showed two things this file pins:

* we send an SL-M (type 3, limit 0), but FYERS held it as a stop-limit (type 4): trigger
  158.86, limit 156.48 (about 1.5% below), intraday. A stop-limit that the market gaps
  through never fills, so the safety monitor watches the LIMIT.
* "FYERS shows it flat" read a quantity of 1 in the same second the sell filled: FYERS'
  positions trail its order book.

The fixtures are built from FYERS' documented field names (order book: id, type, side,
qty, filledQty, stopPrice, limitPrice, status; positions: symbol, netQty, ...) and the
values seen in that test. The real raw rows were not logged then; they are from now on,
and should replace these once captured.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.api.routes import paper_trading as pt
from backend.api.routes.positions import _position_to_dict
from backend.models.position import Position
from backend.services import live_test_order, orders, stop_watchdog
from backend.services.orders import StopRow, limit_breached, stop_protects
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID
from tests.test_order_safety import SYMBOL, alerts, enter, positions, world  # noqa: F401

pytestmark = pytest.mark.usefixtures("holdings_are_ours")

BUFFER = 0.985      # FYERS' limit: about 1.5% below the trigger (156.48 for 158.86)


def row(**kw) -> StopRow:
    values = dict(id="1", status=6, type=4, side=-1, quantity=10, filled=0,
                  trigger=98.0, limit=96.53)
    values.update(kw)
    return StopRow(**values)


class TestWhatCountsAsAWorkingStop:
    """SL-M, or SL-L with the same trigger and quantity and the limit on the protective side."""

    def test_the_stop_limit_seen_in_the_first_live_test(self):
        r = row(trigger=158.86, limit=156.48, quantity=1)
        assert stop_protects(r, 158.86, 1, -1) == (True, "stop-limit, limit ₹156.48")

    def test_a_plain_stop_market(self):
        assert stop_protects(row(type=3, limit=0), 98.0, 10, -1)[0]

    @pytest.mark.parametrize("change", [
        dict(status=2, filled=10), dict(status=1), dict(status=5), dict(filled=10),
        dict(side=1), dict(quantity=9), dict(trigger=97.0), dict(type=1), dict(type=2),
        dict(limit=0), dict(limit=98.5)], ids=str)
    def test_everything_else_does_not(self, change):
        assert not stop_protects(row(**change), 98.0, 10, -1)[0]

    def test_a_buy_stop_protects_a_short_with_its_limit_above_the_trigger(self):
        short = row(side=1, trigger=102.0, limit=103.53)
        assert stop_protects(short, 102.0, 10, 1)[0]
        assert not stop_protects(row(side=1, trigger=102.0, limit=101.0), 102.0, 10, 1)[0]

    def test_the_limit_may_equal_the_trigger(self):
        assert stop_protects(row(limit=98.0), 98.0, 10, -1)[0]


class TestWhenTheMarketHasGonePastTheLimit:
    @pytest.mark.parametrize("price,gone", [
        (100.0, False), (98.0, False), (97.0, False),        # at or past the trigger, not the limit
        (96.53, False), (96.52, True), (90.0, True)])
    def test_a_sell_stop_is_below_its_limit(self, price, gone):
        assert limit_breached(row(), price) is gone

    @pytest.mark.parametrize("price,gone", [(102.0, False), (103.53, False), (103.54, True)])
    def test_a_buy_stop_is_above_its_limit(self, price, gone):
        assert limit_breached(row(side=1, trigger=102.0, limit=103.53), price) is gone

    def test_a_stop_market_has_no_limit_to_go_through(self):
        assert not limit_breached(row(type=3, limit=0), 1.0)


class StopLimitBroker(FakeBroker):
    """FYERS as seen on 2026-12-18: our SL-M comes back as a stop-limit with its limit
    1.5% under the trigger, recomputed when the trigger moves; positions can trail."""

    def __init__(self, *answers, **kw):
        super().__init__(*answers, **kw)
        self.positions_lag = 0          # sell fills after which positions read stale
        self.stale_reads = 0
        self.before_sell: dict[str, int] = {}
        self.race_on_cancel = False     # the stop fills as the cancel arrives

    def _accept(self, data):
        order = super()._accept(data)
        if data["type"] == 3:
            order["type"] = 4
            order["limitPrice"] = round(data["stopPrice"] * BUFFER, 2)
        return order

    def update_order(self, data):
        answer = super().update_order(data)
        for o in self.orders:
            if o["id"] == data["id"] and o["type"] == 4 and "stopPrice" in data:
                o["limitPrice"] = round(data["stopPrice"] * BUFFER, 2)
        return answer

    def _fill(self, order):
        if order["side"] < 0:
            self.before_sell = dict(self.net)
            self.stale_reads = self.positions_lag
        super()._fill(order)

    def positions(self):
        if self.stale_reads > 0 and self.positions_up:
            self.stale_reads -= 1
            held = self.before_sell
        else:
            held = None
        resp = super().positions()
        if held is not None:
            resp["netPositions"] = [{"symbol": s, "netQty": n, "side": 1 if n > 0 else -1}
                                    for s, n in held.items()]
        return resp

    def cancel_order(self, data):
        if self.race_on_cancel:
            self.race_on_cancel = False
            for o in self.orders:
                if o["id"] == data["id"] and o["status"] in (4, 6):
                    o["status"], o["filledQty"] = 2, o["qty"]
                    self.net[o["symbol"]] = self.net.get(o["symbol"], 0) + o["side"] * o["qty"]
            return {"s": "error", "message": "not cancellable"}
        return super().cancel_order(data)

    def holdings(self):
        return {"s": "ok", "holdings": [{"symbol": SYMBOL, "quantity": 3}]}

    def stop(self):
        [o] = [o for o in self.orders if o["type"] == 4]
        return o

    def sells(self):
        return [o for o in self.of_type(2) if o["side"] < 0]


@pytest.fixture
def watch(alerts, monkeypatch):          # noqa: F811
    async def alert(key, message):
        alerts.append(message)
    monkeypatch.setattr(stop_watchdog, "send_critical_alert", alert)
    stop_watchdog._attempts.clear()
    return alerts


async def opened(monkeypatch, price=100.0, **kw):
    """10 long from 100, its stop trigger 98 held by FYERS as a stop-limit, limit 96.53."""
    broker = StopLimitBroker(price=price, **kw)
    client = client_for(broker)
    assert await orders.ensure_snapshot(client, ACCOUNT_ID)     # the day's opening snapshot
    assert (await enter(client)).success
    monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: client})
    assert broker.stop()["limitPrice"] == 96.53
    return broker, client


async def only_position() -> Position:
    [p] = await positions()
    return p


@pytest.mark.database
class TestTheSafetyMonitor:
    async def test_it_records_what_fyers_holds(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        await stop_watchdog.check_stops(ACCOUNT_ID, client, {SYMBOL: 100.0})
        p = await only_position()
        assert (p.sl_order_type, float(p.sl_limit_price)) == (4, 96.53)
        assert len(broker.sent) == 2 and watch == []            # entry and stop, nothing more

    async def test_it_follows_the_limit_when_the_trigger_moves(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        await stop_watchdog.check_stops(ACCOUNT_ID, client, {SYMBOL: 100.0})
        broker.update_order({"id": broker.stop()["id"], "stopPrice": 99.0})
        await stop_watchdog.check_stops(ACCOUNT_ID, client, {SYMBOL: 100.0})
        assert float((await only_position()).sl_limit_price) == round(99.0 * BUFFER, 2)

    async def test_a_gap_through_trigger_and_limit_closes_what_is_left(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        broker.price = 90.0
        await stop_watchdog.check_stops(ACCOUNT_ID, client, {SYMBOL: 90.0})
        assert broker.stop()["status"] == 1                      # confirmed cancelled first
        [sell] = broker.sells()
        assert (sell["qty"], sell["status"]) == (10, 2) and broker.net[SYMBOL] == 0
        p = await only_position()
        assert p.status == "CLOSED" and p.exit_reason.startswith("STOP_SKIPPED")
        assert any("past its stop-loss's limit 96.53" in a for a in watch)

    async def test_between_the_trigger_and_the_limit_nothing_is_done(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        for price in (97.5, 97.0, 96.6):                         # the stop should fill here
            await stop_watchdog.check_stops(ACCOUNT_ID, client, {SYMBOL: price})
        assert len(broker.sent) == 2 and watch == []
        assert (await only_position()).status == "OPEN"

    async def test_a_fast_move_that_recovers_above_the_limit(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        for price in (97.0, 96.8, 99.0, 100.0):
            await stop_watchdog.check_stops(ACCOUNT_ID, client, {SYMBOL: price})
        assert len(broker.sent) == 2 and watch == []
        assert (await only_position()).status == "OPEN" and broker.stop()["status"] == 6

    async def test_below_the_limit_but_the_stop_filled_meanwhile_sends_no_close(
            self, world, watch, monkeypatch):
        """The read said "working"; FYERS answers the cancel with the stop already filled."""
        broker, client = await opened(monkeypatch)
        broker.price = 90.0
        broker.race_on_cancel = True
        await stop_watchdog.check_stops(ACCOUNT_ID, client, {SYMBOL: 90.0})
        assert broker.sells() == [] and broker.net[SYMBOL] == 0       # the stop sold it
        assert len(broker.of_type(2)) == 1                            # only the entry

    async def test_a_stop_that_filled_is_not_second_guessed(self, world, watch, monkeypatch):
        """Positions still show 10 (they lag) while the order book shows the stop filled."""
        broker, client = await opened(monkeypatch)
        stop = broker.stop()
        stop["status"], stop["filledQty"] = 2, stop["qty"]
        await stop_watchdog.check_stops(ACCOUNT_ID, client, {SYMBOL: 90.0})
        assert len(broker.sent) == 2 and watch == []

    async def test_no_price_no_action(self, world, watch, monkeypatch):
        """A quote outage: nothing was fetched this cycle, so nothing can be said."""
        broker, client = await opened(monkeypatch)
        broker.price = None
        for prices in ({}, {"NSE:OTHER-EQ": 50.0}):
            await stop_watchdog.check_stops(ACCOUNT_ID, client, prices)
        assert len(broker.sent) == 2 and watch == []
        assert (await only_position()).status == "OPEN"

    async def test_the_monitor_never_acts_on_an_old_price(self, world, watch, monkeypatch):
        """loss_limit keeps prices up to 30 s old for other uses; this one is never given them."""
        from backend.services import loss_limit
        broker, client = await opened(monkeypatch)
        loss_limit._marks[SYMBOL] = (loss_limit.time.monotonic(), 90.0)    # a fresh-looking mark
        broker.price = None                                                  # but the feed is down
        await stop_watchdog.check_stops(
            ACCOUNT_ID, client, await loss_limit.fetch_prices(client, [SYMBOL]))
        assert len(broker.sent) == 2 and watch == []
        loss_limit._marks.clear()

    async def test_an_unreadable_order_book_sends_nothing(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        broker.book_up = False
        await stop_watchdog.check_stops(ACCOUNT_ID, client, {SYMBOL: 90.0})
        assert len(broker.sent) == 2           # no action; one alert, that it can't look
        assert len(watch) == 1 and "order book can't be read" in watch[0]

    async def test_a_stop_market_has_no_limit_to_skip(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        stop = broker.stop()
        stop["type"], stop["limitPrice"] = 3, 0
        await stop_watchdog.check_stops(ACCOUNT_ID, client, {SYMBOL: 50.0})
        assert len(broker.sent) == 2 and watch == []
        assert (await only_position()).sl_order_type == 3

    async def test_a_limit_on_the_wrong_side_is_reported(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        broker.stop()["limitPrice"] = 99.0
        for _ in range(2):
            await stop_watchdog.check_stops(ACCOUNT_ID, client, {SYMBOL: 100.0})
        assert len(broker.sent) == 2 and any("NOT PROTECTED" in a for a in watch)

    async def test_it_gives_up_after_three_closes_and_says_so(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        close = AsyncMock(return_value=(0, 1))
        monkeypatch.setattr(pt, "close_live_positions", close)
        for _ in range(5):
            await stop_watchdog.check_stops(ACCOUNT_ID, client, {SYMBOL: 90.0})
        assert close.await_count == stop_watchdog.MAX_CLOSE_ATTEMPTS
        assert any("CHECK FYERS NOW" in a for a in watch)

    async def test_the_monitor_runs_it_for_live_accounts_only(self, world, watch, monkeypatch):
        from backend.core.trading_settings import LIVE, PAPER
        from backend.database import get_async_session
        from backend.services import loss_limit
        from backend.services.trading_account import save_settings
        from tests.market_sim import SETTINGS
        broker, client = await opened(monkeypatch)
        async with get_async_session() as s:
            await save_settings(s, ACCOUNT_ID, LIVE, SETTINGS, "t")
        broker.price = 96.0                          # below the limit; a loss of about 40
        await loss_limit._check(ACCOUNT_ID, LIVE, client)
        assert broker.net[SYMBOL] == 0 and any("past its stop-loss's limit" in a for a in watch)
        calls = AsyncMock()
        monkeypatch.setattr(stop_watchdog, "check_stops", calls)
        await loss_limit._check(ACCOUNT_ID, PAPER, client)
        calls.assert_not_awaited()


def set_held(broker, held, symbol=SYMBOL):
    """FYERS holds ``held``: what was bought or sold outside the app is in its trade book."""
    filled = sum(o["side"] * o["filledQty"] for o in broker.orders if o["symbol"] == symbol)
    if held != filled:
        broker._accept({"symbol": symbol, "qty": abs(held - filled), "type": 2,
                        "side": 1 if held > filled else -1, "stopPrice": 0})
        broker.stale_reads = 0
    broker.net[symbol] = held


def new_process(monkeypatch):
    """What a restart loses: the monitor's memory and the order module's caches. The
    database (the symbol holds among it) stays."""
    monkeypatch.setattr(stop_watchdog, "_seen", {})
    monkeypatch.setattr(stop_watchdog, "_seen_over", {})
    monkeypatch.setattr(stop_watchdog, "_uncovered", {})
    monkeypatch.setattr(stop_watchdog, "_cancel_attempts", {})
    monkeypatch.setattr(orders, "_hold_seen", {})
    monkeypatch.setattr(orders, "_last_good", {})
    monkeypatch.setattr(orders, "_disagree", {})
    monkeypatch.setattr(orders, "_late_pending", {})
    monkeypatch.setattr(orders, "_sent", set())
    monkeypatch.setattr(orders, "_in_progress", set())


@pytest.fixture(autouse=True)
async def fresh_state(request, monkeypatch):
    """A new process, and no symbol held; none left behind for the next test either.
    Only the database tests touch the database (and release their connections)."""
    new_process(monkeypatch)
    uses_database = request.node.get_closest_marker("database") is not None
    if uses_database:
        await no_holds()
    yield
    if uses_database:
        await no_holds()
        from backend.database import close_engine
        await close_engine()


async def no_holds():
    """The shared reset_db does not know the symbol_holds or the carried_in_snapshots table."""
    from sqlalchemy import text

    from backend.database import get_async_session
    try:
        async with get_async_session() as s:
            await s.execute(text("DELETE FROM symbol_holds"))
            await s.execute(text("DELETE FROM carried_in_snapshots"))
            await s.commit()
    except Exception:       # no database: the unit tests need none
        pass


class TestTheQuantityRule:
    @pytest.mark.parametrize("direction,stop,net,expected", [
        ("LONG", 10, 10, ("ok", 10)), ("LONG", 6, 10, ("short", 10)),
        ("LONG", 10, 5, ("over", 5)), ("LONG", 10, 0, ("over", 0)),
        ("LONG", 10, -10, ("over", 0)),             # FYERS shows the other side
        ("SHORT", 10, -10, ("ok", 10)), ("SHORT", 4, -10, ("short", 10)),
        ("SHORT", 10, 10, ("over", 0))])
    def test_stop_against_held(self, direction, stop, net, expected):
        assert stop_watchdog.quantity_state(direction, stop, net) == expected


@pytest.mark.database
class TestTheStopQuantityInTheMonitor:
    """The working stop's quantity at FYERS against what FYERS shows held."""

    async def cycle(self, client, times=2, price=100.0):
        for _ in range(times):
            await stop_watchdog.check_stops(ACCOUNT_ID, client, {SYMBOL: price})

    async def test_equal_is_fine(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        await self.cycle(client, 3)
        assert watch == [] and stop_watchdog.uncovered_quantity((await only_position()).id) == 0
        assert not await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    async def test_equal_after_a_partial_exit(self, world, watch, monkeypatch):
        """5 of the 10 sold, and the stop for the rest is for 5."""
        broker, client = await opened(monkeypatch)
        set_held(broker, 5)
        broker.stop()["qty"] = 5
        await self.cycle(client, 3)
        assert watch == [] and not await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    async def test_a_partly_filled_stop_covers_what_is_left(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        broker.stop()["filledQty"] = 4          # 4 of its 10 sold; 6 held, 6 still covered
        set_held(broker, 6)
        await self.cycle(client, 3)
        assert watch == []

    async def test_a_smaller_stop_leaves_the_rest_uncovered_and_says_so(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        broker.stop()["qty"] = 6                # 10 held, the stop is for 6
        await self.cycle(client, 1)
        assert watch == []                      # once could be positions lagging
        await self.cycle(client, 1)
        position = await only_position()
        assert stop_watchdog.uncovered_quantity(position.id) == 4
        assert any("4 have NO STOP-LOSS" in a for a in watch)
        assert not await orders.is_blocked(ACCOUNT_ID, SYMBOL)   # not blocked: it is protected
        assert len(broker.sent) == 2                              # and nothing was resized
        from backend.services.order_recovery import unprotected_positions
        [banner] = await unprotected_positions()
        assert (banner["uncovered_quantity"], banner["position_id"]) == (4, position.id)

    async def test_the_banner_names_the_uncovered_shares(self, world, watch, monkeypatch):
        from tests.test_review6 import api
        broker, client = await opened(monkeypatch)
        broker.stop()["qty"] = 6
        await self.cycle(client, 2)
        r = await api("GET", "/orders/unprotected", client=client)
        [shown] = r.json()["positions"]
        assert shown["uncovered_quantity"] == 4 and "4 shares have NO STOP-LOSS" in shown["warning"]

    async def test_a_larger_stop_holds_the_symbol_and_alerts(self, world, watch, monkeypatch):
        """Half sold, but the stop is still for 10: it would open a short of 5."""
        broker, client = await opened(monkeypatch)
        set_held(broker, 5)
        own = broker.stop()
        broker.answers = ["reject"]                  # (the new one for 5 is refused)
        await self.cycle(client, 1)
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        assert any("is for 10" in a and "FYERS shows 5 held" in a for a in watch)
        assert own["status"] == 1 and own["qty"] == 10   # cancelled, not resized

    async def test_nothing_is_sent_in_a_held_symbol(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        set_held(broker, 5)
        broker.answers = ["reject"]
        await self.cycle(client, 2)
        sent = len(broker.sent)
        order = {"symbol": SYMBOL, "qty": 5, "type": 2, "side": -1, "stopPrice": 0}
        for purpose in (orders.CLOSE, orders.ENTRY):
            resp = await orders.send(client, ACCOUNT_ID, order, purpose)
            assert resp.status == "not_sent" and len(broker.sent) == sent
            assert "on hold" in resp.message
        other = {**order, "symbol": "NSE:OTHER-EQ"}
        broker.net["NSE:OTHER-EQ"] = 5      # the shares that close takes
        assert not await orders.is_blocked(ACCOUNT_ID, "NSE:OTHER-EQ")
        assert (await orders.send(client, ACCOUNT_ID, other, orders.CLOSE)).status != "not_sent"

    async def test_the_hold_ends_when_fyers_shows_the_stop_equal_to_what_is_held(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        set_held(broker, 5)
        broker.answers = ["reject"]
        await self.cycle(client, 2)
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        stop = {"symbol": SYMBOL, "qty": 5, "type": 3, "side": -1, "stopPrice": 98.0}
        assert (await orders.send(client, ACCOUNT_ID, stop, orders.STOP_LOSS)).success
        await self.cycle(client, 1)             # the user's new stop, or ours: FYERS shows 5 = 5
        assert not await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    async def test_it_stays_while_the_stop_does_not_cover_what_is_held(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        set_held(broker, 5)
        broker.answers = ["reject"]
        await self.cycle(client, 2)
        await self.cycle(client, 3)
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    async def test_a_symbol_fyers_shows_flat_with_no_working_stop_is_released(
            self, world, watch, monkeypatch):
        """Nothing held, and once its stop is cancelled nothing working: nothing to guard."""
        broker, client = await opened(monkeypatch)
        set_held(broker, 0)                  # closed elsewhere; the stop still waited
        await self.cycle(client, 2)
        assert broker.stop()["status"] == 1
        assert not await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    async def test_a_difference_seen_once_is_not_acted_on(self, world, watch, monkeypatch):
        """FYERS' positions trail its order book: the next read agrees."""
        broker, client = await opened(monkeypatch)
        broker.net[SYMBOL] = 5                   # the positions only: no such trade
        await self.cycle(client, 1)
        broker.net[SYMBOL] = 10
        await self.cycle(client, 3)
        assert watch == [] and not await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    async def test_unreadable_or_missing_positions_say_nothing(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        broker.positions_up = False
        await self.cycle(client, 3)
        assert watch == [] and not await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        broker.positions_up = True
        broker.net.pop(SYMBOL)                  # FYERS lists no row: not the same as 0
        await self.cycle(client, 3)
        assert watch == [] and not await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    async def test_a_hold_stays_while_fyers_cannot_be_read(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        set_held(broker, 5)
        broker.answers = ["reject"]
        await self.cycle(client, 2)
        broker.positions_up = False
        await self.cycle(client, 2)
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        broker.positions_up, broker.book_up = True, False
        await self.cycle(client, 2)
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)


@pytest.mark.database
class TestAnOversizedStopIsCancelled:
    """A stop larger than the position (seen twice) is cancelled, confirmed at FYERS."""

    async def over(self, monkeypatch, held=5, replaced=False):
        broker, client = await opened(monkeypatch)
        set_held(broker, held)           # 5 left, the stop still for 10
        if not replaced:
            broker.answers = ["reject"]  # no new stop goes on: the NO_STOP state
        return broker, client

    async def cycle(self, client, times=2):
        for _ in range(times):
            await stop_watchdog.check_stops(ACCOUNT_ID, client, {SYMBOL: 100.0})

    async def test_the_trade_book_is_enough_at_once(self, world, watch, monkeypatch):
        broker, client = await self.over(monkeypatch)
        own = broker.stop()
        await self.cycle(client, 1)
        assert own["status"] == 1

    async def test_positions_alone_need_two_sights(self, world, watch, monkeypatch):
        """The trade book is down: the smaller of the positions (5) and the last held the
        books gave (10) says the stop is too large, and only that."""
        broker, client = await opened(monkeypatch)
        own = broker.stop()
        broker.tradebook = lambda data=None: {"s": "error", "message": "down"}
        broker.net[SYMBOL] = 5
        await self.cycle(client, 1)
        assert own["status"] == 6 and await orders.get_hold(ACCOUNT_ID, SYMBOL) is None
        await self.cycle(client, 1)
        assert own["status"] == 1

    async def test_confirmed_cancelled_leaves_no_stop_and_says_so(
            self, world, watch, monkeypatch):
        broker, client = await self.over(monkeypatch)
        await self.cycle(client)
        position = await only_position()
        assert broker.stop()["status"] == 1                  # cancelled at FYERS
        assert position.sl_order_id is None                  # and forgotten by us
        hold = await orders.get_hold(ACCOUNT_ID, SYMBOL)
        assert (hold.state, hold.held_quantity, hold.stop_quantity) == (orders.NO_STOP, 5, 10)
        assert any("CANCELLED (confirmed)" in a and "NO STOP-LOSS" in a for a in watch)
        from tests.test_review6 import api
        r = await api("GET", "/orders/unprotected", client=client)
        [shown] = r.json()["positions"]
        assert shown["position_id"] == position.id and shown["held_quantity"] == 5
        assert "NO STOP-LOSS" in shown["warning"]
        assert len(broker.sent) == 3                         # entry + the stop: nothing new

    async def test_only_a_stop_no_larger_than_what_is_held_may_follow(
            self, world, watch, monkeypatch):
        broker, client = await self.over(monkeypatch)
        await self.cycle(client)
        order = {"symbol": SYMBOL, "qty": 5, "type": 3, "side": -1, "stopPrice": 98.0}
        too_big = await orders.send(client, ACCOUNT_ID, {**order, "qty": 10}, orders.STOP_LOSS)
        assert too_big.status == "not_sent"
        close = await orders.send(client, ACCOUNT_ID, {**order, "type": 2}, orders.CLOSE)
        assert close.status == "not_sent"
        assert (await orders.send(client, ACCOUNT_ID, order, orders.STOP_LOSS)).success
        await self.cycle(client, 1)                          # FYERS shows 5 against 5
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is None

    async def test_the_admin_stop_is_sized_from_what_fyers_holds(
            self, world, watch, monkeypatch):
        from tests.test_review6 import api
        broker, client = await self.over(monkeypatch)
        await self.cycle(client)
        position = await only_position()                     # our records still say 10
        r = await api("GET", f"/orders/positions/{position.id}/manual", client=client)
        assert r.json()["problem"] is None and r.json()["quantity"] == 5
        r = await api("POST", f"/orders/positions/{position.id}/stop", client=client,
                      confirm=r.json()["stop_confirm"], quantity=5)
        assert r.status_code == 200, r.text
        placed = [o for o in broker.orders if o["type"] == 4 and o["status"] == 6]
        assert [o["qty"] for o in placed] == [5]             # from FYERS, not our 10
        assert (await only_position()).sl_order_id == placed[0]["id"]

    async def test_filled_during_the_cancel_may_have_reversed_the_position(
            self, world, watch, monkeypatch):
        broker, client = await self.over(monkeypatch)
        broker.race_on_cancel = True
        await self.cycle(client)
        hold = await orders.get_hold(ACCOUNT_ID, SYMBOL)
        assert hold.state == orders.REVERSED
        assert any("CHECK FYERS NOW" in a and "doubled or reversed" in a for a in watch)
        sent = len(broker.sent)
        order = {"symbol": SYMBOL, "qty": 5, "type": 3, "side": -1, "stopPrice": 98.0}
        for purpose in (orders.STOP_LOSS, orders.CLOSE, orders.ENTRY):
            assert (await orders.send(client, ACCOUNT_ID, order, purpose)).status == "not_sent"
        await self.cycle(client, 3)                          # and nothing more is ever sent
        assert len(broker.sent) == sent
        from tests.test_review6 import api
        r = await api("GET", "/orders/unprotected", client=client)
        assert any("REVERSED" in p["warning"] for p in r.json()["positions"])

    async def test_not_shown_ended_in_time_is_in_doubt(self, world, watch, monkeypatch):
        broker, client = await self.over(monkeypatch)
        broker.cancel_order = lambda data: {"s": "ok"}       # acknowledged, never happens
        await self.cycle(client)
        hold = await orders.get_hold(ACCOUNT_ID, SYMBOL)
        assert hold.state == orders.OVERSIZED
        assert any("IN DOUBT" in a for a in watch)
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        order = {"symbol": SYMBOL, "qty": 5, "type": 3, "side": -1, "stopPrice": 98.0}
        assert (await orders.send(client, ACCOUNT_ID, order, orders.STOP_LOSS)).status == "not_sent"

    async def test_it_gives_up_after_three_cancels(self, world, watch, monkeypatch):
        broker, client = await self.over(monkeypatch)
        broker.cancel_order = lambda data: {"s": "ok"}
        await self.cycle(client, 8)
        assert any("3 cancels did not finish" in a for a in watch)

    async def test_the_cancel_goes_under_the_kill_switch_and_the_hold(
            self, world, watch, monkeypatch):
        broker, client = await self.over(monkeypatch)
        monkeypatch.setattr(orders, "new_orders_blocked",
                            AsyncMock(return_value="the KILL SWITCH is on"))
        await self.cycle(client)
        assert broker.stop()["status"] == 1
        # and under the hold a cancel is never refused
        stop = {"symbol": SYMBOL, "qty": 5, "type": 3, "side": -1, "stopPrice": 97.0}
        placed = await orders.send(client, ACCOUNT_ID, stop, orders.STOP_LOSS)
        assert placed.success                                # allowed: confirmed cancelled
        await orders.set_hold(ACCOUNT_ID, SYMBOL, orders.REVERSED, "test")
        resp = await orders.cancel(client, ACCOUNT_ID, placed.order_id, "test")
        assert resp.status != "not_sent"

    async def test_a_closer_closes_nothing_in_a_held_symbol(self, world, watch, monkeypatch):
        broker, client = await self.over(monkeypatch)
        await orders.set_hold(ACCOUNT_ID, SYMBOL, orders.OVERSIZED, "test")
        sent, working = len(broker.sent), broker.stop()["status"]
        closed, total = await pt.close_live_positions("TEST", account_id=ACCOUNT_ID, symbol=SYMBOL)
        assert closed == 0 and len(broker.sent) == sent
        assert broker.stop()["status"] == working            # its stop was not even cancelled

    async def test_a_restart_with_a_hold_sends_nothing_in_the_symbol(
            self, world, watch, monkeypatch):
        broker, client = await self.over(monkeypatch)
        await self.cycle(client)
        sent = len(broker.sent)
        new_process(monkeypatch)                             # the process restarts
        order = {"symbol": SYMBOL, "qty": 5, "type": 2, "side": -1, "stopPrice": 0}
        for purpose in (orders.CLOSE, orders.ENTRY, orders.STOP_LOSS):
            resp = await orders.send(client, ACCOUNT_ID, {**order, "qty": 10}, purpose)
            assert resp.status == "not_sent"
        assert len(broker.sent) == sent
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        closed, _ = await pt.close_live_positions("TEST", account_id=ACCOUNT_ID, symbol=SYMBOL)
        assert closed == 0 and len(broker.sent) == sent

    async def test_a_restart_with_the_database_down_still_holds_what_it_knew(
            self, world, watch, monkeypatch):
        broker, client = await self.over(monkeypatch)
        await self.cycle(client)
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL)     # read once: remembered
        async def broken(*a, **k):
            raise OSError("database down")
        monkeypatch.setattr(orders, "get_hold", broken)
        assert (await orders.known_hold(ACCOUNT_ID, SYMBOL)).state == orders.NO_STOP

    async def test_the_monitor_looks_after_holds_with_no_open_position(
            self, world, watch, monkeypatch):
        broker, client = await self.over(monkeypatch)
        await orders.set_hold(ACCOUNT_ID, "NSE:GONE-EQ", orders.NO_STOP, "x", held_quantity=3)
        broker.net["NSE:GONE-EQ"] = 0                        # FYERS: flat, no working stop
        await stop_watchdog.check_stops(ACCOUNT_ID, client, {}, act=False)
        assert await orders.get_hold(ACCOUNT_ID, "NSE:GONE-EQ") is None
        broker.net.pop("NSE:GONE-EQ")                        # not listed: no proof
        await orders.set_hold(ACCOUNT_ID, "NSE:GONE-EQ", orders.NO_STOP, "x", held_quantity=3)
        await stop_watchdog.check_stops(ACCOUNT_ID, client, {}, act=False)
        assert await orders.get_hold(ACCOUNT_ID, "NSE:GONE-EQ") is not None


@pytest.mark.database
class TestTheStopMustBeTheOneWeExpect:
    """Opposite side, our recorded trigger (tick rounding allowed), a protective limit."""

    async def cycle(self, client, times=2):
        for _ in range(times):
            await stop_watchdog.check_stops(ACCOUNT_ID, client, {SYMBOL: 100.0})

    async def test_a_buy_stop_on_a_long_position_is_cancelled_and_held(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        broker.stop()["side"] = 1               # a buy stop with a limit above its trigger
        broker.stop()["limitPrice"] = 99.5
        await self.cycle(client, 1)             # at once: it would add to the position
        assert any("NOT PROTECTED" in a for a in watch)
        assert broker.stop()["status"] == 1
        hold = await orders.get_hold(ACCOUNT_ID, SYMBOL)
        assert (hold.state, hold.held_quantity) == (orders.NO_STOP, 10)
        assert (await only_position()).sl_order_id is None
        assert any("CANCELLED (confirmed)" in a for a in watch)
        from tests.test_review6 import api
        r = await api("GET", "/orders/unprotected", client=client)
        assert any("NO STOP-LOSS" in p["warning"] for p in r.json()["positions"])

    async def test_a_sell_stop_on_a_short_position_is_the_right_side(
            self, world, watch, monkeypatch):
        position = SimpleNamespace(direction="SHORT", symbol=SYMBOL, sl_price=102.0, id=1)
        assert stop_watchdog._expected(position) == (1, 102.0)
        position.direction = "LONG"
        assert stop_watchdog._expected(position) == (-1, 102.0)

    async def test_a_wrong_trigger_is_reported_with_the_banner_but_not_cancelled(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        broker.stop()["stopPrice"] = 90.0       # we recorded 98
        await self.cycle(client, 3)
        assert any("NOT PROTECTED" in a and "trigger" in a for a in watch)
        assert broker.stop()["status"] == 6 and await orders.get_hold(ACCOUNT_ID, SYMBOL) is None
        from tests.test_review6 import api
        r = await api("GET", "/orders/unprotected", client=client)
        [shown] = r.json()["positions"]
        assert "NO STOP-LOSS that protects" in shown["warning"] and shown["unresolved_order"]

    async def test_a_wrong_trigger_needs_two_cycles_in_a_row(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        broker.stop()["stopPrice"] = 90.0
        await self.cycle(client, 1)
        assert watch == [] and not stop_watchdog.not_protecting((await only_position()).id)
        from tests.test_review6 import api
        assert (await api("GET", "/orders/unprotected", client=client)).json()["positions"] == []
        broker.stop()["stopPrice"] = 98.0       # a trail that was mid-update: right again
        await self.cycle(client, 1)
        broker.stop()["stopPrice"] = 90.0       # wrong once more: counts from one again
        await self.cycle(client, 1)
        assert watch == []
        await self.cycle(client, 1)
        assert any("NOT PROTECTED" in a for a in watch)

    async def test_a_wrong_limit_needs_two_cycles_too(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        broker.stop()["limitPrice"] = 99.0
        await self.cycle(client, 1)
        assert watch == []
        await self.cycle(client, 1)
        assert any("NOT PROTECTED" in a for a in watch)

    async def test_a_trigger_rounded_to_the_tick_is_fine(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        broker.stop()["stopPrice"] = 98.01      # one tick (0.01) from 98.00
        await self.cycle(client, 3)
        assert watch == []
        r = await __import__("tests.test_review6", fromlist=["api"]).api(
            "GET", "/orders/unprotected", client=client)
        assert r.json()["positions"] == []

    async def test_two_ticks_off_is_not(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        broker.stop()["stopPrice"] = 98.05
        await self.cycle(client, 2)
        assert any("NOT PROTECTED" in a for a in watch)

    async def test_the_recorded_trigger_follows_a_trail(self, world, watch, monkeypatch):
        """We move the stop up and record it: the new trigger is the one expected."""
        broker, client = await opened(monkeypatch)
        broker.stop()["stopPrice"] = 99.0
        position = await only_position()
        from sqlalchemy import text

        from backend.database import get_async_session
        async with get_async_session() as s:
            await s.execute(text("UPDATE positions SET sl_price = 99.0 WHERE id = :i"),
                            {"i": position.id})
            await s.commit()
        await self.cycle(client, 3)
        assert watch == []


async def age_hold(days=2):
    from sqlalchemy import text

    from backend.database import get_async_session
    async with get_async_session() as s:
        await s.execute(text("UPDATE symbol_holds SET created_at = created_at - "
                             "make_interval(days => :d)"), {"d": days})
        await s.commit()


@pytest.mark.database
class TestAHoldFromAnEarlierDay:
    """No lapse by date: released only when FYERS positively shows the symbol flat with no
    working order; otherwise kept, alerted, and shown on the dashboard."""

    async def held(self, monkeypatch, state=orders.NO_STOP, held=5):
        broker, client = await opened(monkeypatch)
        await orders.set_hold(ACCOUNT_ID, SYMBOL, state, "from yesterday", held_quantity=held)
        await age_hold()
        return broker, client

    async def cycle(self, client, times=1):
        for _ in range(times):
            await stop_watchdog.check_stops(ACCOUNT_ID, client, {}, act=False)

    async def test_it_still_blocks_after_midnight(self, world, watch, monkeypatch):
        broker, client = await self.held(monkeypatch)
        order = {"symbol": SYMBOL, "qty": 5, "type": 2, "side": -1, "stopPrice": 0}
        assert (await orders.send(client, ACCOUNT_ID, order, orders.CLOSE)).status == "not_sent"
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    async def test_a_position_still_at_fyers_keeps_it_and_alerts(
            self, world, watch, monkeypatch):
        broker, client = await self.held(monkeypatch)       # FYERS still shows 10, with a stop
        await self.cycle(client)
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is not None
        assert any("STILL ON HOLD from an earlier day" in a for a in watch)

    async def test_a_working_order_keeps_it_even_with_no_position(
            self, world, watch, monkeypatch):
        broker, client = await self.held(monkeypatch)
        broker.net[SYMBOL] = 0                              # flat, but the stop still works
        await self.cycle(client)
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is not None
        assert any("STILL ON HOLD" in a for a in watch)

    async def test_unreadable_positions_keep_it(self, world, watch, monkeypatch):
        broker, client = await self.held(monkeypatch)
        broker.stop()["status"] = 1
        broker.net[SYMBOL] = 0
        broker.positions_up = False
        await self.cycle(client, 2)
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is not None

    async def test_an_unreadable_order_book_keeps_it(self, world, watch, monkeypatch):
        broker, client = await self.held(monkeypatch)
        broker.stop()["status"] = 1
        broker.net[SYMBOL] = 0
        broker.book_up = False
        await self.cycle(client, 2)
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is not None

    async def test_flat_with_no_working_order_releases_it(self, world, watch, monkeypatch):
        broker, client = await self.held(monkeypatch)
        broker.stop()["status"] = 1
        broker.net[SYMBOL] = 0
        await self.cycle(client)
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is None
        assert not await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    async def test_no_row_at_all_is_not_proof_of_flat(self, world, watch, monkeypatch):
        """FYERS lists no row for the symbol: that is not a positive reading of zero."""
        broker, client = await self.held(monkeypatch)
        broker.stop()["status"] = 1
        broker.net.pop(SYMBOL)
        await self.cycle(client, 2)
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is not None
        assert any("STILL ON HOLD" in a for a in watch)

    async def test_the_sweep_looks_after_an_account_with_no_position(
            self, world, watch, monkeypatch):
        """No open position or trade today: the monitor would never visit this account."""
        broker, client = await self.held(monkeypatch)
        broker.stop()["status"] = 1
        broker.net[SYMBOL] = 0
        await stop_watchdog.sweep_holds({ACCOUNT_ID: client})
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is None

    async def test_the_sweep_keeps_a_hold_whose_account_has_no_client(
            self, world, watch, monkeypatch):
        broker, client = await self.held(monkeypatch)
        await stop_watchdog.sweep_holds({})
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is not None
        assert any("STILL ON HOLD" in a for a in watch)

    async def test_the_monitor_runs_the_sweep_for_accounts_it_does_not_visit(
            self, world, watch, monkeypatch):
        broker, client = await self.held(monkeypatch)
        broker.stop()["status"] = 1
        broker.net[SYMBOL] = 0
        from backend.services import loss_limit
        monkeypatch.setattr(loss_limit, "accounts_to_monitor", AsyncMock(return_value=set()))
        monkeypatch.setattr("backend.services.order_recovery.resolve_orders", AsyncMock())
        await loss_limit.check_loss_limits()
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is None

    async def test_a_reversed_hold_needs_flat_even_today(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        await orders.set_hold(ACCOUNT_ID, SYMBOL, orders.REVERSED, "may be reversed",
                              held_quantity=5)
        broker.net[SYMBOL] = -5
        broker.stop()["status"] = 1
        await self.cycle(client, 2)
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is not None
        broker.net[SYMBOL] = 0
        await self.cycle(client)
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is None

    async def test_the_dashboard_lists_it(self, world, watch, monkeypatch):
        from tests.test_review6 import api
        broker, client = await self.held(monkeypatch)
        r = await api("GET", "/orders/unprotected", client=client)
        [shown] = r.json()["holds"]
        assert shown["symbol"] == SYMBOL and shown["from_an_earlier_day"] is True
        assert "ON HOLD" in shown["warning"] and "earlier day" in shown["warning"]


@pytest.mark.database
class TestTheLiveTestOrder:
    async def _run(self, monkeypatch, broker):
        from tests.test_review6 import api
        monkeypatch.setattr(live_test_order, "POLL_SECONDS", 0)
        monkeypatch.setattr(orders, "_LOOK_UP_DELAYS", (0, 0, 0))
        r = await api("POST", "/orders/live-test", client=client_for(broker),
                      account_id=ACCOUNT_ID, symbol=SYMBOL, confirm="BUY 1 SIM")
        assert r.status_code == 200
        return r.json()

    @staticmethod
    def step(result, name):
        [s] = [s for s in result["steps"] if s["step"] == name]
        return s

    async def test_a_stop_limit_is_accepted_and_what_fyers_holds_is_recorded(
            self, world, monkeypatch):
        result = await self._run(monkeypatch, StopLimitBroker())
        working = self.step(result, "stop-loss working")
        assert working["ok"] and (working["fyers_type"], working["fyers_limit"]) == (4, 96.53)
        assert "stop-limit, limit ₹96.53" in working["fyers_shows"]
        assert result["passed"]

    async def test_a_stop_whose_limit_is_on_the_wrong_side_is_not_working(
            self, world, monkeypatch):
        broker = StopLimitBroker()
        real = broker._accept

        def wrong_side(data):
            order = real(data)
            if data["type"] == 3:
                order["limitPrice"] = data["stopPrice"] + 1
            return order
        broker._accept = wrong_side
        result = await self._run(monkeypatch, broker)
        working = self.step(result, "stop-loss working")
        assert not working["ok"] and "wrong side" in working["message"]
        assert not result["passed"]

    async def test_positions_that_trail_the_order_book_are_asked_again(
            self, world, monkeypatch):
        broker = StopLimitBroker()
        broker.positions_lag = 3
        result = await self._run(monkeypatch, broker)
        flat = self.step(result, "FYERS shows it flat")
        assert flat["ok"] and flat["fyers_quantity"] == 0 and result["passed"]

    @staticmethod
    def without_a_row(broker):
        """The row is gone once the share is sold."""
        real = broker.positions
        broker.positions = lambda: {**real(), "netPositions": [
            p for p in real()["netPositions"] if p["symbol"] != SYMBOL or not any(
                o["side"] < 0 and o["filledQty"] for o in broker.orders)]}

    async def test_a_row_at_zero_is_flat(self, world, monkeypatch):
        result = await self._run(monkeypatch, StopLimitBroker())
        flat = self.step(result, "FYERS shows it flat")
        assert flat["ok"] and flat["fyers_row"]["netQty"] == 0

    async def test_no_row_is_flat_only_with_the_trade_book_to_prove_it(
            self, world, monkeypatch):
        """Our buy and our sell, both filled, in FYERS' trade book: 1 and 1."""
        broker = StopLimitBroker()
        self.without_a_row(broker)
        result = await self._run(monkeypatch, broker)
        flat = self.step(result, "FYERS shows it flat")
        assert flat["ok"] and flat["fyers_row"] == {} and sorted(flat["trade_book"].values()) == [1, 1]
        assert "trade book shows 1 bought and sold" in flat["message"]

    @staticmethod
    def after_the_sell(broker, answer):
        """The trade book answers ``answer`` once something has been sold."""
        real = broker.tradebook
        broker.tradebook = lambda data=None: answer if any(
            o["side"] < 0 and o["filledQty"] for o in broker.orders) else real()

    async def test_no_row_and_no_trade_book_proof_fails_loudly(self, world, monkeypatch):
        broker = StopLimitBroker()
        self.without_a_row(broker)
        self.after_the_sell(broker, {"s": "ok", "tradeBook": []})
        result = await self._run(monkeypatch, broker)
        flat = self.step(result, "FYERS shows it flat")
        assert not flat["ok"] and flat["fyers_row"] == {}
        assert sorted(flat["trade_book"].values()) == [0, 0]       # the raw data is there
        assert "doesn't show the buy and the sell" in flat["message"] and not result["passed"]

    async def test_no_row_and_a_sell_that_is_not_all_of_the_buy_fails(self, world, monkeypatch):
        broker = StopLimitBroker()
        self.without_a_row(broker)
        real = broker.tradebook
        broker.tradebook = lambda data=None: {"s": "ok", "tradeBook": [
            t for t in real()["tradeBook"] if t["orderTag"] and t["orderNumber"] == "O1"]}
        result = await self._run(monkeypatch, broker)
        assert not self.step(result, "FYERS shows it flat")["ok"]

    async def test_no_row_and_an_unreadable_trade_book_fails(self, world, monkeypatch):
        broker = StopLimitBroker()
        self.without_a_row(broker)
        self.after_the_sell(broker, {"s": "error"})
        result = await self._run(monkeypatch, broker)
        flat = self.step(result, "FYERS shows it flat")
        assert not flat["ok"] and flat["trade_book"] is None

    async def test_a_row_without_a_quantity_is_not_flat(self, world, monkeypatch):
        broker = StopLimitBroker()
        real = broker.positions         # (the row is damaged only once something is sold)
        broker.positions = lambda: (
            {"s": "ok", "netPositions": [{"symbol": SYMBOL}]}
            if any(o["side"] < 0 and o["filledQty"] for o in broker.orders) else real())
        result = await self._run(monkeypatch, broker)
        flat = self.step(result, "FYERS shows it flat")
        assert not flat["ok"] and "no quantity" in flat["message"]

    async def test_a_row_still_at_one_is_not_rescued_by_the_trade_book(
            self, world, monkeypatch):
        """Someone else may hold that share: a row showing shares is never flat."""
        broker = StopLimitBroker()
        broker.positions_lag = 10_000
        result = await self._run(monkeypatch, broker)
        assert not self.step(result, "FYERS shows it flat")["ok"]

    async def test_still_held_after_every_try_fails_and_logs_the_raw_row(
            self, world, monkeypatch):
        broker = StopLimitBroker()
        broker.positions_lag = 10_000
        result = await self._run(monkeypatch, broker)
        flat = self.step(result, "FYERS shows it flat")
        assert not flat["ok"] and flat["fyers_quantity"] == 1
        assert flat["fyers_row"] == {"symbol": SYMBOL, "netQty": 1, "side": 1}
        assert not result["passed"]

    async def test_unreadable_positions_are_not_flat(self, world, monkeypatch):
        broker = StopLimitBroker()
        real = broker.positions
        broker.positions = lambda: ({"s": "error"} if broker.sells() else real())
        result = await self._run(monkeypatch, broker)
        flat = self.step(result, "FYERS shows it flat")
        assert not flat["ok"] and flat["fyers_quantity"] is None


class TestThePositionsList:
    def test_it_shows_what_fyers_holds(self):
        p = SimpleNamespace(
            id=1, symbol=SYMBOL, timeframe="15M", direction="LONG", entry_price=100,
            quantity=10, sl_price=98, status="OPEN", account_id=ACCOUNT_ID,
            sl_order_type=4, sl_limit_price=96.53)
        out = _position_to_dict(p, live_stop="O2")
        assert (out["stop_loss_type"], out["stop_loss_limit"]) == (4, 96.53)

    def test_before_the_first_read(self):
        p = SimpleNamespace(
            id=1, symbol=SYMBOL, timeframe="15M", direction="LONG", entry_price=100,
            quantity=10, sl_price=98, status="OPEN", account_id=ACCOUNT_ID,
            sl_order_type=None, sl_limit_price=None)
        out = _position_to_dict(p, live_stop="O2")
        assert (out["stop_loss_type"], out["stop_loss_limit"]) == (None, None)


def hold_lines():
    return [line.split(" ")[0] for line in orders._journal_file().read_text().splitlines()]


async def release_api(client, method="POST", **kw):
    from tests.test_review6 import api
    if method == "GET":
        return await api("GET", f"/orders/holds/release?account_id={ACCOUNT_ID}&symbol={SYMBOL}",
                         client=client)
    return await api("POST", "/orders/holds/release", client=client, account_id=ACCOUNT_ID,
                     symbol=SYMBOL, **kw)


PHRASE = "RELEASE HOLD SIM"


@pytest.mark.database
class TestTheAdminReleaseOfAHold:
    """A person lifts a hold, only when FYERS shows no position and no working order."""

    async def held(self, monkeypatch, net=0, working=False):
        broker, client = await opened(monkeypatch)
        await orders.set_hold(ACCOUNT_ID, SYMBOL, orders.NO_STOP, "its stop was cancelled",
                              held_quantity=5)
        broker.net[SYMBOL] = net
        if not working:
            broker.stop()["status"] = 1
        return broker, client

    async def refused(self, client, broker, why):
        sent = len(broker.sent)
        r = await release_api(client, confirm=PHRASE)
        assert r.status_code == 409 and why in r.json()["detail"], r.text
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is not None
        assert "RELEASE_PENDING" not in hold_lines() and len(broker.sent) == sent

    async def test_the_preview_shows_what_fyers_holds(self, world, watch, monkeypatch):
        broker, client = await self.held(monkeypatch, net=0)
        r = await release_api(client, "GET")
        body = r.json()
        assert r.status_code == 200 and body["confirm"] == PHRASE and body["problem"] is None
        assert body["hold"]["state"] == "NO_STOP"
        assert body["fyers"]["position_row"]["netQty"] == 0
        assert body["fyers"]["holdings"] == [{"symbol": SYMBOL, "quantity": 3}]
        assert body["fyers"]["orders"] is not None

    async def test_a_position_at_fyers_refuses(self, world, watch, monkeypatch):
        broker, client = await self.held(monkeypatch, net=5)
        await self.refused(client, broker, "a position in it (net 5)")
        assert (await release_api(client, "GET")).json()["problem"]

    async def test_a_working_order_refuses(self, world, watch, monkeypatch):
        broker, client = await self.held(monkeypatch, net=0, working=True)
        await self.refused(client, broker, "working order")

    async def test_unreadable_positions_refuse(self, world, watch, monkeypatch):
        broker, client = await self.held(monkeypatch)
        broker.positions_up = False
        await self.refused(client, broker, "positions can")

    async def test_an_unreadable_order_book_refuses(self, world, watch, monkeypatch):
        broker, client = await self.held(monkeypatch)
        broker.book_up = False
        await self.refused(client, broker, "order book can")

    async def test_a_position_row_without_a_quantity_refuses(self, world, watch, monkeypatch):
        broker, client = await self.held(monkeypatch)
        real = broker.positions
        broker.positions = lambda: {"s": "ok", "netPositions": [{"symbol": SYMBOL}]} \
            if real() else real()
        await self.refused(client, broker, "no quantity")

    async def test_the_wrong_phrase_refuses(self, world, watch, monkeypatch):
        broker, client = await self.held(monkeypatch)
        r = await release_api(client, confirm="RELEASE HOLD")
        assert r.status_code == 400
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is not None

    async def test_only_an_admin(self, world, watch, monkeypatch):
        from tests.test_review6 import api
        broker, client = await self.held(monkeypatch)
        r = await api("POST", "/orders/holds/release", user="someone", client=client,
                      account_id=ACCOUNT_ID, symbol=SYMBOL, confirm=PHRASE)
        assert r.status_code in (401, 403)
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is not None

    async def test_an_unknown_hold_is_not_found(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        assert (await release_api(client, confirm=PHRASE)).status_code == 404

    async def test_release_lifts_the_block_audits_it_and_sends_nothing(
            self, world, watch, monkeypatch):
        from sqlalchemy import text

        from backend.database import get_async_session
        broker, client = await self.held(monkeypatch)
        sent = len(broker.sent)
        r = await release_api(client, confirm=PHRASE)
        assert r.status_code == 200 and r.json() == {"released": True}
        assert len(broker.sent) == sent                         # an order is never sent
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is None
        assert not await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        assert hold_lines()[-2:] == ["RELEASE_PENDING", "RELEASE_CONFIRMED"] \
            and orders.journal_hold_state(
            ACCOUNT_ID, SYMBOL) is None
        line = orders._journal_file().read_text().splitlines()[-1].split(" ")
        assert line[-1] == orders._checksum(" ".join(line[:-1]))     # checksummed
        async with get_async_session() as s:
            [row] = (await s.execute(text(
                "SELECT username, action, symbol, fyers_shown, detail FROM order_decisions "
                "WHERE action = 'RELEASE_HOLD'"))).all()
        assert row[0] == "admin" and row[2] == SYMBOL
        assert row[3]["position_row"]["netQty"] == 0 and row[4]["state"] == "NO_STOP"

    async def test_a_journal_that_cannot_be_written_releases_nothing(
            self, world, watch, monkeypatch):
        broker, client = await self.held(monkeypatch)

        def broken(*a):
            raise OSError("disk full")
        monkeypatch.setattr(orders, "_journal_release_pending", broken)
        r = await release_api(client, confirm=PHRASE)
        assert r.status_code == 503
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is not None

    async def test_a_database_failure_releases_nothing_and_alerts(
            self, world, watch, monkeypatch):
        broker, client = await self.held(monkeypatch)
        sent = []

        async def alert(key, message):
            sent.append(message)
        monkeypatch.setattr(orders, "send_critical_alert", alert)
        from sqlalchemy.ext.asyncio import AsyncSession
        real_execute = AsyncSession.execute
        fail = [True]

        async def execute(self, statement, *a, **k):
            if fail[0] and "DELETE FROM symbol_holds" in str(statement):
                raise RuntimeError("connection lost")
            return await real_execute(self, statement, *a, **k)
        monkeypatch.setattr(AsyncSession, "execute", execute)
        r = await release_api(client, confirm=PHRASE)
        fail[0] = False
        assert r.status_code == 503 and "The hold stays" in r.json()["detail"]
        assert any("FAILED at the database" in m for m in sent)
        assert hold_lines()[-1] == "RELEASE_PENDING"
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is not None
        assert orders.journal_hold_state(ACCOUNT_ID, SYMBOL) == orders.NO_STOP
        from sqlalchemy import text

        from backend.database import get_async_session
        async with get_async_session() as s:        # and no audit row: nothing was released
            assert (await s.execute(text(
                "SELECT count(*) FROM order_decisions WHERE action = 'RELEASE_HOLD'"))).scalar() == 0

    async def test_a_hold_only_the_journal_has_can_be_released(self, world, watch, monkeypatch):
        """Its database write failed: the dashboard lists it and the admin lifts it."""
        broker, client = await opened(monkeypatch)
        orders._journal_hold(ACCOUNT_ID, SYMBOL, orders.REVERSED)      # no database row
        broker.net[SYMBOL] = 0
        broker.stop()["status"] = 1
        r = await release_api(client, "GET")
        assert r.json()["hold"]["journal_only"] is True
        from tests.test_review6 import api
        listed = (await api("GET", "/orders/unprotected", client=client)).json()["holds"]
        assert [(h["symbol"], h["journal_only"]) for h in listed] == [(SYMBOL, True)]
        assert (await release_api(client, confirm=PHRASE)).status_code == 200
        assert orders.journal_hold_state(ACCOUNT_ID, SYMBOL) is None
        assert (await api("GET", "/orders/unprotected", client=client)).json()["holds"] == []

    async def test_the_sweep_brings_a_journal_only_hold_into_the_database(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        orders._journal_hold(ACCOUNT_ID, SYMBOL, orders.REVERSED)
        broker.net[SYMBOL] = 5                  # still held at FYERS: stays
        await stop_watchdog.sweep_holds({ACCOUNT_ID: client})
        hold = await orders.get_hold(ACCOUNT_ID, SYMBOL)
        assert hold is not None and hold.state == orders.REVERSED
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)


STRAY = "NSE:STRAY-EQ"
OURS = "SA" + "ab" * 12                       # the shape of a tag this app gives its orders


def put_stop(broker, symbol, side, qty=5, trigger=50.0, tag=OURS):
    """A working stop order at FYERS that no position of ours owns."""
    data = {"symbol": symbol, "qty": qty, "side": side, "type": 3, "stopPrice": trigger}
    if tag:
        data["orderTag"] = tag
    broker.place_order(data)
    return broker.orders[-1]


@pytest.mark.database
class TestEveryWorkingStopInTheOrderBook:
    """The watchdog starts from FYERS' order book, not only from our positions."""

    async def cycle(self, client, times=1):
        for _ in range(times):
            await stop_watchdog.check_stops(ACCOUNT_ID, client, {SYMBOL: 100.0})

    async def test_a_stray_stop_of_ours_with_no_position_is_cancelled_and_held(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        own = broker.stop()
        stray = put_stop(broker, STRAY, side=-1)
        sent = len(broker.sent)
        await self.cycle(client)
        assert stray["status"] == 1                  # no filled entry in the trade book: at once
        hold = await orders.get_hold(ACCOUNT_ID, STRAY)
        assert hold is not None and hold.state == orders.NO_STOP
        assert await orders.is_blocked(ACCOUNT_ID, STRAY)
        assert any("STRAY" in a and "CANCELLED (confirmed)" in a for a in watch)
        assert len(broker.sent) == sent              # a cancel is not an order
        assert own["status"] == 6                    # the position's own stop is untouched

    async def test_a_stop_right_after_entry_with_positions_lagging_is_kept(
            self, world, watch, monkeypatch):
        """The entry filled (the trade book shows it); the positions have no row yet."""
        broker, client = await opened(monkeypatch)
        own = broker.stop()
        broker.net.pop(SYMBOL)
        await self.cycle(client, 3)
        assert own["status"] == 6
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is None

    async def test_a_stop_after_a_full_exit_is_cancelled_at_once(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        extra = put_stop(broker, SYMBOL, side=-1, qty=10, trigger=97.0)
        broker.place_order({"symbol": SYMBOL, "qty": 10, "side": -1, "type": 2, "stopPrice": 0,
                            "orderTag": "SA" + "cd" * 12})         # the position is sold
        sent = len(broker.sent)
        await self.cycle(client)
        assert extra["status"] == 1
        assert any("nothing to protect" in a and "CANCELLED (confirmed)" in a for a in watch)
        assert len(broker.sent) == sent
        assert any(line.startswith("HOLD ") and f" {SYMBOL} NO_STOP " in line
                   for line in orders._journal_file().read_text().splitlines())

    async def test_a_stop_whose_entry_never_filled_is_cancelled_at_once(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        broker.pending_market = True
        broker.place_order({"symbol": STRAY, "qty": 5, "side": 1, "type": 2, "stopPrice": 0,
                            "orderTag": "SA" + "ef" * 12})         # the entry: not filled
        stray = put_stop(broker, STRAY, side=-1)
        await self.cycle(client)
        assert stray["status"] == 1
        assert any("nothing to protect" in a for a in watch)

    async def test_an_unreadable_trade_book_keeps_the_stop_and_alerts(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        stray = put_stop(broker, STRAY, side=-1)
        broker.tradebook = lambda data=None: {"s": "error", "message": "down"}
        await self.cycle(client, 2)
        assert stray["status"] == 6 and await orders.get_hold(ACCOUNT_ID, STRAY) is None
        assert any("can't be confirmed" in a for a in watch)         # one stop of ours: kept

    async def test_a_position_carried_in_with_no_trade_today_keeps_its_stop(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        broker.net[STRAY] = 5                    # FYERS shows it held; no trade of ours today
        kept = put_stop(broker, STRAY, side=-1)
        await self.cycle(client, 2)
        assert kept["status"] == 6 and await orders.get_hold(ACCOUNT_ID, STRAY) is None

    async def test_unreadable_trade_book_still_cancels_a_stop_that_would_add(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        extra = put_stop(broker, SYMBOL, side=1, qty=10, trigger=105.0)
        broker.tradebook = lambda data=None: {"s": "error", "message": "down"}
        await self.cycle(client)
        assert extra["status"] == 1

    async def test_a_stop_that_would_add_to_a_position_is_cancelled_at_once(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        own = broker.stop()
        extra = put_stop(broker, SYMBOL, side=1, qty=10, trigger=105.0)   # a buy stop on a long
        await self.cycle(client)
        assert extra["status"] == 1 and own["status"] == 6
        # held when it was cancelled; lifted in the same cycle, as FYERS shows the position's
        # own stop covering what is held
        assert any(line.startswith("HOLD ") and f" {SYMBOL} NO_STOP " in line
                   for line in orders._journal_file().read_text().splitlines())
        assert any("would ADD to the position" in a for a in watch)

    async def test_a_wrong_side_stop_with_its_position_row_missing(
            self, world, watch, monkeypatch):
        """FYERS' positions answer leaves the symbol out: the order book still shows the
        dangerous stop, so it is cancelled and the symbol held, at once."""
        broker, client = await opened(monkeypatch)
        broker.stop()["side"] = 1
        broker.stop()["limitPrice"] = 99.5
        broker.net.pop(SYMBOL)
        sent = len(broker.sent)
        await self.cycle(client)
        assert broker.stop()["status"] == 1
        hold = await orders.get_hold(ACCOUNT_ID, SYMBOL)
        assert hold is not None and hold.held_quantity == 10       # the trade book's 10
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        for purpose in (orders.CLOSE, orders.ENTRY):
            assert (await orders.symbol_in_doubt(ACCOUNT_ID, SYMBOL, None, purpose, 5))[0]
        assert len(broker.sent) == sent

    async def test_a_manual_protective_stop_is_untouched(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        broker.stop()["status"] = 1                      # only the user's own covers it
        mine = put_stop(broker, SYMBOL, side=-1, qty=10, trigger=97.0, tag=None)
        await self.cycle(client, 3)
        assert mine["status"] == 6
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is None and watch == []

    async def test_a_manual_stray_stop_is_only_alerted(self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        stray = put_stop(broker, STRAY, side=-1, tag=None)
        adds = put_stop(broker, SYMBOL, side=1, qty=10, trigger=105.0, tag=None)
        await self.cycle(client, 3)
        assert stray["status"] == 6 and adds["status"] == 6
        assert await orders.get_hold(ACCOUNT_ID, STRAY) is None
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is None
        assert len({a for a in watch if "placed by hand" in a}) == 2   # (one per order)
        assert all("nothing was changed" in a for a in watch)

    async def test_an_unreadable_order_book_does_nothing_and_alerts(
            self, world, watch, monkeypatch):
        broker, client = await opened(monkeypatch)
        stray = put_stop(broker, STRAY, side=-1)
        broker.book_up = False
        await self.cycle(client, 2)
        assert stray["status"] == 6 and await orders.get_hold(ACCOUNT_ID, STRAY) is None
        assert any("order book can't be read" in a for a in watch)

    async def test_a_stray_needs_the_positions_to_be_readable_too(
            self, world, watch, monkeypatch):
        """No position shown is proof only if FYERS' positions are read and show none."""
        broker, client = await opened(monkeypatch)
        kept = broker.stop()                                             # a filled entry
        stray = put_stop(broker, STRAY, side=-1)                         # none
        broker.positions_up = False
        await self.cycle(client, 2)
        assert kept["status"] == 6 and stray["status"] == 6
        assert any("NOT cancelled" in a for a in watch)
