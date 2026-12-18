"""Daily loss limit, fail-closed settings, and per-account trading, end to end."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import text

from backend.api.routes import paper_trading as pt
from backend.core.trading_settings import LIVE, PAPER
from backend.database import close_engine, get_async_session
from backend.models.paper_position import PaperPosition
from backend.models.position import Position
from backend.services import loss_limit
from backend.services.trading_account import load_state, record_halt, save_settings, today_ist
from tests.market_sim import ACCOUNT_ID, SETTINGS, SimulatedDay, paper_rows, reset_db, synthetic_candles

pytestmark = pytest.mark.database

IST = timezone(timedelta(hours=5, minutes=30))
OTHER = "22222222-2222-4222-8222-222222222222"
SYMBOL = "NSE:SIM-EQ"


class Fyers:
    """Quotes only; any order call is an error."""

    def __init__(self, price):
        self.price = price

    def quotes(self, data):
        if self.price is None:
            return {"s": "error", "message": "down"}
        return {"s": "ok", "d": [{"n": s, "v": {"lp": self.price}}
                                 for s in data["symbols"].split(",")]}

    def __getattr__(self, name):
        raise AssertionError(f"FYERS.{name} called")


@pytest.fixture
async def world(monkeypatch):
    await reset_db()
    async with get_async_session() as s:
        await s.execute(text("INSERT INTO accounts (id, account_name, broker) "
                             "VALUES (:i, 'sim2', 'fyers') ON CONFLICT DO NOTHING"), {"i": OTHER})
        await s.commit()
        await save_settings(s, OTHER, PAPER, SETTINGS, "t")
    w = SimpleNamespace(alerts=[], fyers=Fyers(100.0))

    async def alert(key, message):
        w.alerts.append(message)

    manager = SimpleNamespace(_fyers_model=w.fyers)
    monkeypatch.setattr(loss_limit, "send_critical_alert", alert)
    monkeypatch.setattr(pt, "send_critical_alert", alert)
    monkeypatch.setattr(pt, "_get_fyers_client", lambda: w.fyers)
    monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: manager, OTHER: manager})
    yield w
    await reset_db()
    async with get_async_session() as s:
        await s.execute(text("DELETE FROM accounts WHERE id = :i"), {"i": OTHER})
        await s.commit()
    await close_engine()


async def add(**kw):
    """A paper position: 100 shares long from 100."""
    values = dict(owner_account_id=ACCOUNT_ID, symbol=SYMBOL, timeframe="15M", direction="LONG",
                  quantity=100, entry_price=100.0, current_price=100.0, stop_loss=80.0,
                  target_price=140.0, status="OPEN", entry_time=datetime.now(IST))
    values.update(kw)
    async with get_async_session() as s:
        s.add(PaperPosition(**values))
        await s.commit()


async def add_closed(pnl, **kw):
    await add(status="CLOSED", exit_price=100 + pnl / 100, pnl=pnl,
              exit_time=kw.pop("exit_time", datetime.now(IST)), exit_reason="STOP_LOSS", **kw)


async def state(account=ACCOUNT_ID, mode=PAPER, marks=None, day=None):
    async with get_async_session() as s:
        return await load_state(s, account, mode, marks, day)


async def rows(account=ACCOUNT_ID):
    return [r for r in await paper_rows() if r.owner_account_id == account]


class TestTodaysPnl:
    async def test_realized_plus_unrealized_after_charges(self, world):
        await add_closed(-400.0)
        await add()
        st = await state(marks={SYMBOL: 98.0})
        assert st.gross_pnl == D(-600)
        assert st.charges > 15 and st.net_pnl == st.gross_pnl - st.charges
        assert (st.open_positions, st.trades_today, st.capital_used) == (1, 2, D(10000))

    async def test_yesterday_does_not_count(self, world):
        long_ago = datetime.now(IST) - timedelta(days=1)
        await add_closed(-5000.0, exit_time=long_ago, entry_time=long_ago)
        st = await state()
        assert (st.net_pnl, st.trades_today) == (0, 0)

    async def test_the_half_sold_at_1r_is_not_a_second_trade(self, world):
        await add()
        await add(status="CLOSED", exit_reason="PARTIAL_1R", exit_price=102.0, pnl=200.0,
                  exit_time=datetime.now(IST))
        assert (await state()).trades_today == 1

    async def test_accounts_are_separate(self, world):
        await add_closed(-400.0)
        assert (await state(OTHER)).net_pnl == 0

    async def test_live_position_without_a_price_is_unknown(self, world):
        async with get_async_session() as s:
            s.add(Position(account_id=ACCOUNT_ID, symbol=SYMBOL, timeframe="15M", direction="LONG",
                           entry_price=100, quantity=1, sl_price=99, status="OPEN"))
            await s.commit()
        assert (await state(mode=LIVE)).pnl_known is False
        assert (await state(mode=LIVE, marks={SYMBOL: 101})).pnl_known is True


class TestTrigger:
    async def test_realized_plus_unrealized_reaches_it(self, world):
        """Neither half is enough alone, and it takes charges to get there."""
        await add_closed(-490.0)
        await add()
        world.fyers.price = 95.0            # -500 unrealized: -990 gross
        await loss_limit.check_loss_limits()

        st = await state()
        assert st.halted and st.gross_pnl == D(-990) and st.net_pnl <= -1000
        assert all(r.status == "CLOSED" for r in await rows())
        assert (await rows())[-1].exit_reason == "DAILY_LOSS_LIMIT"
        assert any("TRADING STOPPED FOR TODAY" in a for a in world.alerts)

    async def test_just_short_of_it_does_nothing(self, world):
        await add_closed(-400.0)
        await add()
        world.fyers.price = 95.0
        await loss_limit.check_loss_limits()
        assert (await state()).halted is False
        assert (await rows())[-1].status == "OPEN" and world.alerts == []

    async def test_realized_losses_alone(self, world):
        await add_closed(-1200.0)
        await loss_limit.check_loss_limits()
        assert (await state()).halted

    async def test_only_that_account_stops(self, world):
        await add_closed(-1200.0)
        await add(owner_account_id=OTHER)
        await loss_limit.check_loss_limits()
        assert (await state(OTHER)).halted is False
        assert (await rows(OTHER))[0].status == "OPEN"

    async def test_only_that_mode_stops(self, world):
        await add_closed(-1200.0)
        await loss_limit.check_loss_limits()
        assert (await state(mode=LIVE)).halted is False

    async def test_alerts_once_and_retries_the_close(self, world, monkeypatch):
        await add_closed(-1200.0)
        await add()
        real = pt.close_paper_positions
        monkeypatch.setattr(pt, "close_paper_positions", AsyncMock(return_value=(0, 1)))
        await loss_limit.check_loss_limits()
        assert (await rows())[-1].status == "OPEN"
        monkeypatch.setattr(pt, "close_paper_positions", real)
        await loss_limit.check_loss_limits()
        assert (await rows())[-1].status == "CLOSED"
        assert len(world.alerts) == 1

    async def test_live_positions_close_through_their_own_account(self, world, monkeypatch):
        async with get_async_session() as s:
            await save_settings(s, ACCOUNT_ID, LIVE, SETTINGS, "t")
            s.add(Position(account_id=ACCOUNT_ID, symbol=SYMBOL, timeframe="15M", direction="LONG",
                           entry_price=100, quantity=100, sl_price=80, status="OPEN"))
            await s.commit()
        close = AsyncMock(return_value=True)
        monkeypatch.setattr(pt, "_close_live_position", close)
        world.fyers.price = 89.0
        await loss_limit.check_loss_limits()
        (_, position, reason, *_), _ = close.call_args
        assert (str(position.account_id), reason) == (ACCOUNT_ID, "DAILY_LOSS_LIMIT")

    async def test_missing_settings_with_open_positions_alerts(self, world):
        async with get_async_session() as s:
            await s.execute(text("DELETE FROM trading_settings"))
            await s.commit()
        await add()
        await loss_limit.check_loss_limits()
        assert any("NOT being enforced" in a for a in world.alerts)
        assert (await rows())[0].status == "OPEN"


class TestNextDay:
    async def test_resets(self, world):
        async with get_async_session() as s:
            assert await record_halt(s, ACCOUNT_ID, PAPER, D(-1001), D(1000)) is True
            assert await record_halt(s, ACCOUNT_ID, PAPER, D(-1002), D(1000)) is False
        assert (await state()).halted is True
        assert (await state(day=today_ist() + timedelta(days=1))).halted is False

    async def test_raising_the_limit_does_not_restart_today(self, world):
        async with get_async_session() as s:
            await record_halt(s, ACCOUNT_ID, PAPER, D(-1001), D(1000))
            await save_settings(s, ACCOUNT_ID, PAPER, {**SETTINGS, "daily_loss_limit": 9000}, "t")
        assert (await state()).halted is True


# --- Through the real scan --------------------------------------------------


@pytest.fixture
def sim(world, monkeypatch):
    from backend.services.stock_universe import EXPANDED_UNIVERSE
    day = SimulatedDay({s: synthetic_candles(s, 1) for s in EXPANDED_UNIVERSE[:20]})
    day.install(monkeypatch)
    from backend.core.dimension_integration_engine import DimensionIntegrationEngine
    monkeypatch.setattr(DimensionIntegrationEngine, "integrate",
                        lambda self, **kw: SimpleNamespace(final_score=90))
    return day


def use_accounts(monkeypatch, sim, *ids):
    manager = SimpleNamespace(_fyers_model=sim.fyers)
    monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: dict.fromkeys(ids, manager))


class TestScan:
    async def test_baseline_trades(self, sim):
        assert (await sim.scan_at(11, 0))["trades_opened"] > 0

    async def test_stopped_account_opens_nothing(self, sim):
        async with get_async_session() as s:
            await record_halt(s, ACCOUNT_ID, PAPER, D(-1001), D(1000))
        result = await sim.scan_at(11, 0)
        assert result["trades_opened"] == 0 and result["trade_skips"]["halted"] > 0

    async def test_trade_that_could_breach_is_skipped(self, sim):
        await add_closed(-960.0)
        result = await sim.scan_at(11, 0)
        assert result["trades_opened"] == 0
        assert result["trade_skips"]["loss_limit"] > 0
        assert any("daily loss limit" in r for r in result["skipped_reasons"])

    async def test_charge_filter_reasons_are_reported(self, sim):
        await reset_db({**SETTINGS, "min_net_profit": 5000})
        result = await sim.scan_at(11, 0)
        assert result["trades_opened"] == 0
        assert result["trade_skips"]["net_profit"] > 0
        assert result["funnel"]["after_limits"] > result["funnel"]["after_charge_filter"]
        assert any("SKIPPED: net profit ₹" in r for r in result["skipped_reasons"])

    async def test_missing_settings_open_nothing_but_manage_positions(self, sim, world):
        await reset_db(settings=None)
        symbol = sim.symbols[0]
        sim.now = sim.now.replace(hour=11)
        ltp = sim.fyers.quotes({"symbols": symbol})["d"][0]["v"]["lp"]
        await add(symbol=symbol, entry_price=ltp * 1.02, stop_loss=ltp * 1.01, quantity=1,
                  target_price=ltp * 1.04)
        result = await sim.scan_at(11, 0)
        assert result["trades_opened"] == 0
        assert any("No new trades" in a for a in world.alerts)
        [row] = await rows()
        assert (row.status, row.exit_reason) == ("CLOSED", "STOP_LOSS")

    async def test_invalid_stored_settings_open_nothing(self, sim, world, monkeypatch):
        async def bad(*a):
            return {**SETTINGS, "total_capital": "NaN"}
        monkeypatch.setattr("backend.services.trading_account._settings_row", bad)
        assert (await sim.scan_at(11, 0))["trades_opened"] == 0
        assert world.alerts

    async def test_paper_mode_does_not_use_the_live_profile(self, sim, world):
        await reset_db(settings=None)
        async with get_async_session() as s:
            await save_settings(s, ACCOUNT_ID, LIVE, SETTINGS, "t")
        assert (await sim.scan_at(11, 0))["trades_opened"] == 0

    async def test_each_account_trades_by_its_own_settings(self, sim, monkeypatch):
        async with get_async_session() as s:
            await save_settings(s, OTHER, PAPER, {
                **SETTINGS, "max_open_positions": 1, "max_capital_per_trade": 4000}, "t")
        use_accounts(monkeypatch, sim, ACCOUNT_ID, OTHER)
        await sim.scan_at(11, 0)
        mine, theirs = await rows(ACCOUNT_ID), await rows(OTHER)
        assert 1 < len(mine) <= 3 and len(theirs) == 1
        assert all(r.entry_price * r.quantity <= 4000 for r in theirs)

    async def test_one_account_without_settings_does_not_stop_the_other(self, sim, monkeypatch):
        async with get_async_session() as s:
            await s.execute(text("DELETE FROM trading_settings WHERE account_id = :i"), {"i": OTHER})
            await s.commit()
        use_accounts(monkeypatch, sim, ACCOUNT_ID, OTHER)
        await sim.scan_at(11, 0)
        assert await rows(ACCOUNT_ID) and not await rows(OTHER)

    async def test_limits_hold_all_day(self, sim):
        await sim.run()
        entries = [r for r in await rows() if r.exit_reason != "PARTIAL_1R"]
        assert 0 < len(entries) <= SETTINGS["max_trades_per_day"]

    async def test_changing_settings_leaves_open_positions_alone(self, sim):
        await sim.scan_at(11, 0)
        keep = {r.id: (r.quantity, r.entry_price, r.stop_loss, r.target_price) for r in await rows()}
        assert keep
        async with get_async_session() as s:
            await save_settings(s, ACCOUNT_ID, PAPER, {
                **SETTINGS, "total_capital": 4000, "max_capital_per_trade": 3000,
                "max_risk_per_trade": 50, "max_open_positions": 1, "confidence_threshold": 99}, "t")
        # Same prices, new settings: nothing about the open trades moves.
        result = await sim.scan_at(11, 0)
        assert result["trades_opened"] == 0
        now = {r.id: (r.quantity, r.entry_price, r.stop_loss, r.target_price)
               for r in await rows() if r.status == "OPEN"}
        assert now == keep

    async def test_exits_at_the_target_fixed_at_entry(self, sim):
        """R came from the moving stop: after it moved to breakeven, a '2R'
        exit fired at 0.6%, well short of the target the trade was judged on."""
        symbol = sim.symbols[0]
        sim.now = sim.now.replace(hour=11)
        ltp = sim.fyers.quotes({"symbols": symbol})["d"][0]["v"]["lp"]
        # 1.5% up; stop already at breakeven; target is 4% (R = 2%).
        entry = ltp / 1.015
        await add(symbol=symbol, entry_price=entry, stop_loss=entry, target_price=entry * 1.04,
                  quantity=1)
        await sim.scan_at(15, 0)     # past the entry cutoff: manages positions only
        [row] = await rows()
        assert row.exit_reason != "TARGET_2R"


class TestDashboard:
    async def _today(self):
        from httpx import ASGITransport, AsyncClient
        from backend.api.auth import create_access_token
        from backend.main import app
        async with get_async_session() as s:
            await s.execute(text("UPDATE accounts SET is_active = TRUE"))
            await s.commit()
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as ac:
            r = await ac.get("/api/v1/trading-settings/today", headers={
                "Authorization": f"Bearer {create_access_token({'sub': 'admin'})}"})
        assert r.status_code == 200
        return {a["account_id"]: a for a in r.json()["accounts"]}

    async def test_today(self, world):
        await add_closed(-400.0)
        a = (await self._today())[ACCOUNT_ID]
        assert a["net_pnl"] == pytest.approx(-400 - a["charges"])
        assert a["loss_limit_used"] == -a["net_pnl"] and a["loss_limit"] == 1000
        assert (a["trades_today"], a["max_trades"], a["halted"]) == (1, 10, False)

    async def test_stopped(self, world):
        await add_closed(-1200.0)
        await loss_limit.check_loss_limits()
        today = await self._today()
        assert today[ACCOUNT_ID]["halted"] is True and today[OTHER]["halted"] is False

    async def test_every_closed_trade_stores_net_pnl(self, world):
        await add()
        await pt.close_paper_positions("TEST")
        [row] = await rows()
        assert row.charges > 0 and row.net_pnl == pytest.approx(row.pnl - row.charges)

    async def test_system_status_pnl_is_net_and_for_the_indian_day(self, world):
        """It was gross, and counted from midnight UTC (05:30 IST)."""
        from backend.api.routes.system import get_system_status
        midnight = datetime.now(IST).replace(hour=0, minute=0, second=0, microsecond=0)
        async with get_async_session() as s:
            for closed in (midnight + timedelta(seconds=1), midnight - timedelta(seconds=1)):
                s.add(Position(
                    account_id=ACCOUNT_ID, symbol=SYMBOL, timeframe="15M", direction="LONG",
                    entry_price=100, exit_price=104, quantity=100, sl_price=99, status="CLOSED",
                    pnl=400, closed_at=closed))
            await s.commit()
            status = await get_system_status("admin", s)
        assert status["daily_pnl"] == 389.14   # 400 less 10.86 charges; today's only


async def test_account_config_override_can_be_read_back(world):
    """Reading any saved override failed against a real database."""
    from backend.services.config_resolver import ConfigResolver
    async with get_async_session() as s:
        await s.execute(text(
            "INSERT INTO account_config (account_id, parameter_name, parameter_value, data_type) "
            "VALUES (:i, 'trailing_sl_lock_pct', '55', 'float')"), {"i": ACCOUNT_ID})
        [param] = [p for p in await ConfigResolver().get_all_effective_config(ACCOUNT_ID, s)
                   if p["source"] == "account_override"]
    assert (param["parameter_name"], param["effective_value"]) == ("trailing_sl_lock_pct", "55")
