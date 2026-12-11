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

pytestmark = pytest.mark.database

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
                  quantity=10, entry_price=100.0, current_price=100.0, stop_loss=98.0,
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
            await s.execute(text("INSERT INTO quote_outages VALUES (:a, :m, :t)"),
                            {"a": ACCOUNT_ID, "m": mode, "t": world.now - timedelta(days=1)})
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

    async def test_one_missing_price_is_enough(self, world):
        """Codex: the position without a price may be the one that is losing."""
        await open_live(world)
        await open_live(world, symbol="NSE:DARK-EQ")
        real = world.broker.quotes
        world.broker.quotes = lambda data: {"s": "ok", "d": [
            q for q in real(data)["d"] if q["n"] != "NSE:DARK-EQ"]}
        await monitor(world)
        assert (await state(LIVE)).pnl_known is False
        await monitor(world, after=LIMIT)
        assert world.broker.net == {SYMBOL: 0, "NSE:DARK-EQ": 0}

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
        world.broker._accept = (lambda real: lambda data: {**real(data)})(world.broker._accept)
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
