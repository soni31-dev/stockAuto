"""A live position is only ever closed through its own account's FYERS client."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.api.routes import paper_trading as pt
from backend.core.crash_recovery import CrashRecoveryManager
from backend.services import critical_alert
from backend.services.broker_api import OrderResponse
from tests.fake_broker import cancels_show_in_book

pytestmark = pytest.mark.usefixtures("holdings_are_ours")

ACCT_A, ACCT_B = "acct-a", "acct-b"


def _position(account_id, symbol="NSE:IDEA-EQ", **kw):
    base = dict(
        id=1, account_id=account_id, symbol=symbol, timeframe="15M",
        direction="LONG", quantity=4, entry_price=100.0, sl_price=99.0,
        sl_order_id=f"SL-{account_id}", status="OPEN", exit_price=None,
        exit_reason=None, exit_time=None, pnl=None, closed_at=None,
    )
    base.update(kw)
    return SimpleNamespace(**base)


def _client(close_ok=True, message="", ltp=101.0):
    c = MagicMock()
    c.place_order = AsyncMock(return_value=OrderResponse(
        order_id="X1" if close_ok else "", success=close_ok, message=message))
    c.cancel_order = AsyncMock(return_value=OrderResponse(success=True))
    c.modify_order = AsyncMock(return_value=OrderResponse(success=True))
    c._fyers_model.quotes.return_value = {
        "s": "ok", "d": [{"n": "NSE:IDEA-EQ", "v": {"lp": ltp}}]}
    c._fyers_model.positions.return_value = {
        "s": "ok", "netPositions": [{"symbol": "NSE:IDEA-EQ", "netQty": 4}]}
    c._fyers_model.orderbook.return_value = {"s": "ok", "orderBook": [
        {"id": "X1", "status": 2, "filledQty": 4, "tradedPrice": ltp}]}
    # No trade to count: the positions say what a stop-loss may cover.
    c._fyers_model.tradebook.return_value = {"s": "ok", "tradeBook": []}
    return cancels_show_in_book(c)


class _Session:
    dirty = ()
    refresh = AsyncMock()

    def __init__(self, rows):
        self.rows = rows
        self.commit = AsyncMock()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, *_a, **_k):
        result = MagicMock()
        result.scalars.return_value.all.return_value = self.rows
        return result


@pytest.fixture
def world(monkeypatch):
    """Patchable (positions, clients) plus the list of alerts raised."""
    state = SimpleNamespace(positions=[], clients={}, alerts=[])

    async def alert(key, message):
        state.alerts.append(message)

    monkeypatch.setattr(pt, "send_critical_alert", alert)
    monkeypatch.setattr(critical_alert, "send_critical_alert", alert)
    monkeypatch.setattr(pt, "get_async_session", lambda: _Session(state.positions))
    monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: state.clients)
    monkeypatch.setattr(pt, "_get_fyers_client", lambda: None)
    return state


class TestCloseLivePositions:
    async def test_each_position_uses_its_own_account(self, world):
        a, b = _client(), _client()
        world.clients = {ACCT_A: a, ACCT_B: b}
        world.positions = [_position(ACCT_B)]
        assert await pt.close_live_positions("AUTO_SQUAREOFF") == (1, 1)
        b.place_order.assert_awaited_once()
        b.cancel_order.assert_awaited_once_with(f"SL-{ACCT_B}")
        a.place_order.assert_not_called()
        a.cancel_order.assert_not_called()

    async def test_missing_client_never_uses_another_account(self, world):
        a = _client()
        world.clients = {ACCT_A: a}
        pos = _position(ACCT_B)
        world.positions = [pos]
        assert await pt.close_live_positions("AUTO_SQUAREOFF") == (0, 1)
        a.place_order.assert_not_called()
        a.cancel_order.assert_not_called()
        assert a._fyers_model.mock_calls == []
        assert pos.status == "OPEN"
        assert len(world.alerts) == 1 and ACCT_B in world.alerts[0]

    async def test_no_clients_at_all_still_alerts(self, world):
        world.positions = [_position(ACCT_A)]
        assert await pt.close_live_positions("KILL_SWITCH") == (0, 1)
        assert len(world.alerts) == 1

    async def test_expired_token_stays_open_and_alerts(self, world):
        a, b = _client(), _client(close_ok=False, message="token expired")
        world.clients = {ACCT_A: a, ACCT_B: b}
        pos = _position(ACCT_B)
        world.positions = [pos]
        assert await pt.close_live_positions("AUTO_SQUAREOFF") == (0, 1)
        assert pos.status == "OPEN"
        assert any("token expired" in m for m in world.alerts)
        a.place_order.assert_not_called()

    async def test_one_bad_account_does_not_block_the_other(self, world):
        b = _client()
        world.clients = {ACCT_B: b}
        bad, good = _position(ACCT_A), _position(ACCT_B, id=2)
        world.positions = [bad, good]
        assert await pt.close_live_positions("AUTO_SQUAREOFF") == (1, 2)
        assert (bad.status, good.status) == ("OPEN", "CLOSED")


async def test_squareoff_with_no_authenticated_account_alerts(world, monkeypatch):
    """Used to return silently, leaving live positions open past 15:20."""
    class NoPaper(_Session):
        async def execute(self, query, *a):
            rows = [] if "paper_positions" in str(query) else self.rows
            result = MagicMock()
            result.scalars.return_value.all.return_value = rows
            return result

    world.positions = [_position(ACCT_A)]
    monkeypatch.setattr(pt, "get_async_session", lambda: NoPaper(world.positions))
    await pt._execute_auto_squareoff()
    assert len(world.alerts) == 1
    assert world.positions[0].status == "OPEN"


async def test_scan_without_any_client_alerts_open_live_positions(world):
    world.positions = [_position(ACCT_A)]
    await pt._execute_paper_scan()
    assert len(world.alerts) == 1


def test_no_close_path_picks_an_arbitrary_client():
    """Guards every module that can place an exit order."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "backend"
    for rel in ("api/routes/paper_trading.py", "main.py", "api/routes/accounts.py",
                "core/crash_recovery.py"):
        assert "next(iter(all_live_clients.values())" not in (root / rel).read_text()
        assert "next(iter(clients.values())" not in (root / rel).read_text()


