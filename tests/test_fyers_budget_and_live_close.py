"""FYERS API budget, single-fetch scan candles, and safe live close.

Covers the fixes for:
- scans silently dropping ~80% of symbols once FYERS' 50 req/min plan
  limit was hit (rate limiter + one history call per symbol);
- _close_live_position marking a position CLOSED even when the close order
  failed, after it had already cancelled the protective SL.
"""

import asyncio
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.core.candle_aggregator import resample, since
from backend.services.broker_api import OrderResponse
from tests.fake_broker import cancels_show_in_book
from backend.services.fyers_rate_limiter import (
    RATE_LIMITED_RESPONSE_CODE,
    SlidingWindowLimiter,
    wrap_fyers_model,
)

pytestmark = pytest.mark.usefixtures("holdings_are_ours")

IST = timezone(timedelta(hours=5, minutes=30))


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def sleep(self, secs):
        self.now += secs


# ---------------------------------------------------------------------------
# Rate limiter
# ---------------------------------------------------------------------------

class TestSlidingWindowLimiter:
    def test_allows_limit_then_reports_wait(self):
        clock = FakeClock()
        lim = SlidingWindowLimiter(3, clock=clock, sleep=clock.sleep)
        assert [lim.try_acquire() for _ in range(3)] == [0.0, 0.0, 0.0]
        assert lim.try_acquire() == pytest.approx(60.0)

    def test_slot_frees_after_window(self):
        clock = FakeClock()
        lim = SlidingWindowLimiter(2, clock=clock, sleep=clock.sleep)
        lim.try_acquire()
        clock.now += 30
        lim.try_acquire()
        clock.now += 31  # first call is now 61s old
        assert lim.try_acquire() == 0.0

    def test_orders_count_against_data_budget(self):
        clock = FakeClock()
        lim = SlidingWindowLimiter(2, clock=clock, sleep=clock.sleep)
        lim.record()
        lim.record()
        assert lim.try_acquire() > 0

    def test_acquire_waits_in_thread_until_free(self):
        clock = FakeClock()
        lim = SlidingWindowLimiter(1, clock=clock, sleep=clock.sleep)
        lim.try_acquire()
        assert lim.acquire(max_wait=90) is True
        assert clock.now == pytest.approx(1060.0)

    def test_acquire_gives_up_past_max_wait(self):
        clock = FakeClock()
        lim = SlidingWindowLimiter(1, clock=clock, sleep=clock.sleep)
        lim.try_acquire()
        assert lim.acquire(max_wait=10) is False


class TestRateLimitedModel:
    def _exhausted(self):
        clock = FakeClock()
        lim = SlidingWindowLimiter(1, clock=clock, sleep=clock.sleep)
        lim.try_acquire()
        return lim

    def test_orders_pass_even_when_budget_exhausted(self):
        model = MagicMock()
        model.place_order.return_value = {"s": "ok", "id": "1"}
        wrapped = wrap_fyers_model(model, self._exhausted())
        assert wrapped.place_order(data={}) == {"s": "ok", "id": "1"}
        model.place_order.assert_called_once()

    @pytest.mark.asyncio
    async def test_data_call_on_event_loop_fails_fast(self):
        model = MagicMock()
        wrapped = wrap_fyers_model(model, self._exhausted())
        resp = wrapped.history(data={})
        assert resp["s"] == "error"
        assert resp["code"] == RATE_LIMITED_RESPONSE_CODE
        model.history.assert_not_called()

    @pytest.mark.asyncio
    async def test_data_call_in_worker_thread_waits(self):
        clock = FakeClock()
        lim = SlidingWindowLimiter(1, clock=clock, sleep=clock.sleep)
        lim.try_acquire()
        model = MagicMock()
        model.history.return_value = {"s": "ok"}
        wrapped = wrap_fyers_model(model, lim)
        resp = await asyncio.to_thread(wrapped.history, data={})
        assert resp == {"s": "ok"}
        assert clock.now == pytest.approx(1060.0)

    def test_wrapper_is_transparent_to_method_attributes(self):
        model = MagicMock()
        wrapped = wrap_fyers_model(model, SlidingWindowLimiter(10))
        wrapped.cancel_order.return_value = {"s": "ok"}
        assert model.cancel_order.return_value == {"s": "ok"}

    def test_wrap_is_idempotent(self):
        lim = SlidingWindowLimiter(10)
        once = wrap_fyers_model(MagicMock(), lim)
        assert wrap_fyers_model(once, lim) is once
        assert wrap_fyers_model(None, lim) is None

    def test_fyers_auth_manager_wraps_assigned_model(self):
        from backend.services.fyers_client import FyersAuthManager
        from backend.services.fyers_rate_limiter import RateLimitedFyersModel
        from backend.services.fyers_rate_limiter import get_limiter
        from backend.services.orders import ReadOnlyFyers
        mgr = FyersAuthManager(app_id="TESTAPP-200", secret_key="s")
        assert mgr._fyers_model is None
        mgr._fyers_model = MagicMock()
        # Held by orders.py, wrapped: every read counts against the account's budget.
        assert isinstance(mgr._fyers_model, ReadOnlyFyers)
        assert not isinstance(mgr._fyers_model, RateLimitedFyersModel)
        before = len(get_limiter("TESTAPP-200")._calls)
        mgr._fyers_model.quotes(data={"symbols": "NSE:X-EQ"})
        assert len(get_limiter("TESTAPP-200")._calls) == before + 1


