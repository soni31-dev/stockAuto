"""Decision 3. Trading Settings drive one exit decision for identical paper and live inputs."""

from collections import Counter
import sys

import pytest

from backend.api.routes import paper_trading as pt
from tests.market_sim import paper_rows
from tests.test_order_safety import SYMBOL, positions

pytestmark = pytest.mark.database


async def _assert_pair(broker, remaining, stop=None):
    """Compare outstanding exposure and actual FYERS protection, independent of row layout."""
    [paper, *_] = await paper_rows()
    [live] = await positions()
    assert paper.status == live.status == ("OPEN" if remaining else "CLOSED")
    assert broker.net[SYMBOL] == remaining
    if remaining:
        assert paper.quantity == live.quantity == remaining
        [order] = broker.working_stops
        assert order["qty"] == remaining and order["side"] == -1
        assert paper.stop_loss == live.sl_price == order["stopPrice"]
        if stop is not None:
            assert order["stopPrice"] == stop
    else:
        assert not broker.working_stops


@pytest.mark.parametrize("target_r,price,remaining", [(3, 104, 100), (1.5, 103, 0)])
async def test_saved_target_replaces_two_r(open_pair, target_r, price, remaining):
    """R is 2 rupees. At 104 a 3R trade stays open, at 103 a 1.5R trade exits."""
    broker = await open_pair(price, target_r=target_r)
    await pt._execute_paper_scan()
    await _assert_pair(broker, remaining)
    [paper] = await paper_rows()
    assert paper.target_price == 100 + 2 * target_r
    if remaining:
        broker.price = paper.target_price
        await pt._execute_paper_scan()
        await _assert_pair(broker, 0)


@pytest.mark.parametrize("enabled,stop", [(False, 98), (True, 99.5)])
async def test_saved_trailing_switch(open_pair, enabled, stop):
    """With partial exits off at 1.5R, the previous low matters only if trailing is on."""
    broker = await open_pair(103, partial=False, trailing_enabled=enabled)
    await pt._execute_paper_scan()
    await _assert_pair(broker, 100, stop)
    assert bool(broker.modified) == enabled


async def test_partial_and_trail_on_same_candle(open_pair):
    """Both modes must resolve competing actions identically, then avoid a second partial."""
    broker = await open_pair(102, previous_low=101, partial=True, trailing_enabled=True)
    await pt._execute_paper_scan()
    await _assert_pair(broker, 50)
    assert broker.working_stops[0]["stopPrice"] >= 100
    await pt._execute_paper_scan()
    await _assert_pair(broker, 50, 101)


async def test_one_shared_stop_decision(open_pair):
    """Both stop exits must pass through one core decision returning the stop reason."""
    broker = await open_pair(97.5)
    decisions = Counter()

    def observe(frame, event, result):
        if event != "return" or not frame.f_globals.get("__name__", "").startswith("backend.core."):
            return
        reason = getattr(result, "exit_reason", getattr(result, "reason", result))
        value = getattr(reason, "value", reason)
        if isinstance(value, str) and value == "STOP_LOSS":
            decisions[frame.f_code] += 1

    previous = sys.getprofile()
    try:
        sys.setprofile(observe)
        await pt._execute_paper_scan()
    finally:
        sys.setprofile(previous)

    await _assert_pair(broker, 0)
    assert any(count == 2 for count in decisions.values()), (
        "No shared core function returned STOP_LOSS for both positions", decisions)


async def test_exit_settings_round_trip(world, monkeypatch):
    """The editor's API must store distinct profiles, including non-default R and trailing."""
    from decimal import Decimal
    from backend.api.routes import trading_settings as api
    from backend.core.config import get_settings
    from backend.database import get_async_session
    from tests.market_sim import ACCOUNT_ID, SETTINGS

    monkeypatch.setattr(api, "available_funds", lambda account: Decimal(100000))
    wanted = {
        "paper": dict(target_r=1.5, partial_exit_1r=True, trailing_enabled=False),
        "live": dict(target_r=3, partial_exit_1r=False, trailing_enabled=True),
    }
    user = get_settings().admin_username
    async with get_async_session() as session:
        for mode, values in wanted.items():
            body = api.SaveRequest(values={**SETTINGS, **values}, confirm=api.LIVE_CONFIRM_PHRASE)
            await api.put_trading_settings(ACCOUNT_ID, mode.upper(), body, user, session)
    async with get_async_session() as session:
        data = await api.get_trading_settings(user, session)
    account = next(a for a in data["accounts"] if a["account_id"] == ACCOUNT_ID)
    for mode, values in wanted.items():
        assert {k: account[mode].get(k) for k in values} == values


