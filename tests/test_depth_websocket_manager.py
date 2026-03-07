"""
Market Depth WebSocket Manager Tests.
Tests DepthWebSocketManager initialization, depth data parsing, reconnection,
trading pause, health monitoring, dynamic subscriptions, and graceful shutdown.
"""

import asyncio
import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock

from backend.services.depth_websocket_manager import (
    DepthWebSocketManager,
    DepthData,
    DepthLevel,
)
from backend.services.websocket_manager import ConnectionStatus


# === Initialization Tests ===


class TestDepthWebSocketManagerInit:
    """Tests for DepthWebSocketManager initialization."""

    def test_init_with_valid_params(self):
        """DepthWebSocketManager initializes with valid access_token and symbols."""
        manager = DepthWebSocketManager(
            access_token="valid_token",
            symbols=["NSE:SBIN-EQ", "NSE:RELIANCE-EQ"],
        )
        assert manager._access_token == "valid_token"
        assert manager._symbols == ["NSE:SBIN-EQ", "NSE:RELIANCE-EQ"]
        assert manager.connection_status == ConnectionStatus.DISCONNECTED
        assert manager.trading_paused is False

    def test_init_empty_access_token_raises(self):
        """Empty access_token raises ValueError."""
        with pytest.raises(ValueError, match="access_token cannot be empty"):
            DepthWebSocketManager(access_token="", symbols=["NSE:SBIN-EQ"])

    def test_init_empty_symbols_raises(self):
        """Empty symbols list raises ValueError."""
        with pytest.raises(ValueError, match="symbols list cannot be empty"):
            DepthWebSocketManager(access_token="token", symbols=[])

    def test_init_queue_created(self):
        """Queue is created with maxsize=1000."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        assert manager.depth_queue.maxsize == 1000

    def test_init_health_defaults(self):
        """Health fields have correct defaults."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        assert manager.reconnect_attempts == 0
        assert manager.last_message_timestamp is None
        assert manager.connection_status == ConnectionStatus.DISCONNECTED

    def test_init_active_symbols_populated(self):
        """Active symbols set populated from constructor."""
        manager = DepthWebSocketManager(
            access_token="token",
            symbols=["NSE:SBIN-EQ", "NSE:RELIANCE-EQ"],
        )
        assert manager._active_symbols == {"NSE:SBIN-EQ", "NSE:RELIANCE-EQ"}


# === DepthData / DepthLevel Model Tests ===


class TestDepthModels:
    """Tests for DepthData and DepthLevel models."""

    def test_depth_level_creation(self):
        """DepthLevel can be created with price and quantity."""
        level = DepthLevel(price=625.50, quantity=1000)
        assert level.price == 625.50
        assert level.quantity == 1000

    def test_depth_data_creation(self):
        """DepthData can be created with 5-level bids and asks."""
        bids = [DepthLevel(price=625.0 - i, quantity=100 * (i + 1)) for i in range(5)]
        asks = [DepthLevel(price=626.0 + i, quantity=100 * (i + 1)) for i in range(5)]
        depth = DepthData(
            symbol="NSE:SBIN-EQ",
            timestamp=1709827200.0,
            bids=bids,
            asks=asks,
        )
        assert depth.symbol == "NSE:SBIN-EQ"
        assert len(depth.bids) == 5
        assert len(depth.asks) == 5
        assert depth.bids[0].price == 625.0
        assert depth.asks[0].price == 626.0


# === on_message Tests ===


class TestOnMessage:
    """Tests for _on_message callback behavior."""

    def _make_manager(self):
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager._loop = asyncio.new_event_loop()
        return manager

    def _make_depth_message(self, symbol="NSE:SBIN-EQ"):
        """Create a valid FyersDataSocket depth message."""
        return {
            "symbol": symbol,
            "timestamp": 1709827200,
            "bidQty1": 100, "bidPrice1": 625.0,
            "bidQty2": 200, "bidPrice2": 624.0,
            "bidQty3": 300, "bidPrice3": 623.0,
            "bidQty4": 400, "bidPrice4": 622.0,
            "bidQty5": 500, "bidPrice5": 621.0,
            "askQty1": 150, "askPrice1": 626.0,
            "askQty2": 250, "askPrice2": 627.0,
            "askQty3": 350, "askPrice3": 628.0,
            "askQty4": 450, "askPrice4": 629.0,
            "askQty5": 550, "askPrice5": 630.0,
        }

    def test_on_message_parses_depth_and_queues(self):
        """_on_message parses valid depth data and puts DepthData on queue."""
        manager = self._make_manager()
        loop = manager._loop
        message = self._make_depth_message()

        manager._on_message(message)

        async def get_depth():
            return manager.depth_queue.get_nowait()

        depth = loop.run_until_complete(get_depth())
        assert isinstance(depth, DepthData)
        assert depth.symbol == "NSE:SBIN-EQ"
        assert len(depth.bids) == 5
        assert len(depth.asks) == 5
        assert depth.bids[0].price == 625.0
        assert depth.bids[0].quantity == 100
        assert depth.asks[0].price == 626.0
        assert depth.asks[0].quantity == 150
        loop.close()

    def test_on_message_malformed_data_skips(self):
        """_on_message with malformed data logs error and does not crash."""
        manager = self._make_manager()
        message = {"bad": "data"}
        manager._on_message(message)
        assert manager.depth_queue.empty()
        manager._loop.close()

    def test_on_message_non_dict_skips(self):
        """_on_message with non-dict input logs warning and skips."""
        manager = self._make_manager()
        manager._on_message("not a dict")
        assert manager.depth_queue.empty()
        manager._on_message(12345)
        assert manager.depth_queue.empty()
        manager._loop.close()

    def test_on_message_updates_last_message_timestamp(self):
        """_on_message updates last_message_timestamp on valid depth."""
        manager = self._make_manager()
        message = self._make_depth_message()

        before = datetime.now(timezone.utc)
        manager._on_message(message)
        after = datetime.now(timezone.utc)

        assert before <= manager.last_message_timestamp <= after
        manager._loop.close()


