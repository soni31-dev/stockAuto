"""Order paths from their real entry points, as tests/ORDER_PATH_MAP.md lists
them: the live scan's entries, exits and trailing stop, all day long; the
Accounts page's per-account kill; a test order whose buy never fills.

Every order is checked to have come through orders.send / cancel /
modify_stop (tagged and journaled): a FYERS call by any other route would
reach the fake broker without passing the counters below.
"""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from backend.api.routes import paper_trading as pt
from backend.core.tick_size import set_ticks
from backend.services import live_test_order, orders
from backend.services.stock_universe import EXPANDED_UNIVERSE
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID, SETTINGS, SimulatedDay, reset_db, synthetic_candles
from tests.test_order_safety import SYMBOL, alerts, enter, positions, world  # noqa: F401

MARKET = {s: synthetic_candles(s, seed=1) for s in EXPANDED_UNIVERSE[:20]}


class LiveSimBroker(FakeBroker):
    """The simulator's market data, and a FakeBroker's orders and positions."""

    def __init__(self, sim):
        super().__init__()
        self.sim = sim

    def history(self, data):
        return self.sim.fyers.history(data)

    def quotes(self, data):
        return self.sim.fyers.quotes(data)

    def depth(self, data):
        return self.sim.fyers.depth(data)

    def _accept(self, data):
        sym = data["symbol"]
        self.price = self.sim.fyers.quotes({"symbols": sym})["d"][0]["v"]["lp"]
        return super()._accept(data)


@pytest.fixture
def through_orders(monkeypatch):
    """Counts each call into the three guarded functions."""
    seen = {"send": [], "cancel": [], "modify_stop": []}
    for name in seen:
        real = getattr(orders, name)

        async def wrapper(*a, _real=real, _name=name, **kw):
            seen[_name].append(a[2] if _name != "send" else a[2]["orderTag"]
                               if "orderTag" in a[2] else kw.get("tag"))
            return await _real(*a, **kw)
        monkeypatch.setattr(orders, name, wrapper)
    return seen


@pytest.mark.database
@pytest.mark.slow
async def test_a_live_day_sends_everything_through_orders(monkeypatch, alerts, through_orders):
    from backend.database import close_engine, get_async_session
    from backend.services.trading_account import save_settings
    from sqlalchemy import text
    await reset_db()
    async with get_async_session() as s:
        await save_settings(s, ACCOUNT_ID, "LIVE", SETTINGS, "test")
        await s.execute(text("UPDATE system_config SET parameter_value='true' "
                             "WHERE parameter_name='live_trading_enabled'"))
        await s.commit()
    sim = SimulatedDay(MARKET)
    sim.install(monkeypatch)
    broker = LiveSimBroker(sim)
    client = client_for(broker)
    monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: client})
    monkeypatch.setattr(orders, "_LOOK_UP_DELAYS", (0, 0, 0))
    real_preflight = pt.evaluate_preflight      # its live window, on the simulated clock

    async def preflight(*a, **kw):
        return await real_preflight(*a, **{**kw, "now": sim.now})
    monkeypatch.setattr(pt, "evaluate_preflight", preflight)
    set_ticks(dict.fromkeys(MARKET, Decimal("0.10")))
    try:
        await sim.run()
    finally:
        set_ticks({})

    entries = broker.of_type(2)
    assert entries, "no live order all day: the live scan path wasn't exercised"
    # Each order FYERS got was tagged by orders.send, and journaled before.
    journal = orders._journaled()
    for o in broker.orders:
        tag = o["orderTag"].split(":", 1)[1]
        assert o["orderTag"].startswith("1:SA") and tag in journal, o
    assert len(through_orders["send"]) == len(broker.sent)
    assert all(m["id"] in {o["id"] for o in broker.of_type(3)} for m in broker.modified)
    assert len(through_orders["modify_stop"]) >= len(broker.modified)
    # Square-off leaves nothing open, and no stop-loss behind.
    assert all(n == 0 for n in broker.net.values()), broker.net
    assert broker.working_stops == []
    await close_engine()


@pytest.mark.database
async def test_accounts_page_kill_closes_that_account_through_orders(
        world, monkeypatch, through_orders):
    """POST /accounts/{id}/trading/kill: its own positions, via orders.send."""
    from httpx import ASGITransport, AsyncClient
    from backend.api.auth import create_access_token
    from backend.main import app
    broker = FakeBroker()
    client = client_for(broker)
    await enter(client)
    broker.net["NSE:ORPHAN-EQ"] = 5               # at FYERS, not in our records
    monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: client})
    auth = SimpleNamespace(_managers={ACCOUNT_ID: client})
    headers = {"Authorization": f"Bearer {create_access_token({'sub': 'admin'})}"}
    with patch("backend.services.account_auth_manager.get_account_auth_manager",
               lambda: auth), patch("asyncio.sleep", return_value=None):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as ac:
            r = await ac.post(f"/api/v1/accounts/{ACCOUNT_ID}/trading/kill", headers=headers)
    assert r.status_code == 200
    assert broker.net == {SYMBOL: 0, "NSE:ORPHAN-EQ": 0}
    assert len(through_orders["send"]) == len(broker.sent)
    assert all(o["orderTag"].startswith("1:SA") for o in broker.orders)


