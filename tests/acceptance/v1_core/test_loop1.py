"""Loop 1 additions to lock 3. Exercise the admin boundary and exact historical fills."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.api.routes import paper_trading as pt
from backend.database import get_async_session
from backend.services.trading_account import save_settings
from tests.acceptance.v1_core.test_admin_order import _off
from tests.acceptance.v1_core.test_backtest import PROFILE
from tests.acceptance.v1_core.test_candle_execution import ENTRY, replay  # noqa: F401
from tests.acceptance.v1_core.test_execution import post
from tests.acceptance.v1_core.test_strategy import day  # noqa: F401
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID, paper_rows
from tests.test_order_paths_e2e import LiveSimBroker
from tests.test_order_safety import SYMBOL

pytestmark = pytest.mark.database


@pytest.fixture
def admin_broker(live_enabled, monkeypatch):
    """Give the HTTP route its own flat account, independent of other API tests."""
    broker = FakeBroker()
    broker.cancel_order = Mock(wraps=broker.cancel_order)
    auth = SimpleNamespace(_managers={ACCOUNT_ID: client_for(broker)})
    monkeypatch.setattr("backend.api.routes.orders.get_account_auth_manager", lambda: auth)
    return broker


@pytest.mark.parametrize("live", [False, True], ids=["off", "on"])
@pytest.mark.parametrize("phrase", [None, "", "BUY 2 SIM", "BUY 1 OTHER"],
                         ids=["missing", "empty", "wrong_size", "wrong_symbol"])
async def test_exact_confirmation_required(admin_broker, live, phrase):
    """Reject a missing or mismatched typed BUY 1 SIM before any broker action or enqueue."""
    if not live:
        await _off()
    body = dict(account_id=ACCOUNT_ID, symbol=SYMBOL)
    if phrase is not None:
        body["confirm"] = phrase
    response = await post("/orders/live-test", body)
    assert response.status_code in (400, 422), response.text
    assert not admin_broker.sent and not admin_broker.modified
    admin_broker.cancel_order.assert_not_called()


async def test_admin_order_size_is_fixed(admin_broker):
    """A caller cannot turn the admin operation into a larger trade by adding size fields."""
    broker = admin_broker
    body = dict(account_id=ACCOUNT_ID, symbol=SYMBOL, confirm="BUY 1 SIM", qty=20, quantity=20)
    response = await post("/orders/live-test", body)
    assert response.status_code in (200, 202, 400, 422), response.text
    assert all(order["qty"] == 1 for order in broker.sent)
    assert sum(order["qty"] for order in broker.sent if order["side"] == 1) <= 1
    if response.status_code >= 400:
        assert not broker.sent
    else:
        # Even if processing is deferred, the validated request cannot carry a larger size.
        from backend.api.routes.orders import LiveTestRequest
        accepted = LiveTestRequest.model_validate(body).model_dump()
        assert all(accepted.get(field, 1) == 1 for field in ("qty", "quantity"))


async def test_live_off_still_routes_scan_to_paper(day, live_enabled, monkeypatch):
    """An eligible scan with a connected trading client must open only paper positions."""
    await _off()
    async with get_async_session() as db:
        for mode in ("PAPER", "LIVE"):
            await save_settings(db, ACCOUNT_ID, mode, PROFILE, "acceptance")
    broker = LiveSimBroker(day)
    client = client_for(broker)
    monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: client})
    result = await day.scan_at(11, 0)
    assert not result["errors"] and await paper_rows(), "the control signal must qualify"
    assert not broker.sent and not broker.modified and not broker.net


@pytest.mark.parametrize("opening,best,worst,fill,reason", [
    (5, 6, 0, 5, "TARGET"),
    (0, 4, -1, 4, "TARGET"),
    (0, 1, -2, -2, "STOP_LOSS"),
    (0, 4, -2, -2, "STOP_LOSS"),
], ids=["target_gap", "target_touch", "stop_touch", "both_touch"])
async def test_gap_or_exact_touch(replay, opening, best, worst, fill, reason):
    """Touching counts in either direction. A gap past the target earns the actual open."""
    side, bar, run = replay
    bar(1, opening, best, worst, 0)
    trade = await run()
    assert trade["entry_price"] == 100
    assert trade["exit_reason"].startswith(reason), trade["exit_reason"]
    assert trade["exit_price"] == 100 + side * fill
    assert int(trade["exit_time"].timestamp()) // 300 == int(ENTRY.timestamp()) // 300 + 1
