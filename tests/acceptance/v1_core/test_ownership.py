"""Decision 2. A connected FYERS account is not proof of ownership of its exposure."""

from copy import deepcopy
from unittest.mock import Mock

import pytest

from backend.api.routes import accounts, paper_trading, positions, system
from backend.core.crash_recovery import CrashRecoveryManager
from backend.database import get_async_session
from backend.services import critical_alert, loss_limit, stop_watchdog
from backend.services.account_auth_manager import get_account_auth_manager
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID
from tests.test_order_safety import SYMBOL, enter

pytestmark = pytest.mark.database
MANUAL = "NSE:OUTSIDE-EQ"


@pytest.fixture
def outside(world, monkeypatch):
    """Expose the same broker to recovery, the dashboard, kill and the monitor."""
    broker = FakeBroker()
    broker.cancel_order = Mock(wraps=broker.cancel_order)
    client = client_for(broker)
    get_account_auth_manager()._managers[ACCOUNT_ID] = client
    monkeypatch.setattr(positions, "_broker_positions_cache", {"at": -100, "positions": []})
    monkeypatch.setattr(stop_watchdog, "send_critical_alert", critical_alert.send_critical_alert)
    return broker, client, world


async def _startup(client):
    async with get_async_session() as db:
        result = await CrashRecoveryManager().run_startup_recovery(
            [ACCOUNT_ID], db, {ACCOUNT_ID: client})
        assert "error" not in result[ACCOUNT_ID] and "skipped" not in result[ACCOUNT_ID]


def _untouched(broker, before):
    """Detect attempts as well as mutations, including a rejected or offsetting trade."""
    assert not broker.sent and not broker.modified
    broker.cancel_order.assert_not_called()
    assert (broker.net, broker.orders) == before


@pytest.mark.parametrize("when", ["startup", "monitor"])
@pytest.mark.parametrize("quantity", [7, -7], ids=["long", "short"])
async def test_manual_position_is_read_only(outside, when, quantity):
    """No local record or app tag. Leave either side alone, alert and display it."""
    broker, client, alerts = outside
    broker.net[MANUAL] = quantity
    before = deepcopy((broker.net, broker.orders))
    if when == "startup":
        await _startup(client)
    else:
        await loss_limit.check_loss_limits()
    _untouched(broker, before)
    async with get_async_session() as db:
        dashboard = await positions.get_positions(db=db, current_user="admin")
    assert any(p.symbol == MANUAL and str(p.account_id) == ACCOUNT_ID
               and p.quantity == abs(quantity) and p.direction == ("LONG" if quantity > 0 else "SHORT")
               for p in dashboard.positions)
    assert any(MANUAL in message for message in alerts)


@pytest.mark.parametrize("when", ["startup", "monitor"])
@pytest.mark.parametrize("kind", [1, 3], ids=["limit", "stop"])
async def test_outside_order_is_visible_without_a_position(outside, when, kind):
    """A working manual order on a flat symbol must appear by ID, even with no DB trade."""
    broker, client, alerts = outside
    order = broker._accept(dict(symbol=MANUAL, qty=4, side=-1, type=kind, stopPrice=95 if kind == 3 else 0))
    order["id"] = "MANUAL-9876"
    before = deepcopy((broker.net, broker.orders))
    if when == "startup":
        await _startup(client)
    else:
        await loss_limit.check_loss_limits()
    _untouched(broker, before)
    async with get_async_session() as db:
        history = await system.get_alerts(db=db, current_user="admin")
        listed = await positions.get_positions(db=db, current_user="admin")
    seen = {
        "operator alert": any(MANUAL in msg and order["id"] in msg for msg in alerts),
        "dashboard": order["id"] in str(history["alerts"]) + listed.model_dump_json(),
    }
    assert all(seen.values()), seen


async def test_account_kill_leaves_external_position(outside):
    """A position first seen after startup must never be swept into an account exit."""
    broker, _, alerts = outside
    broker.net[MANUAL] = 8
    before = deepcopy((broker.net, broker.orders))
    async with get_async_session() as db:
        await accounts.kill_account_trading(ACCOUNT_ID, username="admin", db=db)
    _untouched(broker, before)
    assert any(MANUAL in message for message in alerts)


async def test_manual_stop_survives_startup_and_watchdog(outside):
    """An untagged protective order is not an orphan to cancel or replace."""
    broker, client, alerts = outside
    broker.net[MANUAL] = 5
    order = broker._accept(dict(symbol=MANUAL, qty=5, side=-1, type=3, stopPrice=95))
    assert order["orderTag"] == "2:Untagged"
    before = deepcopy((broker.net, broker.orders))
    await _startup(client)
    await stop_watchdog.check_stops(ACCOUNT_ID, client, {MANUAL: 94})
    _untouched(broker, before)
    assert any(MANUAL in message and order["id"] in message for message in alerts)


async def test_squareoff_only_exits_recorded_shares(outside, live_enabled):
    """On the same symbol, 10 shares are ours and 4 bought manually must remain."""
    broker, client, _ = outside
    assert (await enter(client)).success
    broker.net[SYMBOL] += 4
    await paper_trading._execute_auto_squareoff()
    assert broker.net[SYMBOL] == 4 and not broker.working_stops
    assert [o["qty"] for o in broker.of_type(2) if o["side"] == -1] == [10]