@pytest.mark.database
async def test_test_order_whose_buy_never_fills_is_cancelled_through_orders(
        world, monkeypatch, through_orders):
    from tests.test_review6 import api
    monkeypatch.setattr(live_test_order, "POLL_SECONDS", 0)
    monkeypatch.setattr(orders, "_LOOK_UP_DELAYS", (0, 0, 0))
    broker = FakeBroker()
    broker.pending_market = True                    # the buy just sits there
    client = client_for(broker)
    r = await api("POST", "/orders/live-test", client=client, account_id=ACCOUNT_ID,
                  symbol=SYMBOL, confirm="BUY 1 SIM")
    assert r.status_code == 200 and not r.json()["passed"]
    [buy] = broker.orders
    assert buy["status"] == 1 and through_orders["cancel"] == [buy["id"]]
    assert broker.net == {} and await positions() == []


class PricedBroker(LiveSimBroker):
    """SIM's price and candles set by the test; the rest from the simulator."""

    def __init__(self, sim, candles):
        super().__init__(sim)
        self.candles = candles

    def quotes(self, data):
        if data["symbols"] == SYMBOL:
            return {"s": "ok", "d": [{"n": SYMBOL, "v": {"lp": self.price}}]}
        return super().quotes(data)

    def history(self, data):
        if data["symbol"] == SYMBOL:
            return {"s": "ok", "candles": self.candles}
        return super().history(data)

    def _accept(self, data):
        return FakeBroker._accept(self, data)


@pytest.mark.database
@pytest.mark.parametrize("case,price,closed_as", [
    ("stop hit", 97.5, "STOP_LOSS"),
    ("2R target", 104.0, "TARGET_2R"),
    ("partial at 1R", 102.0, None),
    ("trailing", 103.0, None),
])
async def test_the_live_scan_manages_a_position_through_orders(
        world, monkeypatch, through_orders, case, price, closed_as):
    from sqlalchemy import text
    from backend.database import get_async_session
    from backend.services.trading_account import save_settings
    async with get_async_session() as s:
        await save_settings(s, ACCOUNT_ID, "LIVE", SETTINGS, "test")
        await s.execute(text("UPDATE system_config SET parameter_value='true' "
                             "WHERE parameter_name='live_trading_enabled'"))
        await s.commit()
    sim = SimulatedDay({s: MARKET[s] for s in list(MARKET)[:2]})
    sim.install(monkeypatch)
    sim.now = sim.now.replace(hour=11, minute=0)
    prev = [0, 100.0, 103.5, 99.5, 103.0, 1000]            # previous candle: low 99.5
    broker = PricedBroker(sim, [prev, [300, 103.0, 103.0, 103.0, 103.0, 10]])
    client = client_for(broker)
    monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: client})
    monkeypatch.setattr(orders, "_LOOK_UP_DELAYS", (0, 0, 0))
    await enter(client)                                      # long 10 at 100, stop 98
    if case == "partial at 1R":
        async with get_async_session() as s:
            await s.execute(text("UPDATE positions SET partial_exit_1r = TRUE"))
            await s.commit()
    before = len(broker.sent)
    broker.price = price
    await pt._execute_paper_scan()

    [p] = await positions()
    if closed_as:
        assert (p.status, p.exit_reason) == ("CLOSED", closed_as)
        assert broker.net == {SYMBOL: 0} and broker.working_stops == []
    elif case == "partial at 1R":
        assert p.partial_exit_qty == 5 and broker.net == {SYMBOL: 5}
        assert [o["qty"] for o in broker.working_stops] == [5]
    else:
        assert float(p.sl_price) == 99.5 and broker.working_stops[0]["stopPrice"] == 99.5
        assert len(through_orders["modify_stop"]) == 1 and len(broker.sent) == before
    # Every order FYERS got came through orders.send, tagged and journaled.
    assert len(through_orders["send"]) == len(broker.sent)
    assert all(o["orderTag"].split(":", 1)[1] in orders._journaled() for o in broker.orders)


@pytest.mark.database
async def test_the_20_second_monitor_recovers_through_orders(world, monkeypatch, through_orders):
    """check_loss_limits (every 20 s) -> resolve_orders -> protect_entry -> orders.send."""
    from backend.services.loss_limit import check_loss_limits
    from tests.test_order_safety import protected_once
    broker = FakeBroker("lost_after")
    broker.book_up = False
    client = client_for(broker)
    assert (await enter(client)).error_code == "ENTRY_UNKNOWN"
    monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: client})
    broker.book_up = True
    await check_loss_limits()
    protected_once(broker)
    assert len(through_orders["send"]) == len(broker.sent) == 2