class TestNoReversePosition:
    """Closing after the SL already executed must not open the opposite side."""

    async def test_filled_sl_sends_no_close_order(self, world):
        c = _client()
        c.cancel_order.return_value = OrderResponse(success=False, message="already traded")
        c._fyers_model.orderbook.return_value = {"s": "ok", "orderBook": [
            {"id": f"SL-{ACCT_A}", "status": 2, "filledQty": 4, "tradedPrice": 98.9}]}
        pos, db = _position(ACCT_A), AsyncMock()
        assert await pt._close_live_position(c, pos, "STOP_LOSS", 99.0, db) is True
        c.place_order.assert_not_called()
        assert pos.status == "CLOSED" and pos.exit_price == 98.9
        assert pos.pnl == pytest.approx(-4.4)

    async def test_flat_at_broker_sends_no_close_order(self, world):
        c = _client()
        c.cancel_order.return_value = OrderResponse(success=False)
        c._fyers_model.positions.return_value = {"s": "ok", "netPositions": [
            {"symbol": "NSE:IDEA-EQ", "netQty": 0}]}      # listed, and closed
        pos = _position(ACCT_A)
        assert await pt._close_live_position(c, pos, "STOP_LOSS", 99.0, AsyncMock()) is True
        c.place_order.assert_not_called()

    async def test_dead_sl_does_not_block_the_close(self, world):
        """Rejected/cancelled SLs can't be cancelled again; closing is safe."""
        for status in (1, 5, 7):
            c = _client()
            c.cancel_order.return_value = OrderResponse(success=False)
            c._fyers_model.orderbook.return_value = {"s": "ok", "orderBook": [
                {"id": f"SL-{ACCT_A}", "filledQty": 0, "status": status},
                {"id": "X1", "filledQty": 4, "tradedPrice": 101.0, "status": 2}]}
            pos = _position(ACCT_A)
            assert await pt._close_live_position(c, pos, "TARGET_2R", 101.0, AsyncMock()) is True
            c.place_order.assert_awaited_once()

    async def test_opposite_side_at_broker_sends_nothing(self, world):
        c = _client()
        c._fyers_model.positions.return_value = {"s": "ok", "netPositions": [
            {"symbol": "NSE:IDEA-EQ", "netQty": -4}]}
        assert await pt._close_live_position(c, _position(ACCT_A), "X", 101.0, AsyncMock()) is False
        c.place_order.assert_not_called()
        c.cancel_order.assert_not_called()
        assert len(world.alerts) == 1


