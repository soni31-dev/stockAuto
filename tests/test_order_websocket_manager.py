"""
Order Updates WebSocket Manager Tests.
Tests OrderWebSocketManager initialization, order update parsing, reconnection,
REST fallback, health monitoring, alerts, and graceful shutdown.
"""

import asyncio
import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock

from backend.services.order_websocket_manager import (
    OrderWebSocketManager,
    OrderUpdate,
)
from backend.services.websocket_manager import ConnectionStatus


# === Initialization Tests ===


class TestOrderWebSocketManagerInit:
    """Tests for OrderWebSocketManager initialization."""

    def test_init_with_valid_params(self):
        """OrderWebSocketManager initializes with valid access_token and symbols."""
        manager = OrderWebSocketManager(
            access_token="valid_token",
            symbols=["NSE:SBIN-EQ", "NSE:RELIANCE-EQ"],
        )
        assert manager._access_token == "valid_token"
        assert manager._symbols == ["NSE:SBIN-EQ", "NSE:RELIANCE-EQ"]
        assert manager.connection_status == ConnectionStatus.DISCONNECTED
        assert manager.fallback_active is False

    def test_init_empty_access_token_raises(self):
        """Empty access_token raises ValueError."""
        with pytest.raises(ValueError, match="access_token cannot be empty"):
            OrderWebSocketManager(access_token="", symbols=["NSE:SBIN-EQ"])

    def test_init_empty_symbols_raises(self):
        """Empty symbols list raises ValueError."""
        with pytest.raises(ValueError, match="symbols list cannot be empty"):
            OrderWebSocketManager(access_token="token", symbols=[])

    def test_init_queue_created(self):
        """Queue is created with maxsize=1000."""
        manager = OrderWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        assert manager.order_queue.maxsize == 1000

    def test_init_health_defaults(self):
        """Health fields have correct defaults."""
        manager = OrderWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        assert manager.reconnect_attempts == 0
        assert manager.last_message_timestamp is None
        assert manager.connection_status == ConnectionStatus.DISCONNECTED

    def test_init_no_trading_paused(self):
        """WS-3 does NOT have trading_paused — uses fallback_active instead."""
        manager = OrderWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        assert manager.fallback_active is False
        assert not hasattr(manager, '_trading_paused')


# === OrderUpdate Model Tests ===


class TestOrderUpdateModel:
    """Tests for OrderUpdate dataclass."""

    def test_order_update_creation(self):
        """OrderUpdate can be created with all fields."""
        order = OrderUpdate(
            order_id="O12345",
            symbol="NSE:SBIN-EQ",
            status="filled",
            filled_quantity=100,
            average_price=625.50,
            timestamp=1709827200.0,
            message="Order filled successfully",
        )
        assert order.order_id == "O12345"
        assert order.symbol == "NSE:SBIN-EQ"
        assert order.status == "filled"
        assert order.filled_quantity == 100
        assert order.average_price == 625.50
        assert order.message == "Order filled successfully"

    def test_order_update_default_message(self):
        """OrderUpdate message defaults to empty string."""
        order = OrderUpdate(
            order_id="O12345",
            symbol="NSE:SBIN-EQ",
            status="pending",
            filled_quantity=0,
            average_price=0.0,
            timestamp=1709827200.0,
        )
        assert order.message == ""


# === on_message Tests ===