# ---------------------------------------------------------------------------
# Candle resampling
# ---------------------------------------------------------------------------

def _ts(d, hh, mm):
    return int(datetime(d.year, d.month, d.day, hh, mm, tzinfo=IST).timestamp())


def _day_of_5m(d, start=(9, 15), end=(15, 25)):
    rows, t = [], datetime(d.year, d.month, d.day, *start, tzinfo=IST)
    stop = datetime(d.year, d.month, d.day, *end, tzinfo=IST)
    i = 0
    while t <= stop:
        rows.append([int(t.timestamp()), 100 + i, 101 + i, 99 + i, 100.5 + i, 10])
        t += timedelta(minutes=5)
        i += 1
    return rows


class TestResample:
    D = date(2026, 12, 10)

    def test_15m_buckets_anchor_at_open(self):
        bars = resample(_day_of_5m(self.D), 15)
        assert bars[0][0] == _ts(self.D, 9, 15)
        assert bars[1][0] == _ts(self.D, 9, 30)
        assert len(bars) == 25  # 09:15 .. 15:15

    def test_1h_buckets_and_short_last_bar(self):
        bars = resample(_day_of_5m(self.D), 60)
        starts = [datetime.fromtimestamp(b[0], tz=IST).strftime("%H:%M") for b in bars]
        assert starts == ["09:15", "10:15", "11:15", "12:15", "13:15", "14:15", "15:15"]
        assert bars[-1][5] == 30  # 15:15, 15:20, 15:25 -> 3 bars x 10

    def test_4h_buckets(self):
        bars = resample(_day_of_5m(self.D), 240)
        starts = [datetime.fromtimestamp(b[0], tz=IST).strftime("%H:%M") for b in bars]
        assert starts == ["09:15", "13:15"]

    def test_ohlcv_aggregation(self):
        rows = _day_of_5m(self.D)[:3]  # 09:15, 09:20, 09:25
        (bar,) = resample(rows, 15)
        assert bar[1] == rows[0][1]                 # open = first open
        assert bar[2] == max(r[2] for r in rows)    # high
        assert bar[3] == min(r[3] for r in rows)    # low
        assert bar[4] == rows[-1][4]                # close = last close
        assert bar[5] == 30                         # volume summed

    def test_partial_live_bucket_is_kept(self):
        rows = _day_of_5m(self.D, end=(10, 20))  # 10:15 hour has 2 bars so far
        bars = resample(rows, 60)
        assert datetime.fromtimestamp(bars[-1][0], tz=IST).strftime("%H:%M") == "10:15"
        assert bars[-1][5] == 20

    def test_days_do_not_merge(self):
        d1, d2 = self.D - timedelta(days=1), self.D
        bars = resample(_day_of_5m(d1) + _day_of_5m(d2), 240)
        assert len(bars) == 4

    def test_since_window(self):
        old = _day_of_5m(self.D - timedelta(days=20))
        new = _day_of_5m(self.D - timedelta(days=5))
        assert since(old + new, 10, self.D) == new


# ---------------------------------------------------------------------------
# Scan candle fetch
# ---------------------------------------------------------------------------

class TestFetchScanCandles:
    def test_single_history_call_builds_all_timeframes(self):
        from backend.api.routes import paper_trading as pt
        today = date.today()
        rows = _day_of_5m(today - timedelta(days=1)) + _day_of_5m(today)
        client = MagicMock()
        client.history.return_value = {"s": "ok", "candles": rows}

        after_close = datetime(today.year, today.month, today.day, 15, 31, tzinfo=IST)
        tfs, err = pt._fetch_scan_candles(client, "NSE:TEST-EQ", now=after_close)

        assert err is None
        assert client.history.call_count == 1
        assert client.history.call_args.kwargs["data"]["resolution"] == "5"
        assert len(tfs["5M"]) == len(rows)
        assert len(tfs["15M"]) == 50
        assert len(tfs["1H"]) == 14
        assert {c.timeframe for c in tfs["1H"]} == {"1H"}

    def test_failure_reports_message(self):
        from backend.api.routes import paper_trading as pt
        client = MagicMock()
        client.history.return_value = {"s": "error", "code": -360, "message": "plan limit"}
        tfs, err = pt._fetch_scan_candles(client, "NSE:TEST-EQ")
        assert err == "plan limit"
        assert all(v == [] for v in tfs.values())

    def test_batch_ltps_one_call_per_50(self):
        from backend.api.routes import paper_trading as pt
        client = MagicMock()
        client.quotes.side_effect = lambda data: {
            "s": "ok",
            "d": [{"n": s, "v": {"lp": 1.0}} for s in data["symbols"].split(",")],
        }
        syms = [f"NSE:S{i}-EQ" for i in range(60)] + ["NSE:S0-EQ"]
        ltps = pt._batch_ltps(client, syms)
        assert client.quotes.call_count == 2
        assert len(ltps) == 60


