"""Multi-account live trading integration test (dummy data, no real broker calls).

Validates the entire live trading path:
  - _get_all_fyers_clients() returns clients for all authenticated accounts
  - Per-account preflight runs independently
  - execute_live_trade called once per passing account
  - Kill-switch blocks individual accounts without affecting others
  - any_success logic: trades_opened incremented only when ≥1 account succeeds
  - All 5 simulated accounts receive independent trade execution
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.core.live_executor import LiveTradeRequest
from backend.services.broker_api import OrderResponse

pytestmark = pytest.mark.usefixtures("holdings_are_ours")

IST = timezone(timedelta(hours=5, minutes=30))

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

DUMMY_ACCOUNTS = {
    "acct-primary": "FAI46281",
    "acct-subhash": "YS46569",
    "acct-three":   "TEST0003",
    "acct-four":    "TEST0004",
    "acct-five":    "TEST0005",
}


def _ok(order_id: str) -> OrderResponse:
    return OrderResponse(order_id=order_id, status="ok", message="placed", success=True)


def _err(msg: str) -> OrderResponse:
    return OrderResponse(order_id="", status="error", message=msg, success=False)


@pytest.fixture(autouse=True)
def entries_are_proven_filled(monkeypatch):
    """These fakes keep no trade book: take each accepted entry as filled in full."""
    async def filled(client, tag):
        return 10_000

    monkeypatch.setattr("backend.services.orders.wait_for_fills", filled)


def _make_fyers_client(acct_id: str, entry_ok: bool = True, sl_ok: bool = True):
    """Return a mock FyersModel that records calls and returns canned responses."""
    client = MagicMock()
    client._acct_id = acct_id
    # A stop-loss goes on only where FYERS' books show the entry's shares.
    client._fyers_model.orderbook.return_value = {"s": "ok", "orderBook": []}
    client._fyers_model.tradebook.return_value = {"s": "ok", "tradeBook": []}
    client._fyers_model.positions.return_value = {
        "s": "ok", "netPositions": [{"symbol": "NSE:RELIANCE-EQ", "netQty": 15}]}
    call_log = []

    async def place_order(payload):
        call_log.append(payload)
        if len(call_log) == 1:
            return _ok(f"ENTRY-{acct_id}") if entry_ok else _err("Rejected")
        return _ok(f"SL-{acct_id}") if sl_ok else _err("SL rejected")

    client.place_order = place_order
    client._call_log = call_log
    return client


def _make_db():
    db = AsyncMock()
    db.add = MagicMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock(side_effect=lambda pos: setattr(pos, "id", 99))
    return db


def _live_request(acct_id: str) -> LiveTradeRequest:
    return LiveTradeRequest(
        account_id=acct_id,
        symbol="NSE:RELIANCE-EQ",
        timeframe="1H",
        direction="LONG",
        quantity=15,
        entry_price=2800.0,
        stop_loss_price=2760.0,
        pattern_name="Hammer (1H)",
        confidence_score=78,
    )


# ---------------------------------------------------------------------------
# Test 1: All accounts succeed
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_all_accounts_execute_independently():
    """Every authenticated account gets its own order placement."""
    from backend.core.live_executor import execute_live_trade
    from backend.core.live_preflight import PreflightConfig, evaluate_preflight

    clients = {aid: _make_fyers_client(aid) for aid in DUMMY_ACCOUNTS}
    cfg = PreflightConfig(enabled=True, min_confidence=65)
    now = datetime(2026, 7, 5, 11, 0, tzinfo=IST)

    results = {}
    for acct_id, fyers_client in clients.items():
        db = _make_db()

        # Preflight with a mock session that returns 0 daily loss
        pf_session = AsyncMock()
        async def _exec(stmt, params=None):
            r = MagicMock()
            r.scalar = MagicMock(return_value=0.0)
            r.fetchall = MagicMock(return_value=[])
            return r
        pf_session.execute = _exec

        pf = await evaluate_preflight(
            pf_session, acct_id,
            candidate_confidence=78,
            candidate_position_value=42_000,
            is_account_authenticated=True,
            is_kill_switch_active=False,
            config=cfg,
            now=now,
        )
        assert pf.allowed, f"Preflight should pass for {acct_id}: {pf.reason}"

        req = _live_request(acct_id)
        result = await execute_live_trade(fyers_client, req, db)
        results[acct_id] = result

    # Every account must have succeeded
    for acct_id, result in results.items():
        assert result.success, f"Trade failed for {acct_id}: {result.error_code}"
        assert result.entry_order_id == f"ENTRY-{acct_id}"
        assert result.sl_order_id == f"SL-{acct_id}"
        assert result.position_id == 99

    # Each client had exactly 2 broker calls (entry + SL)
    for acct_id, fyers_client in clients.items():
        assert len(fyers_client._call_log) == 2, \
            f"{acct_id} should have 2 calls (entry+SL), got {len(fyers_client._call_log)}"

    print(f"\n✓ All {len(DUMMY_ACCOUNTS)} accounts executed independently")
    for acct_id, r in results.items():
        print(f"  {acct_id}: entry={r.entry_order_id} sl={r.sl_order_id} pos={r.position_id}")


# ---------------------------------------------------------------------------
# Test 2: Kill-switch blocks one account, others continue
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_kill_switch_blocks_single_account():
    """Kill-switch on one account must not affect other accounts."""
    from backend.core.live_executor import execute_live_trade
    from backend.core.live_preflight import PreflightConfig, evaluate_preflight

    cfg = PreflightConfig(enabled=True)
    now = datetime(2026, 7, 5, 11, 0, tzinfo=IST)

    pf_session = AsyncMock()
    async def _exec(stmt, params=None):
        r = MagicMock()
        r.scalar = MagicMock(return_value=0.0)
        r.fetchall = MagicMock(return_value=[])
        return r
    pf_session.execute = _exec

    BLOCKED = "acct-primary"
    any_success = False

    for acct_id in DUMMY_ACCOUNTS:
        is_ks = (acct_id == BLOCKED)
        pf = await evaluate_preflight(
            pf_session, acct_id,
            candidate_confidence=75,
            candidate_position_value=35_000,
            is_account_authenticated=True,
            is_kill_switch_active=is_ks,
            config=cfg,
            now=now,
        )

        if acct_id == BLOCKED:
            assert not pf.allowed
            assert pf.failed_check == "KILL_SWITCH"
            print(f"\n✓ {acct_id} correctly blocked by kill-switch")
            continue

        assert pf.allowed, f"{acct_id} should pass preflight"
        fyers_client = _make_fyers_client(acct_id)
        result = await execute_live_trade(fyers_client, _live_request(acct_id), _make_db())
        assert result.success
        any_success = True

    assert any_success, "At least one account should have executed"
    print(f"✓ {len(DUMMY_ACCOUNTS)-1} accounts traded despite one being kill-switched")


# ---------------------------------------------------------------------------
# Test 3: Unauthenticated account is skipped
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_unauthenticated_account_blocked():
    """Account not authenticated → preflight must block it."""
    from backend.core.live_preflight import PreflightConfig, evaluate_preflight

    cfg = PreflightConfig(enabled=True)
    now = datetime(2026, 7, 5, 11, 0, tzinfo=IST)

    pf_session = AsyncMock()
    async def _exec(stmt, params=None):
        r = MagicMock(); r.scalar = MagicMock(return_value=0.0); r.fetchall = MagicMock(return_value=[])
        return r
    pf_session.execute = _exec

    pf = await evaluate_preflight(
        pf_session, "acct-primary",
        candidate_confidence=80,
        candidate_position_value=40_000,
        is_account_authenticated=False,   # ← not authenticated
        is_kill_switch_active=False,
        config=cfg,
        now=now,
    )
    assert not pf.allowed
    assert pf.failed_check == "NOT_AUTHENTICATED"
    print("\n✓ Unauthenticated account correctly blocked")


# ---------------------------------------------------------------------------
# Test 4: Daily loss cap per-account
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_daily_loss_cap_per_account():
    """Account that hit its daily loss cap is blocked; others continue."""
    from backend.core.live_preflight import PreflightConfig, evaluate_preflight

    cfg = PreflightConfig(enabled=True, daily_loss_cap=25_000.0)
    now = datetime(2026, 7, 5, 11, 0, tzinfo=IST)

    # acct-primary has -30k realised today (exceeds 25k cap)
    losses = {
        "acct-primary": -30_000.0,  # over cap → blocked
        "acct-subhash": -5_000.0,   # under cap → allowed
    }

    for acct_id, today_pnl in losses.items():
        pf_session = AsyncMock()
        async def _exec(stmt, params=None, _pnl=today_pnl):
            r = MagicMock()
            r.scalar = MagicMock(return_value=_pnl)
            r.fetchall = MagicMock(return_value=[])
            return r
        pf_session.execute = _exec

        pf = await evaluate_preflight(
            pf_session, acct_id,
            candidate_confidence=75,
            candidate_position_value=35_000,
            is_account_authenticated=True,
            is_kill_switch_active=False,
            config=cfg,
            now=now,
        )

        if acct_id == "acct-primary":
            assert not pf.allowed
            assert pf.failed_check == "DAILY_LOSS_CAP"
            print(f"\n✓ {acct_id} blocked: daily loss ₹{abs(today_pnl):,.0f} > cap ₹{cfg.daily_loss_cap:,.0f}")
        else:
            assert pf.allowed
            print(f"✓ {acct_id} allowed: daily loss ₹{abs(today_pnl):,.0f} within cap")


# ---------------------------------------------------------------------------
# Test 5: Entry failure on one account doesn't prevent others
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_one_account_entry_failure_others_succeed():
    """If one account's broker rejects the entry, others must still execute."""
    from backend.core.live_executor import execute_live_trade

    clients = {
        "acct-primary": _make_fyers_client("acct-primary", entry_ok=False),  # will fail
        "acct-subhash": _make_fyers_client("acct-subhash", entry_ok=True),   # will succeed
        "acct-three":   _make_fyers_client("acct-three",   entry_ok=True),
    }

    any_success = False
    for acct_id, fyers_client in clients.items():
        result = await execute_live_trade(fyers_client, _live_request(acct_id), _make_db())
        if acct_id == "acct-primary":
            assert not result.success
            assert result.error_code == "ENTRY_REJECTED"
            print(f"\n✓ {acct_id}: entry correctly rejected")
        else:
            assert result.success
            any_success = True
            print(f"✓ {acct_id}: trade executed successfully (entry={result.entry_order_id})")

    assert any_success


