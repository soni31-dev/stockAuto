"""Tests for crash recovery manager — startup reconciliation logic."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from backend.core.crash_recovery import CrashRecoveryManager


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_db_position(symbol: str, account_id: str = "acct-1", status: str = "OPEN"):
    """Create a mock Position ORM object."""
    pos = MagicMock()
    pos.symbol = symbol
    pos.account_id = account_id
    pos.status = status
    pos.exit_reason = None
    pos.closed_at = None
    return pos


def _make_broker_position(symbol: str, net_qty: int = 10, side: int = 1):
    """Create a broker position dict as returned by FYERS."""
    return {"symbol": symbol, "netQty": net_qty, "side": side}


def _mock_fyers_client(positions_response=None, place_order_response=None):
    """Create a mock FyersAuthManager-like client."""
    client = AsyncMock()
    # The low-level model that .positions() is called on
    model = MagicMock()
    if positions_response is not None:
        model.positions.return_value = positions_response
    else:
        model.positions.return_value = {"s": "ok", "netPositions": []}
    model.orderbook.return_value = {"s": "ok", "orderBook": []}
    model.tradebook.return_value = {"s": "ok", "tradeBook": []}
    client._fyers_model = model

    if place_order_response is not None:
        client.place_order.return_value = place_order_response
    else:
        resp = MagicMock()
        resp.success = True
        resp.order_id = "ORD-123"
        resp.message = "Order placed"
        client.place_order.return_value = resp

    return client


def _mock_db_session(db_positions=None):
    """Create an AsyncMock SQLAlchemy session that returns given positions."""
    session = AsyncMock()

    # session.execute() returns a Result whose .scalars().all() gives positions
    scalars_mock = MagicMock()
    scalars_mock.all.return_value = db_positions or []

    result_mock = MagicMock()
    result_mock.scalars.return_value = scalars_mock

    session.execute.return_value = result_mock
    return session


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_reconcile_marks_stale_positions():
    """DB has a position the broker does NOT — it should be marked CLOSED."""
    manager = CrashRecoveryManager()

    stale_pos = _make_db_position("NSE:STALE-EQ", account_id="acct-1")
    session = _mock_db_session(db_positions=[stale_pos])
    client = _mock_fyers_client(
        positions_response={"s": "ok", "netPositions": []}
    )

    result = await manager._reconcile(
        "acct-1", [_make_broker_position("NSE:STALE-EQ", net_qty=0)], [stale_pos], client, session
    )

    assert stale_pos.status == "CLOSED"
    assert stale_pos.exit_reason == "RECONCILIATION_STALE"
    assert stale_pos.closed_at is not None
    assert result["stale"] == 1
    assert result["orphans"] == 0
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_reconcile_detects_orphans():
    """Broker has a position the DB does NOT — emergency protect should fire."""
    manager = CrashRecoveryManager()

    broker_pos = _make_broker_position("NSE:ORPHAN-EQ", net_qty=50, side=1)
    session = _mock_db_session(db_positions=[])
    client = _mock_fyers_client({"s": "ok", "netPositions": [broker_pos]})

    result = await manager._reconcile(
        "acct-1", [broker_pos], [], client, session
    )

    assert result["orphans"] == 1
    assert result["stale"] == 0
    # place_order should have been called for emergency SL
    client.place_order.assert_awaited_once()
    order_data = client.place_order.call_args[0][0]
    assert order_data["symbol"] == "NSE:ORPHAN-EQ"
    assert order_data["qty"] == 50
    assert order_data["side"] == -1  # exit a long position


@pytest.mark.asyncio
async def test_empty_positions_no_error():
    """No positions at broker or DB — should complete without errors."""
    manager = CrashRecoveryManager()

    session = _mock_db_session(db_positions=[])
    client = _mock_fyers_client(
        positions_response={"s": "ok", "netPositions": []}
    )

    summary = await manager.run_startup_recovery(
        accounts=["acct-1"],
        db_session=session,
        fyers_clients={"acct-1": client},
    )

    assert "acct-1" in summary
    acct_result = summary["acct-1"]
    assert acct_result["orphans"] == 0
    assert acct_result["stale"] == 0
    assert acct_result["broker_total"] == 0
    assert acct_result["db_total"] == 0


@pytest.mark.asyncio
async def test_broker_api_failure_handled():
    """If the broker API throws, recovery should still succeed (empty list)."""
    manager = CrashRecoveryManager()

    client = _mock_fyers_client()
    # Make positions() raise an exception
    client._fyers_model.positions.side_effect = RuntimeError("API down")

    session = _mock_db_session(db_positions=[])

    summary = await manager.run_startup_recovery(
        accounts=["acct-1"],
        db_session=session,
        fyers_clients={"acct-1": client},
    )

    # Should not raise, and should have 0 broker positions
    assert "acct-1" in summary
    acct_result = summary["acct-1"]
    assert acct_result["broker_total"] == 0
    assert "error" not in acct_result


@pytest.mark.asyncio
async def test_matched_positions_counted():
    """Positions present in both broker and DB are counted as matched."""
    manager = CrashRecoveryManager()

    broker_pos = _make_broker_position("NSE:RELIANCE-EQ")
    db_pos = _make_db_position("NSE:RELIANCE-EQ")
    session = _mock_db_session(db_positions=[db_pos])
    client = _mock_fyers_client()

    result = await manager._reconcile(
        "acct-1", [broker_pos], [db_pos], client, session
    )

    assert result["matched"] == 1
    assert result["orphans"] == 0
    assert result["stale"] == 0
    # No emergency SL placed
    client.place_order.assert_not_awaited()
    # Position should still be OPEN
    assert db_pos.status == "OPEN"


@pytest.mark.asyncio
async def test_flat_broker_position_is_not_an_orphan():
    """FYERS lists positions closed today with quantity 0."""
    client = _mock_fyers_client()
    broker_pos = _make_broker_position("NSE:EMPTY-EQ", net_qty=0, side=1)
    result = await CrashRecoveryManager()._reconcile(
        "acct-1", [broker_pos], [], client, _mock_db_session())
    assert result["orphans"] == 0
    client.place_order.assert_not_awaited()