# ---------------------------------------------------------------------------
# Live close safety
# ---------------------------------------------------------------------------

def _position(**kw):
    base = dict(
        id=1, account_id="acct", symbol="NSE:IDEA-EQ", timeframe="5M",
        direction="LONG", quantity=4, entry_price=11.68, sl_price=11.30,
        sl_order_id="SL1", status="OPEN", exit_price=None, exit_reason=None,
        exit_time=None, pnl=None, closed_at=None,
    )
    base.update(kw)
    return SimpleNamespace(**base)


def _client(*, cancel_ok=True, close_ok=True, sl_ok=True, net_qty=4, fill=11.70):
    c = MagicMock()

    async def place_order(payload):
        if payload["type"] == 2:  # close
            return OrderResponse(order_id="CL1" if close_ok else "", success=close_ok,
                                 message="" if close_ok else "RMS rejected")
        return OrderResponse(order_id="SL2" if sl_ok else "", success=sl_ok,
                             message="" if sl_ok else "SL rejected")

    c.place_order = AsyncMock(side_effect=place_order)
    c.cancel_order = AsyncMock(return_value=OrderResponse(success=cancel_ok, order_id="SL1"))
    c._fyers_model.positions.return_value = {
        "s": "ok", "netPositions": [{"symbol": "NSE:IDEA-EQ", "netQty": net_qty}],
    }
    c._fyers_model.orderbook.return_value = {
        "s": "ok", "orderBook": [{"id": "CL1", "filledQty": 4, "tradedPrice": fill}],
    }
    # No trade to count: the positions say what a stop-loss may cover.
    c._fyers_model.tradebook.return_value = {"s": "ok", "tradeBook": []}
    return cancels_show_in_book(c)


class TestCloseLivePosition:
    @pytest.mark.asyncio
    async def test_success_records_actual_fill_price(self):
        from backend.api.routes.paper_trading import _close_live_position
        pos, db = _position(), AsyncMock()
        ok = await _close_live_position(_client(fill=11.70), pos, "TEST", 11.69, db)
        assert ok is True
        assert pos.status == "CLOSED"
        assert pos.exit_price == 11.70
        assert pos.pnl == pytest.approx(0.08)

    @pytest.mark.asyncio
    async def test_failed_close_restores_sl_and_stays_open(self):
        from backend.api.routes.paper_trading import _close_live_position
        pos, db = _position(), AsyncMock()
        client = _client(close_ok=False)
        ok = await _close_live_position(client, pos, "TEST", 11.69, db)
        assert ok is False
        assert pos.status == "OPEN"
        assert pos.sl_order_id == "SL2"
        sl_payload = client.place_order.call_args_list[-1].args[0]
        assert sl_payload["side"] == -1 and sl_payload["stopPrice"] == 11.30

    @pytest.mark.asyncio
    async def test_failed_close_when_broker_already_flat_marks_closed(self):
        from backend.api.routes.paper_trading import _close_live_position
        pos, db = _position(), AsyncMock()
        client = _client(cancel_ok=False, close_ok=False, net_qty=0)
        ok = await _close_live_position(client, pos, "STOP_LOSS", 11.30, db)
        assert ok is True
        assert pos.status == "CLOSED"
        assert pos.exit_reason == "STOP_LOSS|BROKER_ALREADY_FLAT"
        # No SL re-placed: it had already executed.
        assert all(c.args[0]["type"] == 2 for c in client.place_order.call_args_list)

    @pytest.mark.asyncio
    async def test_no_sl_restore_if_cancel_had_failed(self):
        from backend.api.routes.paper_trading import _close_live_position
        pos, db = _position(), AsyncMock()
        client = _client(cancel_ok=False, close_ok=False, net_qty=4)
        ok = await _close_live_position(client, pos, "TEST", 11.69, db)
        assert ok is False
        assert pos.status == "OPEN"
        assert pos.sl_order_id == "SL1"  # original SL still working


# ---------------------------------------------------------------------------
# Broker positions cache
# ---------------------------------------------------------------------------

class TestBrokerPositionsCache:
    def test_cached_within_ttl_and_stale_kept_on_failure(self, monkeypatch):
        from backend.api.routes import positions as P
        calls = []

        def fake_uncached():
            calls.append(1)
            return ["pos"] if len(calls) == 1 else None

        monkeypatch.setattr(P, "_fetch_broker_positions_uncached", fake_uncached)
        monkeypatch.setattr(P, "_broker_positions_cache", {"at": 0.0, "positions": []})
        clock = [10_000.0]
        monkeypatch.setattr("time.monotonic", lambda: clock[0])

        assert P._fetch_broker_positions() == ["pos"]
        assert P._fetch_broker_positions() == ["pos"]
        assert len(calls) == 1               # second call served from cache
        clock[0] += P.BROKER_POSITIONS_TTL_SECONDS + 1
        assert P._fetch_broker_positions() == ["pos"]  # refresh failed -> stale kept
        assert len(calls) == 2
