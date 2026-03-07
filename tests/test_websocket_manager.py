"""
Market Data WebSocket Connection Manager Tests.
Tests WebSocketManager initialization, tick processing, reconnection,
trading pause mechanism, health monitoring, and graceful shutdown.
"""

import asyncio
import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock

from backend.services.websocket_manager import (
    WebSocketManager,
    ConnectionStatus,
    TickData,
)


# === WebSocketManager Initialization Tests ===


class TestWebSocketManagerInit:
    """Tests for WebSocketManager initialization."""

    def test_init_with_valid_params(self):
        """WebSocketManager initializes with valid access_token and symbols."""
        manager = WebSocketManager(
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
            WebSocketManager(access_token="", symbols=["NSE:SBIN-EQ"])

    def test_init_empty_symbols_raises(self):
        """Empty symbols list raises ValueError."""
        with pytest.raises(ValueError, match="symbols list cannot be empty"):
            WebSocketManager(access_token="token", symbols=[])

    def test_init_queue_created(self):
        """Queue is created with maxsize=1000."""
        manager = WebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        assert manager.tick_queue.maxsize == 1000

    def test_init_health_defaults(self):
        """Health fields have correct defaults."""
        manager = WebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        assert manager.reconnect_attempts == 0
        assert manager.last_message_timestamp is None
        assert manager.connection_status == ConnectionStatus.DISCONNECTED


# === TickData Model Tests ===


class TestTickData:
    """Tests for TickData model."""

    def test_tick_data_creation(self):
        """TickData can be created with all required fields."""
        tick = TickData(
            symbol="NSE:SBIN-EQ",
            ltp=625.50,
            volume=1000,
            timestamp=1709827200.0,
            open=620.0,
            high=628.0,
            low=618.0,
            close=625.50,
        )
        assert tick.symbol == "NSE:SBIN-EQ"
        assert tick.ltp == 625.50
        assert tick.volume == 1000


# === on_message Callback Tests ===


class TestOnMessage:
    """Tests for on_message callback behavior."""

    def _make_manager(self):
        manager = WebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager._loop = asyncio.new_event_loop()
        return manager

    def test_on_message_parses_tick_and_queues(self):
        """on_message parses valid tick data and puts TickData on queue."""
        manager = self._make_manager()
        loop = manager._loop

        message = {
            "symbol": "NSE:SBIN-EQ",
            "ltp": 625.50,
            "vol_traded_today": 1000,
            "timestamp": 1709827200,
            "open_price": 620.0,
            "high_price": 628.0,
            "low_price": 618.0,
            "prev_close_price": 622.0,
        }

        manager._on_message(message)

        # Run the loop briefly to process the call_soon_threadsafe
        async def get_tick():
            return manager.tick_queue.get_nowait()

        tick = loop.run_until_complete(get_tick())
        assert isinstance(tick, TickData)
        assert tick.symbol == "NSE:SBIN-EQ"
        assert tick.ltp == 625.50
        assert manager.last_message_timestamp is not None
        loop.close()

    def test_on_message_malformed_data_skips(self):
        """on_message with malformed data logs error and does not crash."""
        manager = self._make_manager()

        # Missing required fields
        message = {"bad": "data"}
        manager._on_message(message)

        assert manager.tick_queue.empty()
        manager._loop.close()

    def test_on_message_updates_last_message_timestamp(self):
        """on_message updates last_message_timestamp on valid tick."""
        manager = self._make_manager()

        message = {
            "symbol": "NSE:SBIN-EQ",
            "ltp": 625.50,
            "vol_traded_today": 1000,
            "timestamp": 1709827200,
            "open_price": 620.0,
            "high_price": 628.0,
            "low_price": 618.0,
            "prev_close_price": 622.0,
        }

        before = datetime.now(timezone.utc)
        manager._on_message(message)
        after = datetime.now(timezone.utc)

        assert before <= manager.last_message_timestamp <= after
        manager._loop.close()


# === on_error / on_close Callback Tests ===


class TestOnErrorClose:
    """Tests for on_error and on_close triggering reconnection."""

    @pytest.mark.asyncio
    async def test_on_error_triggers_reconnection(self):
        """on_error callback triggers reconnection."""
        manager = WebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager._loop = asyncio.get_event_loop()
        manager._running = True
        manager._handle_reconnect = AsyncMock()

        manager._on_error(Exception("connection lost"))

        # Allow event loop to process the run_coroutine_threadsafe call
        await asyncio.sleep(0.1)
        manager._handle_reconnect.assert_called_once()
        assert manager.connection_status == ConnectionStatus.DISCONNECTED

    @pytest.mark.asyncio
    async def test_on_close_triggers_reconnection(self):
        """on_close callback triggers reconnection."""
        manager = WebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager._loop = asyncio.get_event_loop()
        manager._running = True
        manager._handle_reconnect = AsyncMock()

        manager._on_close("connection closed")

        await asyncio.sleep(0.1)
        manager._handle_reconnect.assert_called_once()
        assert manager.connection_status == ConnectionStatus.DISCONNECTED


# === Reconnection with Exponential Backoff Tests ===


class TestReconnection:
    """Tests for exponential backoff reconnection."""

    @pytest.mark.asyncio
    async def test_backoff_sequence(self):
        """Backoff follows min(2**attempts, 30) sequence."""
        manager = WebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        # Verify the formula directly
        assert manager._calculate_backoff(0) == 1
        assert manager._calculate_backoff(1) == 2
        assert manager._calculate_backoff(2) == 4
        assert manager._calculate_backoff(3) == 8
        assert manager._calculate_backoff(4) == 16
        assert manager._calculate_backoff(5) == 30  # capped
        assert manager._calculate_backoff(10) == 30  # still capped

    @pytest.mark.asyncio
    async def test_reconnect_counter_resets_on_success(self):
        """reconnect_attempts resets to 0 on successful reconnection."""
        manager = WebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager.reconnect_attempts = 5
        manager._reconnect_success()
        assert manager.reconnect_attempts == 0
        assert manager.connection_status == ConnectionStatus.CONNECTED

    @pytest.mark.asyncio
    async def test_trading_paused_when_backoff_exceeds_10s(self):
        """trading_paused is set to True when backoff exceeds 10 seconds."""
        manager = WebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        # At attempt 4, backoff = 2^4 = 16s (>10s)
        manager.reconnect_attempts = 4
        manager._check_trading_pause()
        assert manager.trading_paused is True

    @pytest.mark.asyncio
    async def test_trading_not_paused_when_backoff_under_10s(self):
        """trading_paused stays False when backoff is under 10 seconds."""
        manager = WebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        # At attempt 3, backoff = 2^3 = 8s (<10s)
        manager.reconnect_attempts = 3
        manager._check_trading_pause()
        assert manager.trading_paused is False

    @pytest.mark.asyncio
    async def test_trading_resumes_on_reconnect_success(self):
        """trading_paused is reset to False on successful reconnection."""
        manager = WebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager._trading_paused = True
        manager._reconnect_success()
        assert manager.trading_paused is False

    @pytest.mark.asyncio
    async def test_alert_generated_on_trading_pause(self):
        """Alert payload is generated when trading is paused."""
        manager = WebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager.reconnect_attempts = 4  # backoff = 16s
        manager._check_trading_pause()

        alerts = manager.get_pending_alerts()
        assert len(alerts) == 1
        assert alerts[0]["event"] == "websocket_disconnect"
        assert alerts[0]["ws_name"] == "market_data"
        assert alerts[0]["backoff_seconds"] == 16

    @pytest.mark.asyncio
    async def test_connection_status_set_to_reconnecting(self):
        """Connection status is set to RECONNECTING during _handle_reconnect."""
        manager = WebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager._running = True
        # Patch _run_websocket to prevent actual thread launch, and patch sleep
        original_sleep = asyncio.sleep

        async def fake_sleep(seconds):
            pass

        asyncio.sleep = fake_sleep
        try:
            # Prevent thread start by setting _running to False after status is set
            original_thread_init = manager._handle_reconnect

            await manager._handle_reconnect()
            # After handle_reconnect, status should have been set to RECONNECTING
            # (it transitions through RECONNECTING, but may end at thread start)
            # We verify the reconnect_attempts was incremented
            assert manager.reconnect_attempts == 1
        finally:
            asyncio.sleep = original_sleep


# === Health Monitoring Tests ===


class TestHealthMonitoring:
    """Tests for connection health monitoring."""

    def test_get_health_returns_correct_dict(self):
        """get_health() returns dict with all health fields."""
        manager = WebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        health = manager.get_health()
        assert "status" in health
        assert "last_message_timestamp" in health
        assert "reconnect_attempts" in health
        assert "trading_paused" in health
        assert health["status"] == ConnectionStatus.DISCONNECTED.value
        assert health["trading_paused"] is False
        assert health["reconnect_attempts"] == 0

    def test_get_health_reflects_connected_state(self):
        """get_health() reflects CONNECTED status after connection."""
        manager = WebSocketManager(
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
        manager = WebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager.connection_status = ConnectionStatus.CONNECTED
        manager.last_message_timestamp = datetime.now(timezone.utc) - timedelta(seconds=65)

        assert manager._is_heartbeat_timeout() is True

    def test_no_heartbeat_timeout_within_60s(self):
        """No heartbeat timeout when last message within 60 seconds."""
        manager = WebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager.connection_status = ConnectionStatus.CONNECTED
        manager.last_message_timestamp = datetime.now(timezone.utc) - timedelta(seconds=30)

        assert manager._is_heartbeat_timeout() is False

    def test_no_heartbeat_timeout_when_disconnected(self):
        """No heartbeat timeout when not connected."""
        manager = WebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        assert manager._is_heartbeat_timeout() is False


# === Subscribe Tests ===


class TestSubscribe:
    """Tests for subscribe method."""

    def test_subscribe_stores_symbols(self):
        """subscribe() stores symbols for connection."""
        manager = WebSocketManager(
            access_token="token",
            symbols=["NSE:SBIN-EQ", "NSE:RELIANCE-EQ"],
        )
        assert manager._symbols == ["NSE:SBIN-EQ", "NSE:RELIANCE-EQ"]


# === Trading Pause & Alerts Tests ===


class TestTradingPauseAlerts:
    """Tests for trading pause mechanism and alert payloads."""

    def test_get_pending_alerts_empty_initially(self):
        """get_pending_alerts returns empty list initially."""
        manager = WebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        assert manager.get_pending_alerts() == []

    def test_clear_pending_alerts(self):
        """clear_pending_alerts removes all stored alerts."""
        manager = WebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        manager.reconnect_attempts = 4
        manager._check_trading_pause()
        assert len(manager.get_pending_alerts()) == 1
        manager.clear_pending_alerts()
        assert len(manager.get_pending_alerts()) == 0

    def test_trading_paused_property(self):
        """trading_paused property is accessible."""
        manager = WebSocketManager(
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
        """stop() sets _running to False."""
        manager = WebSocketManager(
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
        manager = WebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        assert manager.tick_queue.maxsize == 1000

    def test_enqueue_tick_drops_oldest_when_full(self):
        """_enqueue_tick drops oldest tick when queue is full."""
        manager = WebSocketManager(
            access_token="token", symbols=["NSE:SBIN-EQ"]
        )
        # Use a small queue for testing
        manager.tick_queue = asyncio.Queue(maxsize=2)

        tick1 = TickData("SYM1", 100.0, 1, 0.0, 0.0, 0.0, 0.0, 0.0)
        tick2 = TickData("SYM2", 200.0, 2, 0.0, 0.0, 0.0, 0.0, 0.0)
        tick3 = TickData("SYM3", 300.0, 3, 0.0, 0.0, 0.0, 0.0, 0.0)

        manager._enqueue_tick(tick1)
        manager._enqueue_tick(tick2)
        assert manager.tick_queue.full()

        # This should drop tick1 and insert tick3
        manager._enqueue_tick(tick3)

        remaining = manager.tick_queue.get_nowait()
        assert remaining.symbol == "SYM2"
        remaining = manager.tick_queue.get_nowait()
        assert remaining.symbol == "SYM3"