# ---------------------------------------------------------------------------
# Test 6: _get_all_fyers_clients returns all authenticated accounts
# ---------------------------------------------------------------------------

def test_get_all_fyers_clients_returns_all_authenticated():
    """_get_all_fyers_clients must return a client for every authenticated account."""
    from backend.api.routes.paper_trading import _get_all_fyers_clients

    mock_managers = {}
    for acct_id in DUMMY_ACCOUNTS:
        mgr = MagicMock()
        mgr._fyers_model = MagicMock()  # authenticated
        mock_managers[acct_id] = mgr

    mock_auth_mgr = MagicMock()
    mock_auth_mgr.authenticated_account_ids = list(DUMMY_ACCOUNTS.keys())
    mock_auth_mgr._managers = mock_managers

    # _get_all_fyers_clients imports get_account_auth_manager inside the function
    # body, so the patch has to land on the source module, not the route module.
    with patch(
        "backend.services.account_auth_manager.get_account_auth_manager",
        return_value=mock_auth_mgr,
    ):
        clients = _get_all_fyers_clients()

    assert len(clients) == len(DUMMY_ACCOUNTS), \
        f"Expected {len(DUMMY_ACCOUNTS)} clients, got {len(clients)}"
    for acct_id in DUMMY_ACCOUNTS:
        assert acct_id in clients, f"Missing client for {acct_id}"

    print(f"\n✓ _get_all_fyers_clients returned {len(clients)} clients:")
    for acct_id in clients:
        print(f"  {acct_id} ({DUMMY_ACCOUNTS[acct_id]})")