# === on_error / on_close Tests ===


class TestOnErrorClose:
    """Tests for on_error and on_close triggering reconnection."""

    @pytest.mark.asyncio
    async def test_on_error_triggers_reconnection(self):
        """_on_error callback triggers reconnection."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager._loop = asyncio.get_event_loop()
        manager._running = True
        manager._handle_reconnect = AsyncMock()

        manager._on_error(Exception("connection lost"))

        await asyncio.sleep(0.1)
        manager._handle_reconnect.assert_called_once()
        assert manager.connection_status == ConnectionStatus.DISCONNECTED

    @pytest.mark.asyncio
    async def test_on_close_triggers_reconnection(self):
        """_on_close callback triggers reconnection."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager._loop = asyncio.get_event_loop()
        manager._running = True
        manager._handle_reconnect = AsyncMock()

        manager._on_close("connection closed")

        await asyncio.sleep(0.1)
        manager._handle_reconnect.assert_called_once()
        assert manager.connection_status == ConnectionStatus.DISCONNECTED


# === Reconnection Tests ===


class TestReconnection:
    """Tests for exponential backoff reconnection."""

    @pytest.mark.asyncio
    async def test_backoff_sequence(self):
        """Backoff follows min(2**attempts, 30) sequence."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        assert manager._calculate_backoff(0) == 1
        assert manager._calculate_backoff(1) == 2
        assert manager._calculate_backoff(2) == 4
        assert manager._calculate_backoff(3) == 8
        assert manager._calculate_backoff(4) == 16
        assert manager._calculate_backoff(5) == 30  # capped
        assert manager._calculate_backoff(10) == 30  # still capped

    @pytest.mark.asyncio
    async def test_reconnect_counter_resets_on_success(self):
        """reconnect_attempts resets to 0 on _reconnect_success()."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager.reconnect_attempts = 5
        manager._reconnect_success()
        assert manager.reconnect_attempts == 0
        assert manager.connection_status == ConnectionStatus.CONNECTED

    @pytest.mark.asyncio
    async def test_trading_paused_when_backoff_exceeds_10s(self):
        """trading_paused set to True when backoff exceeds 10 seconds."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager._check_trading_pause(16)  # 16s > 10s threshold
        assert manager.trading_paused is True

    @pytest.mark.asyncio
    async def test_trading_not_paused_when_backoff_under_10s(self):
        """trading_paused stays False when backoff under 10 seconds."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager._check_trading_pause(8)  # 8s <= 10s threshold
        assert manager.trading_paused is False

    @pytest.mark.asyncio
    async def test_trading_resumes_on_reconnect_success(self):
        """trading_paused reset to False on successful reconnection."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager._trading_paused = True
        manager._reconnect_success()
        assert manager.trading_paused is False

    @pytest.mark.asyncio
    async def test_alert_generated_on_trading_pause(self):
        """Alert payload generated with ws_name='depth' when trading paused."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager.reconnect_attempts = 4
        manager._check_trading_pause(16)

        alerts = manager.get_pending_alerts()
        assert len(alerts) == 1
        assert alerts[0]["event"] == "websocket_disconnect"
        assert alerts[0]["ws_name"] == "depth"
        assert alerts[0]["backoff_seconds"] == 16


# === Health Monitoring Tests ===


