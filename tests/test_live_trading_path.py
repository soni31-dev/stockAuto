"""Tests for the live-trading execution path.

Covers:
  - live_executor: order-payload construction (LONG/SHORT, SL side flipping)
  - live_executor: success path with mocked FYERS responses
  - live_executor: entry rejection — no Position row created
  - live_executor: SL rejection — emergency exit triggered
  - live_preflight: each gate rejects in isolation
  - live_preflight: all-gates-pass scenario
"""

from __future__ import annotations

from datetime import datetime, time as dt_time, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.core.live_executor import (
    FYERS_PRODUCT_INTRADAY,
    FYERS_SIDE_BUY,
    FYERS_SIDE_SELL,
    FYERS_TYPE_MARKET,
    FYERS_TYPE_SL_MARKET,
    LiveTradeRequest,
    _build_entry_order,
    _build_sl_order,
    execute_live_trade,
)
from backend.core.live_preflight import (
    PreflightConfig,
    evaluate_preflight,
)
from backend.services.broker_api import OrderResponse

pytestmark = pytest.mark.usefixtures("holdings_are_ours")

IST = timezone(timedelta(hours=5, minutes=30))


def _req(direction="LONG", qty=10, sl=99.0):
    return LiveTradeRequest(
        account_id="acct-uuid-1",
        symbol="NSE:RELIANCE-EQ",
        timeframe="15M",
        direction=direction,
        quantity=qty,
        entry_price=100.0,
        stop_loss_price=sl,
        pattern_name="Hammer (15M)",
        confidence_score=72,
    )


# ---------------------------------------------------------------------------
# Order payload construction
# ---------------------------------------------------------------------------


class TestOrderPayloads:
    def test_long_entry_is_buy_market(self):
        p = _build_entry_order(_req("LONG"))
        assert p["side"] == FYERS_SIDE_BUY
        assert p["type"] == FYERS_TYPE_MARKET
        assert p["productType"] == FYERS_PRODUCT_INTRADAY
        assert p["qty"] == 10

    def test_short_entry_is_sell_market(self):
        p = _build_entry_order(_req("SHORT"))
        assert p["side"] == FYERS_SIDE_SELL
        assert p["type"] == FYERS_TYPE_MARKET

    def test_long_sl_is_sell_slm(self):
        p = _build_sl_order(_req("LONG", sl=99.0))
        assert p["side"] == FYERS_SIDE_SELL    # opposite of LONG entry
        assert p["type"] == FYERS_TYPE_SL_MARKET
        assert p["stopPrice"] == 99.0

    def test_short_sl_is_buy_slm(self):
        p = _build_sl_order(_req("SHORT", sl=101.0))
        assert p["side"] == FYERS_SIDE_BUY     # opposite of SHORT entry
        assert p["stopPrice"] == 101.0


# ---------------------------------------------------------------------------
# Live executor — execution paths
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def entries_are_proven_filled(monkeypatch):
    """These fakes keep no trade book: take each accepted entry as filled in full."""
    async def filled(client, tag):
        return 10_000

    monkeypatch.setattr("backend.services.orders.wait_for_fills", filled)


class _FakeFyers:
    def __init__(self, entry_resp, sl_resp=None):
        self._responses = [entry_resp, sl_resp]
        self._calls = []
        self._fyers_model = MagicMock()
        self._fyers_model.positions.return_value = {
            "s": "ok", "netPositions": [{"symbol": _req("LONG").symbol, "netQty": 10**6}]}
        # A stop-loss goes on only where FYERS' books show room for it.
        self._fyers_model.orderbook.return_value = {"s": "ok", "orderBook": []}
        self._fyers_model.tradebook.return_value = {"s": "ok", "tradeBook": []}

    async def place_order(self, payload):
        self._calls.append(payload)
        if not self._responses:
            return OrderResponse(order_id="", status="error", message="no more", success=False)
        r = self._responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _ok(order_id):
    return OrderResponse(order_id=order_id, status="ok", message="placed", success=True)


def _err(message):
    return OrderResponse(order_id="", status="error", message=message, success=False)


@pytest.mark.asyncio
async def test_success_path_persists_position():
    fy = _FakeFyers(_ok("ENTRY-1"), _ok("SL-1"))
    db = AsyncMock()
    db.add = MagicMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock(side_effect=lambda pos: setattr(pos, "id", 42))

    res = await execute_live_trade(fy, _req("LONG"), db)

    assert res.success is True
    assert res.entry_order_id == "ENTRY-1"
    assert res.sl_order_id == "SL-1"
    assert res.position_id == 42
    db.add.assert_called_once()
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_entry_rejected_no_position_row():
    fy = _FakeFyers(_err("Insufficient funds"))
    db = AsyncMock()
    db.add = MagicMock()
    db.commit = AsyncMock()

    res = await execute_live_trade(fy, _req("LONG"), db)

    assert res.success is False
    assert res.error_code == "ENTRY_REJECTED"
    assert res.entry_order_id is None
    assert res.position_id is None
    db.add.assert_not_called()
    db.commit.assert_not_called()