@pytest.fixture(params=["test_order", "executor"])
def managed_live_position(request, live_enabled, monkeypatch):
    """Enter outside the scan, including the real test-order handoff after a rejected sell."""
    from backend.database import get_async_session
    from backend.services import live_test_order
    from backend.services.trading_account import save_settings
    from tests.fake_broker import client_for
    from tests.market_sim import ACCOUNT_ID, SETTINGS, SimulatedDay
    from tests.test_order_paths_e2e import PricedBroker
    from tests.test_order_safety import enter

    async def open_trade(target_r, trailing_enabled):
        settings = dict(SETTINGS, target_r=target_r, trailing_enabled=trailing_enabled,
                        partial_exit_1r=False, min_net_rr=1)
        async with get_async_session() as db:
            await save_settings(db, ACCOUNT_ID, "LIVE", settings, "acceptance")

        day = SimulatedDay({SYMBOL: []})
        day.install(monkeypatch)
        day.now = day.now.replace(hour=11, minute=0)
        now = int(day.now.replace(hour=15).timestamp())
        broker = PricedBroker(day, [
            [now - 300, 101, 103, 99.5, 102, 1000],
            [now, 103, 103, 103, 103, 10],
        ])
        client = client_for(broker)
        monkeypatch.setattr(pt, "_get_fyers_client", lambda: broker)
        monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: client})
        if request.param == "test_order":
            broker.answers = ["ok", "ok", "reject", "ok"]
            result = await live_test_order.run(client, ACCOUNT_ID, SYMBOL, "admin")
            assert not result["passed"]
            assert any(s["step"] == "stop-loss put back" and s["ok"] for s in result["steps"])
            assert broker.net[SYMBOL] == 1
        else:
            assert (await enter(client)).success
            assert broker.net[SYMBOL] == 10

        [position] = await positions()
        [stop] = broker.working_stops
        assert position.status == "OPEN" and position.sl_order_id == stop["id"]
        assert position.entry_price == 100 and position.initial_sl_distance == 2
        day.now = day.now.replace(hour=15)
        return broker

    return open_trade


@pytest.mark.parametrize("target_r", [1.5, 3])
async def test_non_scan_entry_uses_live_target(managed_live_position, target_r):
    """With ₹2 initial risk, exit at the saved multiple on either side of the old 2R."""
    broker = await managed_live_position(target_r, trailing_enabled=False)
    quantity = broker.net[SYMBOL]
    broker.price = 104 if target_r == 3 else 102
    await pt._execute_paper_scan()
    assert broker.net[SYMBOL] == quantity, "closed before the account target"
    broker.price = 100 + 2 * target_r
    await pt._execute_paper_scan()
    assert broker.net[SYMBOL] == 0 and not broker.working_stops
    [position] = await positions()
    assert position.status == "CLOSED" and position.exit_price == broker.price


@pytest.mark.parametrize("enabled", [False, True])
async def test_non_scan_entry_respects_trailing_switch(managed_live_position, enabled):
    """The test order's own one-tick probe is separate from subsequent scan trailing."""
    broker = await managed_live_position(target_r=3, trailing_enabled=enabled)
    [stop] = broker.working_stops
    trigger = stop["stopPrice"]
    changes = len(broker.modified)
    broker.price = 103
    await pt._execute_paper_scan()
    [current] = broker.working_stops
    assert current["stopPrice"] == (99.5 if enabled else trigger)
    assert len(broker.modified) == changes + int(enabled)