class TestHealthMonitoring:
    """Tests for connection health monitoring."""

    def test_get_health_returns_correct_dict(self):
        """get_health() returns dict with all health fields."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        health = manager.get_health()
        assert health["status"] == ConnectionStatus.DISCONNECTED.value
        assert health["trading_paused"] is False
        assert health["reconnect_attempts"] == 0
        assert health["active_symbols"] == 1
        assert "last_message_timestamp" in health

    def test_get_health_reflects_connected_state(self):
        """get_health() reflects CONNECTED status."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager.connection_status = ConnectionStatus.CONNECTED
        now = datetime.now(timezone.utc)
        manager.last_message_timestamp = now

        health = manager.get_health()
        assert health["status"] == ConnectionStatus.CONNECTED.value
        assert health["last_message_timestamp"] == now.isoformat()

    def test_heartbeat_timeout_detection(self):
        """Heartbeat timeout detected when no message for >60 seconds."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager.connection_status = ConnectionStatus.CONNECTED
        manager.last_message_timestamp = datetime.now(timezone.utc) - timedelta(seconds=65)
        assert manager._is_heartbeat_timeout() is True

    def test_no_heartbeat_timeout_within_60s(self):
        """No heartbeat timeout when last message within 60 seconds."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager.connection_status = ConnectionStatus.CONNECTED
        manager.last_message_timestamp = datetime.now(timezone.utc) - timedelta(seconds=30)
        assert manager._is_heartbeat_timeout() is False

    def test_no_heartbeat_timeout_when_disconnected(self):
        """No heartbeat timeout when not connected."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        assert manager._is_heartbeat_timeout() is False


# === Dynamic Subscription Tests ===


class TestDynamicSubscription:
    """Tests for subscribe/unsubscribe symbol management."""

    def test_subscribe_symbol_adds_to_active(self):
        """subscribe_symbol() adds symbol to active set."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager.subscribe_symbol("NSE:RELIANCE-EQ")
        assert "NSE:RELIANCE-EQ" in manager._active_symbols

    def test_unsubscribe_symbol_removes_from_active(self):
        """unsubscribe_symbol() removes symbol from active set."""
        manager = DepthWebSocketManager(
            access_token="token",
            symbols=["NSE:SBIN-EQ", "NSE:RELIANCE-EQ"],
        )
        manager.unsubscribe_symbol("NSE:RELIANCE-EQ")
        assert "NSE:RELIANCE-EQ" not in manager._active_symbols
        assert "NSE:SBIN-EQ" in manager._active_symbols

    def test_unsubscribe_nonexistent_symbol_no_error(self):
        """unsubscribe_symbol() for non-subscribed symbol does not error."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager.unsubscribe_symbol("NSE:NONEXIST-EQ")  # Should not raise


# === Trading Pause & Alerts Tests ===


class TestTradingPauseAlerts:
    """Tests for trading pause mechanism and alert payloads."""

    def test_get_pending_alerts_empty_initially(self):
        """get_pending_alerts returns empty list initially."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        assert manager.get_pending_alerts() == []

    def test_clear_pending_alerts(self):
        """clear_pending_alerts removes all stored alerts."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager._check_trading_pause(16)
        assert len(manager.get_pending_alerts()) == 1
        manager.clear_pending_alerts()
        assert len(manager.get_pending_alerts()) == 0

    def test_trading_paused_property(self):
        """trading_paused property is accessible."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        assert manager.trading_paused is False
        manager._trading_paused = True
        assert manager.trading_paused is True


# === Stop / Shutdown Tests ===


class TestStopShutdown:
    """Tests for graceful shutdown."""

    @pytest.mark.asyncio
    async def test_stop_sets_running_false(self):
        """stop() sets _running to False and status to DISCONNECTED."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager._running = True
        await manager.stop()
        assert manager._running is False
        assert manager.connection_status == ConnectionStatus.DISCONNECTED


# === Queue Backpressure Tests ===


class TestQueueBackpressure:
    """Tests for queue behavior when full."""

    def test_queue_maxsize_is_1000(self):
        """Queue maxsize is 1000."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        assert manager.depth_queue.maxsize == 1000

    def test_enqueue_depth_drops_oldest_when_full(self):
        """_enqueue_depth drops oldest when queue is full."""
        manager = DepthWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager.depth_queue = asyncio.Queue(maxsize=2)

        bids = [DepthLevel(price=100.0, quantity=10) for _ in range(5)]
        asks = [DepthLevel(price=101.0, quantity=10) for _ in range(5)]

        d1 = DepthData("SYM1", 0.0, bids, asks)
        d2 = DepthData("SYM2", 0.0, bids, asks)
        d3 = DepthData("SYM3", 0.0, bids, asks)

        manager._enqueue_depth(d1)
        manager._enqueue_depth(d2)
        assert manager.depth_queue.full()

        manager._enqueue_depth(d3)

        remaining = manager.depth_queue.get_nowait()
        assert remaining.symbol == "SYM2"
        remaining = manager.depth_queue.get_nowait()
        assert remaining.symbol == "SYM3"
