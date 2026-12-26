"""Admin-only one-share exception. Only the live dashboard toggle is bypassed."""

import pytest

from backend.api.routes import paper_trading as pt
from backend.core import kill_switch
from backend.core.config import get_settings
from backend.database import get_async_session
from backend.services import live_test_order, orders
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID
from tests.test_order_safety import MARKET, SYMBOL, positions, recover

pytestmark = pytest.mark.database


async def _off():
    async with get_async_session() as db:
        await pt.toggle_live_trading(username="admin", db=db)
        assert not (await pt.load_preflight_config(db)).enabled


async def test_admin_one_share_with_live_off(live_enabled):
    """The exception permits one round trip without arming one-share strategy entries."""
    await _off()
    assert get_settings().allow_live_trading
    broker = FakeBroker()
    client = client_for(broker)
    await orders.send(client, ACCOUNT_ID, dict(MARKET, qty=1), orders.ENTRY)
    assert not broker.sent
    try:
        result = await live_test_order.run(client, ACCOUNT_ID, SYMBOL, "admin")
    except live_test_order.TestOrderRefused as exc:
        pytest.fail(f"admin exception refused: {exc}")
    assert result["passed"] and broker.net[SYMBOL] == 0 and not broker.working_stops
    assert [(o["side"], o["qty"]) for o in broker.of_type(2)] == [(1, 1), (-1, 1)]
    async with get_async_session() as db:
        assert not (await pt.load_preflight_config(db)).enabled
    before = len(broker.sent)
    await orders.send(client, ACCOUNT_ID, dict(MARKET, qty=1), orders.ENTRY)
    assert len(broker.sent) == before


@pytest.mark.parametrize("live_on", [True, False])
@pytest.mark.parametrize("block", ["global", "account", "server"])
async def test_admin_cannot_bypass_safety_switches(live_enabled, monkeypatch, block, live_on):
    """No exception to server permission or either kill switch, even with the toggle on."""
    if not live_on:
        await _off()
    ks = kill_switch.get_kill_switch_manager()
    if block == "server":
        monkeypatch.setattr(get_settings(), "allow_live_trading", False)
    elif block == "global":
        ks.stop_all()
    else:
        ks.stop_account(ACCOUNT_ID)
    broker = FakeBroker()
    with pytest.raises(live_test_order.TestOrderRefused):
        await live_test_order.run(client_for(broker), ACCOUNT_ID, SYMBOL, "admin")
    assert not broker.sent


async def test_admin_sell_uses_shared_close(live_enabled, monkeypatch):
    """The ordinary position close must own the test sell, including stop cancellation."""
    broker = FakeBroker()
    close = pt._close_live_position
    calls = []

    async def observed(*args, **kwargs):
        before = len(broker.sent)
        result = await close(*args, **kwargs)
        calls.extend((o["side"], o["qty"]) for o in broker.sent[before:] if o["type"] == 2)
        return result

    monkeypatch.setattr(pt, "_close_live_position", observed)
    result = await live_test_order.run(client_for(broker), ACCOUNT_ID, SYMBOL, "admin")
    assert result["passed"]
    assert calls == [(-1, 1)], "test sell bypassed the shared close"


async def test_admin_sell_never_opens_short(live_enabled, monkeypatch):
    """A manual sale while the stop is cancelled leaves no share for the test to sell."""
    broker = FakeBroker()
    cancel = broker.cancel_order
    monkeypatch.setattr(live_test_order, "POLL_SECONDS", 0)

    def manual_sale(data):
        assert broker.net[SYMBOL] == 1
        broker._accept(dict(MARKET, side=-1, qty=1))
        return cancel(data)

    monkeypatch.setattr(broker, "cancel_order", manual_sale)
    await live_test_order.run(client_for(broker), ACCOUNT_ID, SYMBOL, "admin")
    assert any(o["orderTag"] == "2:Untagged" for o in broker.orders)
    assert broker.net[SYMBOL] == 0 and not broker.working_stops
    assert not [o for o in broker.sent if o["type"] == 2 and o["side"] == -1]


async def test_interrupted_test_buy_recovers_fill(live_enabled, monkeypatch):
    """Crash just after the buy. Recovery uses the confirmed price and protects the share."""
    class Interrupted(BaseException):
        pass

    async def interrupt(*args, **kwargs):
        raise Interrupted()

    broker = FakeBroker()
    client = client_for(broker)
    with monkeypatch.context() as patch:
        patch.setattr(live_test_order, "_wait_for", interrupt)
        with pytest.raises(Interrupted):
            await live_test_order.run(client, ACCOUNT_ID, SYMBOL, "admin")
    assert broker.net[SYMBOL] == 1
    await recover(client)
    assert [o["stopPrice"] for o in broker.sent if o["type"] == 3] == [98]
    [live] = await positions()
    [stop] = broker.working_stops
    assert live.status == "OPEN" and live.sl_order_id == stop["id"]
    assert live.quantity == stop["qty"] == broker.net[SYMBOL] == 1
    assert live.entry_price == 100 and live.sl_price == 98