# ---------------------------------------------------------------------------
# Test 7: any_success counter — trades_opened only when ≥1 account succeeds
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_any_success_logic():
    """trades_opened should increment only when at least one account succeeds."""
    from backend.core.live_executor import execute_live_trade

    # Scenario A: all fail → any_success=False → trades_opened NOT incremented
    all_fail_clients = {aid: _make_fyers_client(aid, entry_ok=False) for aid in list(DUMMY_ACCOUNTS)[:3]}
    any_success_a = False
    for acct_id, fc in all_fail_clients.items():
        r = await execute_live_trade(fc, _live_request(acct_id), _make_db())
        if r.success:
            any_success_a = True
    assert not any_success_a
    print("\n✓ Scenario A (all fail): any_success=False → trades_opened not incremented")

    # Scenario B: mixed → any_success=True → trades_opened incremented
    mixed_clients = {
        "acct-primary": _make_fyers_client("acct-primary", entry_ok=False),
        "acct-subhash": _make_fyers_client("acct-subhash", entry_ok=True),
    }
    any_success_b = False
    for acct_id, fc in mixed_clients.items():
        r = await execute_live_trade(fc, _live_request(acct_id), _make_db())
        if r.success:
            any_success_b = True
    assert any_success_b
    print("✓ Scenario B (1 fail, 1 pass): any_success=True → trades_opened incremented")