@pytest.mark.asyncio
async def test_sl_rejected_triggers_emergency_exit():
    # entry succeeds, SL rejected, emergency exit market call also succeeds
    fy = _FakeFyers(_ok("ENTRY-2"), _err("Risk limit"))
    fy._responses.append(_ok("EMERGENCY-2"))   # the emergency exit
    db = AsyncMock()
    db.add = MagicMock()
    db.commit = AsyncMock()

    res = await execute_live_trade(fy, _req("LONG"), db)

    assert res.success is False
    assert res.error_code == "SL_REJECTED"
    assert res.entry_order_id == "ENTRY-2"
    assert res.sl_order_id is None
    db.add.assert_not_called()
    # 3 broker calls: entry, sl-attempt, emergency-exit
    assert len(fy._calls) == 3


@pytest.mark.asyncio
async def test_entry_exception_returned_as_failure():
    fy = _FakeFyers(RuntimeError("network down"))
    db = AsyncMock()
    db.add = MagicMock()

    res = await execute_live_trade(fy, _req("LONG"), db)
    assert res.success is False
    assert res.error_code == "ENTRY_UNKNOWN"   # it may have reached FYERS


# ---------------------------------------------------------------------------
# Pre-flight gates
# ---------------------------------------------------------------------------


class TestPreflight:
    """Each test isolates a single gate; all others pass."""

    def _now(self, h=11, m=0):
        return datetime(2026, 4, 30, h, m, tzinfo=IST)

    def _session(self):
        s = AsyncMock()
        # default: no realised pnl today
        async def _exec(stmt, params=None):
            r = MagicMock()
            r.scalar = MagicMock(return_value=0.0)
            r.fetchall = MagicMock(return_value=[])
            return r
        s.execute = _exec
        return s

    @pytest.mark.asyncio
    async def test_disabled_blocks(self):
        cfg = PreflightConfig(enabled=False)
        r = await evaluate_preflight(
            self._session(), "acct-1", 80, 30000, True, False, cfg, self._now(),
        )
        assert r.allowed is False
        assert r.failed_check == "LIVE_TRADING_DISABLED"

    @pytest.mark.asyncio
    async def test_low_confidence_blocks(self):
        cfg = PreflightConfig(enabled=True, min_confidence=60)
        r = await evaluate_preflight(
            self._session(), "acct-1", 55, 30000, True, False, cfg, self._now(),
        )
        assert r.allowed is False
        assert r.failed_check == "CONFIDENCE_TOO_LOW"

    @pytest.mark.asyncio
    async def test_position_too_large_blocks(self):
        cfg = PreflightConfig(enabled=True, max_position_value=50_000.0)
        r = await evaluate_preflight(
            self._session(), "acct-1", 80, 75_000, True, False, cfg, self._now(),
        )
        assert r.allowed is False
        assert r.failed_check == "POSITION_TOO_LARGE"

    @pytest.mark.asyncio
    async def test_kill_switch_blocks(self):
        cfg = PreflightConfig(enabled=True)
        r = await evaluate_preflight(
            self._session(), "acct-1", 80, 30000, True, True, cfg, self._now(),
        )
        assert r.allowed is False
        assert r.failed_check == "KILL_SWITCH"

    @pytest.mark.asyncio
    async def test_not_authenticated_blocks(self):
        cfg = PreflightConfig(enabled=True)
        r = await evaluate_preflight(
            self._session(), "acct-1", 80, 30000, False, False, cfg, self._now(),
        )
        assert r.allowed is False
        assert r.failed_check == "NOT_AUTHENTICATED"

    @pytest.mark.asyncio
    async def test_pre_open_window_blocks(self):
        cfg = PreflightConfig(enabled=True, entry_start=dt_time(9, 30))
        r = await evaluate_preflight(
            self._session(), "acct-1", 80, 30000, True, False, cfg, self._now(9, 0),
        )
        assert r.allowed is False
        assert r.failed_check == "LIVE_TIME_WINDOW"

    @pytest.mark.asyncio
    async def test_post_close_window_blocks(self):
        cfg = PreflightConfig(enabled=True, entry_end=dt_time(14, 45))
        r = await evaluate_preflight(
            self._session(), "acct-1", 80, 30000, True, False, cfg, self._now(15, 0),
        )
        assert r.allowed is False
        assert r.failed_check == "LIVE_TIME_WINDOW"

    @pytest.mark.asyncio
    async def test_all_pass_returns_allowed(self):
        cfg = PreflightConfig(enabled=True)
        r = await evaluate_preflight(
            self._session(), "acct-1", 80, 30000, True, False, cfg, self._now(),
        )
        assert r.allowed is True
        assert r.reason == "OK"

    @pytest.mark.asyncio
    async def test_daily_loss_cap_blocks(self):
        cfg = PreflightConfig(enabled=True, daily_loss_cap=5000.0)
        # mock today_realised_pnl to return -6000 (exceeds cap)
        s = AsyncMock()
        async def _exec(stmt, params=None):
            r = MagicMock()
            r.scalar = MagicMock(return_value=-6000.0)
            r.fetchall = MagicMock(return_value=[])
            return r
        s.execute = _exec
        r = await evaluate_preflight(
            s, "acct-1", 80, 30000, True, False, cfg, self._now(),
        )
        assert r.allowed is False
        assert r.failed_check == "DAILY_LOSS_CAP"
