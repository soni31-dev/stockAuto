"""What happens to trading when live prices stop arriving."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import text

from backend.api.routes import paper_trading as pt
from backend.core import trading_orchestrator as to
from backend.core.trading_settings import LIVE, PAPER
from backend.database import close_engine, get_async_session
from backend.models.account import Account  # noqa: F401  (positions refer to it)
from backend.models.paper_position import PaperPosition
from backend.models.position import Position
from backend.services import critical_alert, loss_limit, order_recovery, orders
from backend.services.trading_account import load_state, save_settings
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID, SETTINGS, SimulatedDay, reset_db, synthetic_candles

pytestmark = [pytest.mark.database, pytest.mark.usefixtures("holdings_are_ours")]

IST = timezone(timedelta(hours=5, minutes=30))
SYMBOL = "NSE:SIM-EQ"
LIMIT = 120


@pytest.fixture
async def world(monkeypatch):
    """One account, quotes working, and a clock the test moves."""
    await reset_db()
    w = SimpleNamespace(alerts=[], broker=FakeBroker(), now=datetime.now(IST))
    w.client = client_for(w.broker)

    async def alert(key, message):
        w.alerts.append(message)

    for module in (loss_limit, pt, orders, order_recovery, critical_alert):
        monkeypatch.setattr(module, "send_critical_alert", alert)
    monkeypatch.setattr(loss_limit, "_now", lambda: w.now)
    monkeypatch.setattr(pt, "_CLOSE_FILL_POLL_SECONDS", 0)
    monkeypatch.setattr(pt, "_get_fyers_client", lambda: w.client._fyers_model)
    monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: w.client})
    async with get_async_session() as s:
        await save_settings(s, ACCOUNT_ID, LIVE, SETTINGS, "t")
    yield w
    await reset_db()
    await close_engine()


async def monitor(w, after=0):
    """Run the 20-second check, ``after`` seconds later."""
    w.now += timedelta(seconds=after)
    await loss_limit.check_loss_limits()


async def open_paper(**kw):
    values = dict(owner_account_id=ACCOUNT_ID, symbol=SYMBOL, timeframe="15M", direction="LONG",
                  quantity=10, entry_price=100.0, current_price=100.0, stop_loss=98.0, pnl=0.0,
                  target_price=104.0, status="OPEN", entry_time=datetime.now(IST))
    async with get_async_session() as s:
        s.add(PaperPosition(**{**values, **kw}))
        await s.commit()


async def open_live(w, symbol=SYMBOL, net=10):
    """A live position with its stop-loss at the broker."""
    w.broker.net[symbol] = net
    stop = w.broker._accept({"symbol": symbol, "qty": 10, "side": -1, "type": 3, "stopPrice": 98,
                             "orderTag": "sl"})
    async with get_async_session() as s:
        s.add(Position(account_id=ACCOUNT_ID, symbol=symbol, timeframe="15M", direction="LONG",
                       entry_price=100, quantity=10, sl_price=98, status="OPEN",
                       sl_order_id=stop["id"], opened_at=datetime.now(IST)))
        await s.commit()


async def rows(model):
    from sqlalchemy import select
    async with get_async_session() as s:
        return list((await s.execute(select(model).order_by(model.id))).scalars())


async def state(mode):
    async with get_async_session() as s:
        return await load_state(s, ACCOUNT_ID, mode)


async def today():
    from httpx import ASGITransport, AsyncClient
    from backend.api.auth import create_access_token
    from backend.main import app
    from backend.services.account_auth_manager import get_account_auth_manager
    async with get_async_session() as s:
        await s.execute(text("UPDATE accounts SET is_active = TRUE"))
        await s.commit()
    get_account_auth_manager()
    headers = {"Authorization": f"Bearer {create_access_token({'sub': 'admin'})}"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as ac:
        today = (await ac.get("/api/v1/trading-settings/today", headers=headers)).json()
        papers = (await ac.get("/api/v1/paper-trading/positions?status=OPEN", headers=headers)).json()
    return next(a for a in today["accounts"] if a["account_id"] == ACCOUNT_ID), papers


@pytest.mark.parametrize("mode", [PAPER, LIVE])
class TestOutage:
    async def _open(self, w, mode):
        await (open_live(w) if mode == LIVE else open_paper())

    async def _status(self, mode):
        [row] = await rows(Position if mode == LIVE else PaperPosition)
        return row.status

    async def test_brief_outage_recovers_without_square_off(self, world, mode):
        await self._open(world, mode)
        world.broker.price = None
        await monitor(world)
        await monitor(world, after=LIMIT - 1)
        assert await self._status(mode) == "OPEN"
        world.broker.price = 101.0
        await monitor(world, after=20)
        assert await self._status(mode) == "OPEN" and not (await state(mode)).halted

        # The clock starts again: a second brief one isn't added to the first.
        world.broker.price = None
        await monitor(world, after=20)
        await monitor(world, after=LIMIT - 1)
        assert await self._status(mode) == "OPEN"

    async def test_long_outage_squares_off_and_stops_for_the_day(self, world, mode):
        await self._open(world, mode)
        world.broker.price = None
        await monitor(world)
        await monitor(world, after=LIMIT)
        assert await self._status(mode) == "CLOSED"
        st = await state(mode)
        assert st.halted and st.halt_reason == "QUOTE_OUTAGE"
        assert any("TRADING STOPPED FOR TODAY" in a for a in world.alerts)

        world.broker.price = 101.0              # still stopped when they return
        await monitor(world, after=20)
        assert (await state(mode)).halted

    async def test_outage_spanning_a_restart(self, world, mode):
        await self._open(world, mode)
        world.broker.price = None
        await monitor(world)
        await close_engine()                    # a new process: no memory of it
        loss_limit._marks.clear()
        await monitor(world, after=LIMIT + 5)
        assert await self._status(mode) == "CLOSED" and (await state(mode)).halted

    async def test_starting_up_in_an_outage_waits_the_full_time(self, world, mode):
        await self._open(world, mode)
        world.broker.price = None
        await monitor(world)
        assert await self._status(mode) == "OPEN"
        await monitor(world, after=LIMIT - 1)
        assert await self._status(mode) == "OPEN"
        await monitor(world, after=1)
        assert await self._status(mode) == "CLOSED"

    async def test_yesterdays_outage_is_not_counted(self, world, mode):
        await self._open(world, mode)
        async with get_async_session() as s:
            await s.execute(text("INSERT INTO quote_outages VALUES (:a, :m, :s, :t)"), [
                {"a": ACCOUNT_ID, "m": mode, "s": what, "t": world.now - timedelta(days=1)}
                for what in (SYMBOL, "*")])
            await s.commit()
        world.broker.price = None
        await monitor(world)
        assert await self._status(mode) == "OPEN"

    async def test_time_limit_is_configurable(self, world, mode, monkeypatch):
        from backend.core.config import get_settings
        monkeypatch.setattr(get_settings(), "quote_outage_squareoff_seconds", 30)
        await self._open(world, mode)
        world.broker.price = None
        await monitor(world)
        await monitor(world, after=30)
        assert await self._status(mode) == "CLOSED"

    async def test_nothing_open_nothing_to_do(self, world, mode):
        world.broker.price = None
        await monitor(world)
        await monitor(world, after=LIMIT * 10)
        assert not (await state(mode)).halted

    async def test_account_not_connected_counts_as_no_prices(self, world, mode, monkeypatch):
        await self._open(world, mode)
        monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {})
        await monitor(world)
        await monitor(world, after=LIMIT)
        assert (await state(mode)).halted
        # Never through anyone else's account, so a live one can't be closed yet.
        assert await self._status(mode) == ("OPEN" if mode == LIVE else "CLOSED")


class TestLiveBroker:
    async def test_stop_losses_stay_until_the_square_off(self, world):
        await open_live(world)
        world.broker.price = None
        await monitor(world)
        await monitor(world, after=LIMIT - 1)
        assert len(world.broker.working_stops) == 1 and world.broker.sent == []

    async def test_closes_the_residual_quantity_only(self, world):
        await open_live(world, net=4)           # 6 of 10 are gone at the broker
        world.broker.price = None
        await monitor(world)
        await monitor(world, after=LIMIT)
        assert [o["qty"] for o in world.broker.sent] == [4]
        assert world.broker.net == {SYMBOL: 0} and world.broker.working_stops == []

    async def test_known_losses_still_trigger_the_loss_limit_at_once(self, world):
        await open_live(world, symbol="NSE:DARK-EQ")
        await open_live(world)
        async with get_async_session() as s:
            await s.execute(text("UPDATE positions SET quantity = 1000 WHERE symbol = :s"), {"s": SYMBOL})
            await s.commit()
        world.broker.price = 98.5               # -1,500 on the one with a price
        real = world.broker.quotes
        world.broker.quotes = lambda data: {"s": "ok", "d": [
            q for q in real(data)["d"] if q["n"] != "NSE:DARK-EQ"]}
        await monitor(world)
        assert (await state(LIVE)).halt_reason == "DAILY_LOSS_LIMIT"

    async def test_broker_down_too_keeps_the_stop_and_retries(self, world):
        await open_live(world)
        world.broker.price, world.broker.positions_up = None, False
        await monitor(world)
        await monitor(world, after=LIMIT)
        assert world.broker.sent == [] and len(world.broker.working_stops) == 1
        assert any("still OPEN" in a for a in world.alerts)
        world.broker.positions_up = True
        await monitor(world, after=20)
        assert world.broker.net == {SYMBOL: 0}

    async def test_exit_price_comes_from_the_fill(self, world):
        await open_live(world)
        world.broker.price = None
        await monitor(world)
        await monitor(world, after=LIMIT)
        [p] = await rows(Position)
        assert float(p.exit_price) == 100.0     # what the fake broker filled at

    async def test_no_fill_price_means_unknown_not_invented(self, world):
        await open_live(world, net=0)           # already closed by hand
        world.broker.price = None
        async with get_async_session() as s:
            await s.execute(text("UPDATE positions SET sl_order_id = NULL"))
            await s.commit()
        await monitor(world)
        await monitor(world, after=LIMIT)
        [p] = await rows(Position)
        assert p.status == "CLOSED" and p.exit_price is None and p.pnl is None
        assert any("P&L is unknown" in a for a in world.alerts)


DARK = "NSE:DARK-EQ"


def hide(w, *symbols):
    """These have no price; everything else does."""
    if not hasattr(w, "quotes"):
        w.quotes = w.broker.quotes
    w.broker.quotes = lambda data: {"s": "ok", "d": [
        q for q in w.quotes(data)["d"] if q["n"] not in symbols]}


@pytest.mark.parametrize("mode", [PAPER, LIVE])
class TestOneStockWithoutAPrice:
    @pytest.fixture
    async def two(self, world, mode):
        for symbol in (SYMBOL, DARK):
            await (open_live(world, symbol=symbol) if mode == LIVE else open_paper(symbol=symbol))
        world.mode = mode
        return world

    async def _status(self, w):
        return {r.symbol: (r.status, r.exit_reason)
                for r in await rows(Position if w.mode == LIVE else PaperPosition)}

    async def test_closes_only_that_one(self, two):
        hide(two, DARK)
        await monitor(two)
        await monitor(two, after=LIMIT - 1)
        assert {st for st, _ in (await self._status(two)).values()} == {"OPEN"}
        await monitor(two, after=1)
        status = await self._status(two)
        assert status[SYMBOL][0] == "OPEN" and status[DARK][0] == "CLOSED"
        assert status[DARK][1].startswith("NO_PRICE")
        assert not (await state(two.mode)).halted
        assert any("No more trades in it today" in a and "is closed" in a for a in two.alerts)
        if two.mode == LIVE:
            assert two.broker.net == {SYMBOL: 10, DARK: 0}
            assert [o["symbol"] for o in two.broker.working_stops] == [SYMBOL]

    async def test_a_brief_gap_closes_nothing(self, two):
        hide(two, DARK)
        await monitor(two)
        await monitor(two, after=LIMIT - 1)
        hide(two)
        await monitor(two, after=20)
        hide(two, DARK)
        await monitor(two, after=20)            # the clock starts again
        await monitor(two, after=LIMIT - 1)
        assert {st for st, _ in (await self._status(two)).values()} == {"OPEN"}

    async def test_across_a_restart(self, two):
        hide(two, DARK)
        await monitor(two)
        await close_engine()
        loss_limit._marks.clear()
        await monitor(two, after=LIMIT)
        status = await self._status(two)
        assert status[SYMBOL][0] == "OPEN" and status[DARK][0] == "CLOSED"

    async def test_pnl_is_known_again_once_it_is_closed(self, two):
        hide(two, DARK)
        await monitor(two)
        async with get_async_session() as s:
            marks = await loss_limit.live_prices(s, ACCOUNT_ID, two.mode, two.client, [SYMBOL, DARK])
            assert DARK not in marks and SYMBOL in marks
            assert (await load_state(s, ACCOUNT_ID, two.mode, marks)).pnl_known is False
        await monitor(two, after=LIMIT)
        async with get_async_session() as s:
            assert (await load_state(s, ACCOUNT_ID, two.mode, {SYMBOL: 101})).pnl_known is True

    async def test_one_stock_dark_then_the_whole_feed(self, two):
        hide(two, DARK)
        await monitor(two)
        await monitor(two, after=100)
        two.broker.quotes = lambda data: {"s": "error"}
        await monitor(two, after=10)            # the feed's own clock starts now
        await monitor(two, after=LIMIT - 1)
        assert (await self._status(two))[SYMBOL][0] == "OPEN"
        await monitor(two, after=1)
        assert (await self._status(two))[SYMBOL][0] == "CLOSED"
        assert (await state(two.mode)).halt_reason == "QUOTE_OUTAGE"


class TestSuspendedStock:
    async def _suspend(self, w):
        await open_live(w)
        await open_live(w, symbol=DARK)
        hide(w, DARK)
        real = w.broker.place_order

        def refuses_closes(data):
            if data["symbol"] == DARK and data["type"] == 2:
                w.broker.sent.append(data)
                return {"s": "error", "code": -99, "message": "RED:security is suspended"}
            return real(data)
        w.broker.place_order = refuses_closes
        await monitor(w)
        await monitor(w, after=LIMIT)

    async def test_keeps_its_stop_loss_and_alerts(self, world):
        await self._suspend(world)
        for _ in range(10):
            await monitor(world, after=20)
        assert world.broker.net == {SYMBOL: 10, DARK: 10}
        assert sorted(o["symbol"] for o in world.broker.working_stops) == [DARK, SYMBOL]
        assert any("could NOT be closed (is it suspended?)" in a for a in world.alerts)
        # It doesn't go on cancelling and replacing that stop all day.
        tries = [o for o in world.broker.sent if o["symbol"] == DARK and o["type"] == 2]
        assert len(tries) == loss_limit.MAX_CLOSE_ATTEMPTS
        assert not (await state(LIVE)).halted

    async def test_the_rest_goes_on_trading_with_it_counted_at_its_stop(self, world):
        await self._suspend(world)
        async with get_async_session() as s:
            st = await load_state(s, ACCOUNT_ID, LIVE, {SYMBOL: 100})
        assert (st.pnl_known, st.pnl_assumed) == (False, True)
        assert st.gross_pnl == -20              # 10 shares, stop 2 below the entry
        from tests.test_trade_gate import plan
        from backend.core.trade_gate import TradePlan
        assert isinstance(plan(state=st, stop=98), TradePlan)

    async def test_one_that_is_merely_dark_still_blocks(self, world):
        await open_live(world)
        async with get_async_session() as s:
            st = await load_state(s, ACCOUNT_ID, LIVE, {})
        assert (st.pnl_known, st.pnl_assumed) == (False, False)

    async def test_square_off_tries_again(self, world):
        await self._suspend(world)
        world.broker.place_order = FakeBroker.place_order.__get__(world.broker)
        await pt._execute_auto_squareoff()
        assert world.broker.net == {SYMBOL: 0, DARK: 0}


class TestFeedOrStock:
    """What share of the watchlist is missing decides which rule applies."""

    @pytest.fixture
    async def ten(self, world, monkeypatch):
        world.watch = [f"NSE:W{i}-EQ" for i in range(9)]

        async def watchlist(session):
            return [SYMBOL, *world.watch]
        monkeypatch.setattr(loss_limit, "watchlist", watchlist)
        await open_live(world)
        return world

    @pytest.mark.parametrize("missing,everything", [(1, False), (4, False), (5, True), (10, True)])
    async def test_default_is_half(self, ten, missing, everything):
        hide(ten, SYMBOL, *ten.watch[:missing - 1])
        await monitor(ten)
        await monitor(ten, after=LIMIT)
        assert (await state(LIVE)).halted is everything
        assert ten.broker.net == {SYMBOL: 0}

    async def test_configurable(self, ten, monkeypatch):
        from backend.core.config import get_settings
        monkeypatch.setattr(get_settings(), "quote_outage_feed_fraction", 0.2)
        hide(ten, SYMBOL, ten.watch[0])
        await monitor(ten)
        await monitor(ten, after=LIMIT)
        assert (await state(LIVE)).halted

    async def test_watchlist_comes_from_todays_selection(self, world):
        async with get_async_session() as s:
            full = await loss_limit.watchlist(s)
            await s.execute(text("INSERT INTO daily_watchlist (selection_date, symbol, rank) "
                                 "VALUES (:d, 'NSE:PICK-EQ', 1)"), {"d": world.now.date()})
            picked = await loss_limit.watchlist(s)
            await s.rollback()
        assert len(full) > 50 and picked == ["NSE:PICK-EQ"]

    async def test_our_own_request_budget_is_not_mistaken_for_an_outage(self, ten):
        from backend.services.fyers_rate_limiter import get_limiter
        limiter = get_limiter(ten.client._app_id)
        while limiter.try_acquire() == 0.0:
            pass                                # all 40 a minute are spent
        await monitor(ten)
        assert (await state(LIVE)).halt_reason is None
        async with get_async_session() as s:
            assert (await s.execute(text("SELECT count(*) FROM quote_outages"))).scalar() == 0

    async def test_no_extra_requests_while_prices_are_fine(self, ten):
        asked = []
        real = ten.broker.quotes
        ten.broker.quotes = lambda data: (asked.append(data["symbols"]), real(data))[1]
        await monitor(ten)
        assert asked == [SYMBOL]


class TestSquareOffAt1520:
    async def test_outage_does_not_stop_it(self, world):
        await open_live(world)
        await open_paper()
        world.broker.price = None
        await monitor(world)
        await pt._execute_auto_squareoff()
        assert [o["qty"] for o in world.broker.sent] == [10] and world.broker.net == {SYMBOL: 0}
        [paper] = await rows(PaperPosition)
        assert (paper.status, paper.exit_reason) == ("CLOSED", "AUTO_SQUAREOFF|ESTIMATED_PRICE")

        # The outage timer running out afterwards sends nothing more.
        await monitor(world, after=LIMIT)
        await pt._execute_auto_squareoff()
        assert len(world.broker.sent) == 1 and not (await state(LIVE)).halted

    async def test_both_at_once_sell_once(self, world):
        import asyncio
        await open_live(world)
        world.broker.price = None
        await monitor(world)
        world.now += timedelta(seconds=LIMIT)
        await asyncio.gather(pt._execute_auto_squareoff(), loss_limit.check_loss_limits())
        assert len(world.broker.sent) == 1 and world.broker.net == {SYMBOL: 0}

    @pytest.mark.parametrize("hour,minute,second,retries", [
        (15, 20, 0, False), (15, 20, 20, True), (15, 29, 40, True), (11, 0, 0, False),
        (15, 31, 0, False)])
    async def test_keeps_trying_until_the_market_closes(
            self, monkeypatch, hour, minute, second, retries):
        """Everything at FYERS was down at 15:20, so nothing got closed."""
        class Frozen(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2026, 12, 10, hour, minute, second, tzinfo=IST)
        monkeypatch.setattr(to, "datetime", Frozen)
        from backend.core.kill_switch import KillSwitchManager
        from backend.core.risk_manager import RiskManager
        orch = to.TradingOrchestrator(KillSwitchManager(), RiskManager())
        square_off = AsyncMock()
        orch.set_auto_square_off(square_off)
        orch.set_run_loss_monitor(AsyncMock())
        await orch.run_loss_monitor()
        assert square_off.called is retries


class TestNewTrades:
    @pytest.fixture
    def sim(self, world, monkeypatch):
        from backend.core.dimension_integration_engine import DimensionIntegrationEngine
        from backend.services.stock_universe import EXPANDED_UNIVERSE
        day = SimulatedDay({s: synthetic_candles(s, 1) for s in EXPANDED_UNIVERSE[:20]})
        day.install(monkeypatch)
        monkeypatch.setattr(DimensionIntegrationEngine, "integrate",
                            lambda self, **kw: SimpleNamespace(final_score=90))
        return day

    async def test_baseline(self, sim):
        assert (await sim.scan_at(11, 0))["trades_opened"] > 0

    async def test_blocked_at_once_even_with_nothing_open(self, sim):
        sim.fyers.quotes = lambda data: {"s": "error", "message": "down"}
        result = await sim.scan_at(11, 0)
        assert result["trades_opened"] == 0 and result["trade_skips"]["quotes_down"] > 0

    async def test_blocked_while_the_outage_lasts(self, sim, world):
        """Known to be down: prices from seconds ago don't count."""
        await open_paper()
        quotes = sim.fyers.quotes
        sim.fyers.quotes = lambda data: {"s": "error", "message": "down"}
        await monitor(world)
        sim.fyers.quotes = quotes
        assert (await sim.scan_at(11, 0))["trades_opened"] == 0

    async def test_a_stock_stopped_for_the_day_is_not_traded_again(self, sim, world):
        from backend.services.trading_account import halt_symbol
        async with get_async_session() as s:
            for symbol in sim.symbols:
                await halt_symbol(s, ACCOUNT_ID, PAPER, symbol, "NO_PRICE")
        result = await sim.scan_at(11, 0)
        assert result["trades_opened"] == 0 and result["trade_skips"]["symbol_halted"] > 0

    async def test_tomorrow_it_is_traded_again(self, sim):
        async with get_async_session() as s:
            for symbol in sim.symbols:
                await s.execute(text("INSERT INTO symbol_halts VALUES (:a, 'PAPER', :s, :d, 'X')"), {
                    "a": ACCOUNT_ID, "s": symbol, "d": datetime.now(IST).date() - timedelta(days=1)})
            await s.commit()
        assert (await sim.scan_at(11, 0))["trades_opened"] > 0

    async def test_no_price_counts_while_the_feed_is_down(self, world):
        await open_live(world)
        world.broker.price = None
        await monitor(world)
        world.broker.price = 100.0              # back, but not yet confirmed by the monitor
        async with get_async_session() as s:
            assert await loss_limit.live_prices(
                s, ACCOUNT_ID, LIVE, world.client, ["NSE:OTHER-EQ"]) == {}

    async def test_open_again_after_recovery(self, sim, world):
        symbol = sim.symbols[0]
        price = sim.fyers.quotes({"symbols": symbol})["d"][0]["v"]["lp"]
        await open_paper(symbol=symbol, quantity=1, entry_price=price, stop_loss=price * 0.5,
                         target_price=price * 2)
        quotes = sim.fyers.quotes
        sim.fyers.quotes = lambda data: {"s": "error", "message": "down"}
        await monitor(world)
        sim.fyers.quotes = quotes
        await monitor(world, after=20)
        assert (await sim.scan_at(11, 0))["trades_opened"] > 0


