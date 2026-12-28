"""Adversarial checks for live close quantities in review 2.

FYERS methods are mocked. These tests should never contact a broker.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.api.routes import paper_trading as pt
from backend.services.broker_api import OrderResponse
from tests.fake_broker import cancels_show_in_book

pytestmark = pytest.mark.usefixtures("holdings_are_ours")


def _position(direction="LONG", quantity=4):
    return SimpleNamespace(
        account_id="acct", symbol="NSE:TEST-EQ", direction=direction,
        quantity=quantity, entry_price=100.0, sl_price=99.0,
        sl_order_id="SL-1", status="OPEN", partial_exit_qty=0,
        partial_exit_price=None, partial_exit_time=None,
    )


def _client(*, cancel_ok=True, fills=0, net_qty=4, close_ok=True):
    client = MagicMock()
    client.cancel_order = AsyncMock(return_value=OrderResponse(success=cancel_ok))
    client.place_order = AsyncMock(return_value=OrderResponse(
        order_id="CLOSE-1" if close_ok else "", success=close_ok,
        message="rejected" if not close_ok else "",
    ))
    client._fyers_model.orderbook.return_value = {
        "s": "ok", "orderBook": [{"id": "SL-1", "filledQty": fills,
                                    "tradedPrice": 99.0 if fills else 0}],
    }
    client._fyers_model.positions.return_value = {
        "s": "ok", "netPositions": [{"symbol": "NSE:TEST-EQ", "netQty": net_qty}],
    }
    client._fyers_model.tradebook.return_value = {"s": "ok", "tradeBook": []}
    return cancels_show_in_book(client)


@pytest.fixture
def world(monkeypatch):
    alerts = []

    async def alert(key, message):
        alerts.append((key, message))

    monkeypatch.setattr(pt, "send_critical_alert", alert)
    return alerts


@pytest.mark.parametrize("direction,net_qty", [("LONG", 1), ("SHORT", -1)])
async def test_close_quantity_is_capped_to_broker_residual(direction, net_qty, world):
    """Manual/target reductions can make DB quantity exceed broker quantity."""
    client = _client(net_qty=net_qty)
    position = _position(direction)
    await pt._close_live_position(client, position, "SQUAREOFF", 101.0, AsyncMock())
    sent = client.place_order.call_args.args[0]
    assert sent["qty"] <= abs(net_qty)
    assert sent["side"] == (-1 if direction == "LONG" else 1)


@pytest.mark.parametrize("direction,net_qty", [("LONG", 4), ("SHORT", -4)])
async def test_uncancelled_unfilled_sl_blocks_close_and_alerts(direction, net_qty, world):
    """Even a currently unfilled SL can fire after the attempted cancel."""
    client = _client(cancel_ok=False, fills=0, net_qty=net_qty)
    position = _position(direction)
    closed = await pt._close_live_position(
        client, position, "SQUAREOFF", 101.0, AsyncMock()
    )
    assert closed is False
    client.place_order.assert_not_called()
    assert world


@pytest.mark.parametrize("direction", ["LONG", "SHORT"])
async def test_retry_does_not_count_same_cumulative_sl_fill_twice(
    direction, world, monkeypatch
):
    """If SL restoration failed, the old orderbook fill is cumulative."""
    # FYERS net quantity is signed: negative for a short.
    client = _client(fills=1, net_qty=3 if direction == "LONG" else -3, close_ok=False)
    position = _position(direction)
    monkeypatch.setattr(pt, "_replace_protective_sl", AsyncMock())
    first = await pt._close_live_position(
        client, position, "TARGET", 103.0, AsyncMock()
    )
    assert first is False
    assert position.quantity == 3

    # The old SL still reports its cumulative 1-share fill. A retry must not
    # subtract that same fill again and close only 2 of the 3 shares remaining.
    client.cancel_order.return_value = OrderResponse(success=True)
    client.place_order.return_value = OrderResponse(order_id="CLOSE-2", success=True)
    await pt._close_live_position(client, position, "SQUAREOFF", 103.0, AsyncMock())
    sent = client.place_order.call_args.args[0]
    assert sent["qty"] == 3