class TestCloseOrderFill:
    """An accepted close order isn't a filled one."""

    def _setup(self, monkeypatch, status, filled):
        monkeypatch.setattr(pt, "_CLOSE_FILL_POLL_SECONDS", 0)
        c = _client()
        c._fyers_model.orderbook.return_value = {"s": "ok", "orderBook": [
            {"id": "X1", "filledQty": filled, "tradedPrice": 101.0, "status": status}]}
        return c, _position(ACCT_A, sl_order_id=None)

    async def test_filled(self, world, monkeypatch):
        c, pos = self._setup(monkeypatch, 2, 4)
        assert await pt._close_live_position(c, pos, "X", 100.0, AsyncMock()) is True
        assert (pos.status, pos.exit_price) == ("CLOSED", 101.0)

    async def test_pending_is_not_closed_and_is_cancelled_before_a_retry(self, world, monkeypatch):
        c, pos = self._setup(monkeypatch, 6, 1)
        assert await pt._close_live_position(c, pos, "X", 100.0, AsyncMock()) is False
        assert (pos.status, pos.sl_order_id) == ("OPEN", "X1")
        assert len(world.alerts) == 1

        # Retry: X1 cancels with 1 filled, so 3 are left.
        c._fyers_model.positions.return_value["netPositions"][0]["netQty"] = 3
        c.place_order.return_value = OrderResponse(order_id="X2", success=True)
        c._fyers_model.orderbook.return_value["orderBook"].append(
            {"id": "X2", "filledQty": 3, "tradedPrice": 101.0, "status": 2})
        assert await pt._close_live_position(c, pos, "X", 101.0, AsyncMock()) is True
        c.cancel_order.assert_awaited_with("X1")
        assert c.place_order.call_args.args[0]["qty"] == 3
        assert (pos.quantity, pos.pnl) == (4, 4.0)

    async def test_rejected_after_acceptance_stays_open_and_protected(self, world, monkeypatch):
        c, pos = self._setup(monkeypatch, 5, 1)
        assert await pt._close_live_position(c, pos, "X", 100.0, AsyncMock()) is False
        sl = c.place_order.call_args.args[0]
        assert (sl["type"], sl["qty"]) == (3, 3)      # SL for what's left
        assert (pos.status, pos.quantity) == ("OPEN", 3)


