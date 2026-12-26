"""Run matching PAPER and LIVE trades through the scan with a simulated clock and FYERS."""

from collections import Counter
from datetime import datetime, time
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from backend.api.routes import paper_trading as pt
from backend.database import get_async_session
from backend.services.trading_account import save_settings
from tests.fake_broker import client_for
from tests.market_sim import ACCOUNT_ID, IST, SETTINGS, SIM_DAY, SimulatedDay, paper_rows
from tests.test_order_paths_e2e import PricedBroker
from tests.test_order_safety import SYMBOL, alerts, positions, world  # noqa: F401


@pytest.fixture
async def live_enabled(world):
    """Enable entries in the test DB after world resets the dashboard switch."""
    async with get_async_session() as session:
        await save_settings(session, ACCOUNT_ID, "LIVE", SETTINGS, "acceptance")
        await session.execute(text("UPDATE system_config SET parameter_value='true' "
                                   "WHERE parameter_name='live_trading_enabled'"))
        await session.commit()
        assert (await pt.load_preflight_config(session)).enabled


@pytest.fixture
def open_pair(world, live_enabled, monkeypatch):
    """Open matching trades, or observe a specific mode when testing rejected entries."""
    evaluate = pt.evaluate_preflight

    async def open_positions(price, *, partial=False, previous_low=99.5,
                             observe_mode=None, before_live=None, **exit_settings):
        settings = {**SETTINGS, "min_net_rr": 1, "partial_exit_1r": partial, **exit_settings}
        async with get_async_session() as session:
            for mode in ("PAPER", "LIVE"):
                await save_settings(session, ACCOUNT_ID, mode, settings, "acceptance")
            config = await pt.load_preflight_config(session)

        day = SimulatedDay({SYMBOL: []})
        day.now = datetime.combine(SIM_DAY, time(11), IST)
        day.install(monkeypatch)
        now = int(day.now.replace(hour=15).timestamp())
        broker = PricedBroker(day, [
            [now - 300, 102, 103, previous_low, 102, 1000],
            [now, price, price, price, price, 10],
        ])
        clients = {ACCOUNT_ID: client_for(broker)}
        monkeypatch.setattr(pt, "_get_fyers_client", lambda: broker)
        monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: clients)

        async def preflight(*args, **kwargs):
            return await evaluate(*args, **{**kwargs, "now": day.now})

        monkeypatch.setattr(pt, "evaluate_preflight", preflight)
        for mode in ("PAPER", "LIVE"):
            result = dict(funnel=Counter(), errors=[], trades_skipped=0, trades_opened=0,
                          skipped_reasons=[], trade_skips={})
            books = await pt._load_books(mode, clients, result)
            if mode == "LIVE" and before_live:
                before_live(broker)
            placed = await pt._place_trade(
                mode, books, result, symbol=SYMBOL, timeframe="15M", direction="LONG",
                pattern="Hammer", candle_time=day.now, stop=98, price=100, confidence=90,
                size_multiplier=1, sector_config=SimpleNamespace(enabled=False),
                live_config=config,
            )
            if mode == observe_mode:
                return broker, placed
            assert placed, (mode, result, world)

        [paper] = await paper_rows()
        [live] = await positions()
        assert paper.quantity == live.quantity == broker.net[SYMBOL] == 100
        assert paper.stop_loss == live.sl_price == broker.working_stops[0]["stopPrice"] == 98
        day.now = day.now.replace(hour=15, second=5)
        broker.price = price
        return broker

    return open_positions