class TestOnMessage:
    """Tests for _on_message callback behavior."""

    def _make_manager(self):
        manager = OrderWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager._loop = asyncio.new_event_loop()
        return manager

    def _make_order_message(self, symbol="NSE:SBIN-EQ", status="filled"):
        """Create a valid FyersDataSocket order update message."""
        return {
            "id": "O12345",
            "symbol": symbol,
            "status": status,
            "filledQty": 100,
            "tradedPrice": 625.50,
            "timestamp": 1709827200,
            "message": "Order filled",
        }

    def test_on_message_parses_order_and_queues(self):
        """_on_message parses valid order data and puts OrderUpdate on queue."""
        manager = self._make_manager()
        loop = manager._loop
        message = self._make_order_message()

        manager._on_message(message)

        async def get_order():
            return manager.order_queue.get_nowait()

        order = loop.run_until_complete(get_order())
        assert isinstance(order, OrderUpdate)
        assert order.order_id == "O12345"
        assert order.symbol == "NSE:SBIN-EQ"
        assert order.status == "filled"
        assert order.filled_quantity == 100
        assert order.average_price == 625.50
        loop.close()

    def test_on_message_malformed_data_skips(self):
        """_on_message with malformed data logs error and does not crash."""
        manager = self._make_manager()
        message = {"bad": "data"}
        manager._on_message(message)
        assert manager.order_queue.empty()
        manager._loop.close()

    def test_on_message_missing_status_skips(self):
        """_on_message with missing individual required field skips."""
        manager = self._make_manager()
        # Has id and symbol but missing status
        manager._on_message({"id": "O1", "symbol": "NSE:SBIN-EQ"})
        assert manager.order_queue.empty()
        # Has id and status but missing symbol
        manager._on_message({"id": "O1", "status": "filled"})
        assert manager.order_queue.empty()
        # Has symbol and status but missing id
        manager._on_message({"symbol": "NSE:SBIN-EQ", "status": "filled"})
        assert manager.order_queue.empty()
        manager._loop.close()

    def test_on_message_minimal_valid_message(self):
        """_on_message with only required fields uses defaults for optional."""
        manager = self._make_manager()
        loop = manager._loop
        message = {"id": "O999", "symbol": "NSE:SBIN-EQ", "status": "pending"}

        manager._on_message(message)

        async def get_order():
            return manager.order_queue.get_nowait()

        order = loop.run_until_complete(get_order())
        assert order.order_id == "O999"
        assert order.status == "pending"
        assert order.filled_quantity == 0
        assert order.average_price == 0.0
        assert order.message == ""
        loop.close()

    def test_on_message_non_dict_skips(self):
        """_on_message with non-dict input logs warning and skips."""
        manager = self._make_manager()
        manager._on_message("not a dict")
        assert manager.order_queue.empty()
        manager._on_message(12345)
        assert manager.order_queue.empty()
        manager._loop.close()

    def test_on_message_updates_last_message_timestamp(self):
        """_on_message updates last_message_timestamp on valid order."""
        manager = self._make_manager()
        message = self._make_order_message()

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
        manager = OrderWebSocketManager(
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
        manager = OrderWebSocketManager(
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
        manager = OrderWebSocketManager(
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
        manager = OrderWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager.reconnect_attempts = 5
        manager._reconnect_success()
        assert manager.reconnect_attempts == 0
        assert manager.connection_status == ConnectionStatus.CONNECTED

    @pytest.mark.asyncio
    async def test_no_trading_paused_on_disconnect(self):
        """WS-3 does NOT pause trading — fallback_active is used instead."""
        manager = OrderWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager._check_alert_threshold(16)  # 16s > 10s
        assert not hasattr(manager, '_trading_paused')
        assert manager.fallback_active is True

    @pytest.mark.asyncio
    async def test_fallback_active_when_backoff_exceeds_10s(self):
        """fallback_active set to True when backoff exceeds 10 seconds."""
        manager = OrderWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager._check_alert_threshold(16)  # 16s > 10s threshold
        assert manager.fallback_active is True

    @pytest.mark.asyncio
    async def test_fallback_not_active_when_backoff_under_10s(self):
        """fallback_active stays False when backoff under 10 seconds."""
        manager = OrderWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager._check_alert_threshold(8)  # 8s <= 10s threshold
        assert manager.fallback_active is False

    @pytest.mark.asyncio
    async def test_fallback_resets_on_reconnect_success(self):
        """fallback_active reset to False on successful reconnection."""
        manager = OrderWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager._fallback_active = True
        manager._reconnect_success()
        assert manager.fallback_active is False

    @pytest.mark.asyncio
    async def test_alert_generated_when_backoff_exceeds_10s(self):
        """Alert payload generated with ws_name='orders' when backoff >10s."""
        manager = OrderWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager.reconnect_attempts = 4
        manager._check_alert_threshold(16)

        alerts = manager.get_pending_alerts()
        assert len(alerts) == 1
        assert alerts[0]["event"] == "websocket_disconnect"
        assert alerts[0]["ws_name"] == "orders"
        assert alerts[0]["backoff_seconds"] == 16


# === Health Monitoring Tests ===


class TestHealthMonitoring:
    """Tests for connection health monitoring."""

    def test_get_health_returns_correct_dict(self):
        """get_health() returns dict with all health fields."""
        manager = OrderWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        health = manager.get_health()
        assert health["status"] == ConnectionStatus.DISCONNECTED.value
        assert health["fallback_active"] is False
        assert health["reconnect_attempts"] == 0
        assert "last_message_timestamp" in health

    def test_get_health_reflects_connected_state(self):
        """get_health() reflects CONNECTED status."""
        manager = OrderWebSocketManager(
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
        manager = OrderWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager.connection_status = ConnectionStatus.CONNECTED
        manager.last_message_timestamp = datetime.now(timezone.utc) - timedelta(seconds=65)
        assert manager._is_heartbeat_timeout() is True

    def test_no_heartbeat_timeout_within_60s(self):
        """No heartbeat timeout when last message within 60 seconds."""
        manager = OrderWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager.connection_status = ConnectionStatus.CONNECTED
        manager.last_message_timestamp = datetime.now(timezone.utc) - timedelta(seconds=30)
        assert manager._is_heartbeat_timeout() is False

    def test_no_heartbeat_timeout_when_disconnected(self):
        """No heartbeat timeout when not connected."""
        manager = OrderWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        assert manager._is_heartbeat_timeout() is False


# === Alert Tests ===


class TestAlerts:
    """Tests for alert mechanism."""

    def test_get_pending_alerts_empty_initially(self):
        """get_pending_alerts returns empty list initially."""
        manager = OrderWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        assert manager.get_pending_alerts() == []

    def test_clear_pending_alerts(self):
        """clear_pending_alerts removes all stored alerts."""
        manager = OrderWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager._check_alert_threshold(16)
        assert len(manager.get_pending_alerts()) == 1
        manager.clear_pending_alerts()
        assert len(manager.get_pending_alerts()) == 0


# === Stop / Shutdown Tests ===


class TestStopShutdown:
    """Tests for graceful shutdown."""

    @pytest.mark.asyncio
    async def test_stop_sets_running_false(self):
        """stop() sets _running to False and status to DISCONNECTED."""
        manager = OrderWebSocketManager(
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
        manager = OrderWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        assert manager.order_queue.maxsize == 1000

    def test_enqueue_order_drops_oldest_when_full(self):
        """_enqueue_order drops oldest when queue is full."""
        manager = OrderWebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager.order_queue = asyncio.Queue(maxsize=2)

        o1 = OrderUpdate("O1", "SYM1", "filled", 100, 100.0, 0.0)
        o2 = OrderUpdate("O2", "SYM2", "filled", 200, 200.0, 0.0)
        o3 = OrderUpdate("O3", "SYM3", "filled", 300, 300.0, 0.0)

        manager._enqueue_order(o1)
        manager._enqueue_order(o2)
        assert manager.order_queue.full()

        manager._enqueue_order(o3)

        remaining = manager.order_queue.get_nowait()
        assert remaining.order_id == "O2"
        remaining = manager.order_queue.get_nowait()
        assert remaining.order_id == "O3"