class TestPartialStopFill:
    """Codex review: a partly filled SL is not a flat position."""

    def _setup(self, direction="LONG", filled=1, cancel_ok=True, net=3):
        c = _client()
        c.cancel_order.return_value = OrderResponse(success=cancel_ok)
        book = [{"id": f"SL-{ACCT_A}", "filledQty": filled, "tradedPrice": 99.0},
                {"id": "X1", "filledQty": 4 - filled, "tradedPrice": 103.0}]
        c._fyers_model.orderbook.return_value = {"s": "ok", "orderBook": book}
        c._fyers_model.positions.return_value = {"s": "ok", "netPositions": [
            {"symbol": "NSE:IDEA-EQ", "netQty": net}]}
        return c, _position(ACCT_A, direction=direction)

    @pytest.mark.parametrize("direction,side,pnl", [("LONG", -1, 8.0), ("SHORT", 1, -8.0)])
    async def test_cancelled_closes_only_the_remainder(self, world, direction, side, pnl):
        c, pos = self._setup(direction, net=3 if direction == "LONG" else -3)
        assert await pt._close_live_position(c, pos, "TARGET_2R", 103.0, AsyncMock()) is True
        payload = c.place_order.call_args.args[0]
        assert (payload["qty"], payload["side"]) == (3, side)
        # Whole trade booked: 1 @ 99 and 3 @ 103 -> average 102 against 100.
        assert (pos.quantity, pos.exit_price, pos.pnl) == (4, 102.0, pnl)

    @pytest.mark.parametrize("direction", ["LONG", "SHORT"])
    async def test_not_cancellable_sends_nothing_and_alerts(self, world, direction):
        c, pos = self._setup(direction, cancel_ok=False)
        assert await pt._close_live_position(c, pos, "STOP_LOSS", 99.0, AsyncMock()) is False
        c.place_order.assert_not_called()
        assert pos.status == "OPEN" and len(world.alerts) == 1

    async def test_failed_close_protects_and_later_closes_only_the_remainder(self, world):
        c, pos = self._setup()
        ok, bad = OrderResponse(order_id="NEW-SL", success=True), OrderResponse(success=False)
        c.place_order.side_effect = [bad, ok]   # close rejected, SL re-placed
        assert await pt._close_live_position(c, pos, "TARGET_2R", 103.0, AsyncMock()) is False
        assert c.place_order.call_args.args[0]["qty"] == 3
        assert (pos.status, pos.quantity, pos.sl_order_id) == ("OPEN", 3, "NEW-SL")

        c.place_order.reset_mock(side_effect=True)
        c.place_order.return_value = OrderResponse(order_id="X1", success=True)
        assert await pt._close_live_position(c, pos, "AUTO_SQUAREOFF", 103.0, AsyncMock()) is True
        assert c.place_order.call_args.args[0]["qty"] == 3
        assert (pos.quantity, pos.pnl) == (4, 8.0)

    async def test_unknown_state_sends_nothing(self, world):
        c, pos = self._setup(cancel_ok=False)
        c._fyers_model.orderbook.return_value = {"s": "error"}
        c._fyers_model.positions.return_value = {"s": "error"}
        assert await pt._close_live_position(c, pos, "STOP_LOSS", 99.0, AsyncMock()) is False
        c.place_order.assert_not_called()
        assert len(world.alerts) == 1

    async def test_position_closed_by_hand_is_not_reopened(self, world):
        """SL cancels fine, but the user already exited in the FYERS app."""
        c, pos = self._setup(filled=0, net=0)
        assert await pt._close_live_position(c, pos, "AUTO_SQUAREOFF", 101.0, AsyncMock()) is True
        c.place_order.assert_not_called()


class TestCrashRecovery:
    async def test_unreadable_broker_does_not_close_positions(self, world):
        """A failed fetch used to look like 'flat' and mark live rows CLOSED."""
        client = _client()
        client._fyers_model.positions.return_value = {"s": "error", "message": "token expired"}
        pos = _position(ACCT_A)
        session = _Session([pos])
        summary = await CrashRecoveryManager().run_startup_recovery(
            [ACCT_A], session, {ACCT_A: client})
        assert pos.status == "OPEN"
        assert "skipped" in summary[ACCT_A]
        assert len(world.alerts) == 1


class TestCriticalAlert:
    async def test_never_raises_and_dedupes(self, monkeypatch):
        sent = []

        class FakeTelegram:
            def __init__(self, *a): ...
            async def send_alert(self, m):
                sent.append(m)
                raise RuntimeError("network down")

        s = SimpleNamespace(telegram_bot_token="t", telegram_chat_id="c",
                            discord_webhook_url=None)
        monkeypatch.setattr("backend.core.config.get_settings", lambda: s)
        monkeypatch.setattr("backend.services.notification.TelegramAlerter", FakeTelegram)
        monkeypatch.setattr(critical_alert, "_last_sent", {})
        await critical_alert.send_critical_alert("k", "boom")
        await critical_alert.send_critical_alert("k", "boom")
        assert sent == ["boom"]