class TestDashboard:
    async def test_pnl_is_unknown_not_stale(self, world):
        await open_paper(current_price=150.0, pnl=500.0)
        await monitor(world)                    # prices are fine
        world.broker.price = None
        await monitor(world, after=20)
        account, papers = await today()
        assert account["pnl_known"] is False
        assert all(account[k] is None for k in ("net_pnl", "gross_pnl", "charges", "loss_limit_used"))
        assert papers["quotes_down"] is True
        [p] = papers["positions"]
        assert all(p[k] is None for k in ("pnl", "pnl_percent", "gross_pnl", "current_price"))

    async def test_one_stock_only(self, world):
        await open_paper()
        await open_paper(symbol=DARK)
        hide(world, DARK)
        await monitor(world)
        account, papers = await today()
        assert account["pnl_known"] is False and account["without_price"] == [DARK]
        assert {p["symbol"]: p["pnl"] is None for p in papers["positions"]} == {
            SYMBOL: False, DARK: True}
        await monitor(world, after=LIMIT)
        account, _ = await today()
        assert account["stopped_symbols"] == [DARK] and account["pnl_known"] is True

    async def test_stored_price_is_never_used_as_if_fresh(self, world):
        await open_paper(current_price=150.0)
        st = await state(PAPER)                 # no live price given
        assert st.pnl_known is False and st.gross_pnl == 0

    async def test_closed_trades_are_still_known(self, world):
        await open_paper(status="CLOSED", exit_price=104.0, pnl=40.0, exit_time=datetime.now(IST),
                         current_price=104.0)
        world.broker.price = None
        st = await state(PAPER)
        assert st.pnl_known and st.gross_pnl == D(40)

    async def test_halt_reason_is_shown(self, world):
        await open_paper()
        world.broker.price = None
        await monitor(world)
        await monitor(world, after=LIMIT)
        account, _ = await today()
        assert account["halted"] and account["halt_reason"] == "live prices were unavailable"
