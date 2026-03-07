"""
Market Data WebSocket Connection Manager.
Manages real-time tick data via FyersDataSocket with automatic reconnection,
exponential backoff, trading pause on prolonged disconnect, and health monitoring.
"""

import asyncio
import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

logger = logging.getLogger(__name__)


class ConnectionStatus(str, Enum):
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    RECONNECTING = "reconnecting"


@dataclass
class TickData:
    """Parsed tick data from FyersDataSocket."""
    symbol: str
    ltp: float
    volume: int
    timestamp: float
    open: float
    high: float
    low: float
    close: float


class WebSocketManager:
    """
    Market data WebSocket connection manager.

    Manages real-time tick data subscriptions via FyersDataSocket.
    Handles:
    - Tick data parsing and queuing via asyncio.Queue
    - Automatic reconnection with exponential backoff (1s→2s→4s→8s→16s→30s cap)
    - Trading pause when disconnected >10 seconds
    - Connection health monitoring with heartbeat timeout (60s)

    Purpose: CRITICAL PATH - market data for pattern detection.
    If down >10s, all new trades are paused.
    """

    HEARTBEAT_TIMEOUT_SECONDS = 60
    MAX_BACKOFF_SECONDS = 30
    TRADING_PAUSE_THRESHOLD_SECONDS = 10

    def __init__(self, access_token: str, symbols: list[str]):
        if not access_token:
            raise ValueError("access_token cannot be empty")
        if not symbols:
            raise ValueError("symbols list cannot be empty")

        self._access_token = access_token
        self._symbols = list(symbols)
        self._running = False
        self._ws = None
        self._ws_thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None

        # Queue for downstream consumers
        self.tick_queue: asyncio.Queue[TickData] = asyncio.Queue(maxsize=1000)

        # Connection health state
        self.connection_status = ConnectionStatus.DISCONNECTED
        self.last_message_timestamp: Optional[datetime] = None
        self.reconnect_attempts: int = 0

        # Trading pause state
        self._trading_paused = False
        self._pending_alerts: list[dict] = []

        logger.info(
            "WebSocketManager initialized for %d symbols",
            len(symbols),
        )

    @property
    def trading_paused(self) -> bool:
        """Whether trading is paused due to WebSocket disconnect."""
        return self._trading_paused

    async def start(self) -> None:
        """Start WebSocket connection in a dedicated thread."""
        if self._running:
            logger.warning("WebSocketManager already running")
            return

        self._running = True
        self._loop = asyncio.get_event_loop()

        self._ws_thread = threading.Thread(
            target=self._run_websocket,
            name="ws-market-data",
            daemon=True,
        )
        self._ws_thread.start()
        logger.info("WebSocket market data thread started")

    def _run_websocket(self) -> None:
        """Run FyersDataSocket in dedicated thread (blocking)."""
        try:
            from fyers_apiv3 import fyersModel

            self._ws = fyersModel.FyersDataSocket(
                access_token=self._access_token,
                run_background=False,
                log_path="",
            )
            self._ws.on_message = self._on_message
            self._ws.on_error = self._on_error
            self._ws.on_close = self._on_close

            self._ws.subscribe(
                symbols=self._symbols,
                data_type="SymbolUpdate",
            )

            self._reconnect_success()
            logger.info("FyersDataSocket connected, subscribed to %d symbols", len(self._symbols))

            self._ws.connect()

        except ImportError:
            logger.error("fyers_apiv3 package not installed")
            self.connection_status = ConnectionStatus.DISCONNECTED
        except Exception as e:
            logger.error("WebSocket connection error: %s", str(e), exc_info=True)
            self._mark_disconnected()
            if self._running and self._loop:
                asyncio.run_coroutine_threadsafe(
                    self._handle_reconnect(), self._loop
                )

    def _on_message(self, message) -> None:
        """Handle incoming tick data from FyersDataSocket."""
        try:
            if not isinstance(message, dict):
                logger.warning("Received non-dict message: %s", type(message))
                return

            symbol = message.get("symbol")
            ltp = message.get("ltp")

            if not symbol or ltp is None:
                logger.warning("Malformed tick data (missing symbol/ltp): %s", message)
                return

            tick = TickData(
                symbol=symbol,
                ltp=float(ltp),
                volume=int(message.get("vol_traded_today", 0)),
                timestamp=float(message.get("timestamp", 0)),
                open=float(message.get("open_price", 0)),
                high=float(message.get("high_price", 0)),
                low=float(message.get("low_price", 0)),
                close=float(message.get("prev_close_price", 0)),
            )

            self.last_message_timestamp = datetime.now(timezone.utc)

            # Thread-safe queue insertion via event loop
            if self._loop and not self._loop.is_closed():
                self._loop.call_soon_threadsafe(self._enqueue_tick, tick)
            else:
                self._enqueue_tick(tick)

        except Exception as e:
            logger.error("Error processing tick message: %s", str(e), exc_info=True)

    def _enqueue_tick(self, tick: TickData) -> None:
        """Enqueue a tick, dropping oldest if full. Must run on the event loop thread."""
        try:
            self.tick_queue.put_nowait(tick)
        except asyncio.QueueFull:
            try:
                self.tick_queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
            try:
                self.tick_queue.put_nowait(tick)
            except asyncio.QueueFull:
                logger.warning("Tick queue still full after drop, skipping tick for %s", tick.symbol)

    def _on_error(self, error) -> None:
        """Handle WebSocket error - trigger reconnection."""
        logger.error("WebSocket market data error: %s", str(error))
        self._mark_disconnected()
        if self._running and self._loop:
            asyncio.run_coroutine_threadsafe(
                self._handle_reconnect(), self._loop
            )

    def _on_close(self, message) -> None:
        """Handle WebSocket close - trigger reconnection."""
        logger.warning("WebSocket market data closed: %s", str(message))
        self._mark_disconnected()
        if self._running and self._loop:
            asyncio.run_coroutine_threadsafe(
                self._handle_reconnect(), self._loop
            )

    def _mark_disconnected(self) -> None:
        """Mark connection as disconnected."""
        self.connection_status = ConnectionStatus.DISCONNECTED

    async def _handle_reconnect(self) -> None:
        """Reconnect with exponential backoff."""
        if not self._running:
            return

        backoff = self._calculate_backoff(self.reconnect_attempts)
        self.reconnect_attempts += 1
        self.connection_status = ConnectionStatus.RECONNECTING

        logger.info(
            "Reconnecting market data WebSocket in %ds (attempt %d)",
            backoff, self.reconnect_attempts,
        )

        self._check_trading_pause()

        await asyncio.sleep(backoff)

        if self._running:
            self._ws_thread = threading.Thread(
                target=self._run_websocket,
                name="ws-market-data",
                daemon=True,
            )
            self._ws_thread.start()

    def _calculate_backoff(self, attempts: int) -> int:
        """Calculate exponential backoff: min(2**attempts, 30)."""
        return min(2 ** attempts, self.MAX_BACKOFF_SECONDS)

    def _reconnect_success(self) -> None:
        """Reset state after successful reconnection."""
        self.reconnect_attempts = 0
        self.connection_status = ConnectionStatus.CONNECTED
        if self._trading_paused:
            self._trading_paused = False
            logger.warning("Trading RESUMED - market data WebSocket reconnected")

    def _check_trading_pause(self) -> None:
        """Pause trading if backoff exceeds threshold."""
        backoff = self._calculate_backoff(self.reconnect_attempts)
        if backoff > self.TRADING_PAUSE_THRESHOLD_SECONDS:
            if not self._trading_paused:
                self._trading_paused = True
                alert = {
                    "event": "websocket_disconnect",
                    "ws_name": "market_data",
                    "backoff_seconds": backoff,
                    "reconnect_attempts": self.reconnect_attempts,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
                self._pending_alerts.append(alert)
                logger.warning(
                    "Trading PAUSED - market data WebSocket down, backoff=%ds",
                    backoff,
                )

    def _is_heartbeat_timeout(self) -> bool:
        """Check if heartbeat has timed out (no message >60s)."""
        if self.connection_status != ConnectionStatus.CONNECTED:
            return False
        if self.last_message_timestamp is None:
            return False
        elapsed = (datetime.now(timezone.utc) - self.last_message_timestamp).total_seconds()
        return elapsed > self.HEARTBEAT_TIMEOUT_SECONDS

    def get_health(self) -> dict:
        """Return connection health status dict."""
        return {
            "status": self.connection_status.value,
            "last_message_timestamp": (
                self.last_message_timestamp.isoformat()
                if self.last_message_timestamp
                else None
            ),
            "reconnect_attempts": self.reconnect_attempts,
            "trading_paused": self._trading_paused,
        }

    def get_pending_alerts(self) -> list[dict]:
        """Return pending alert payloads (for Story 1.8 Telegram integration)."""
        return list(self._pending_alerts)

    def clear_pending_alerts(self) -> None:
        """Clear pending alerts after they've been sent."""
        self._pending_alerts.clear()

    async def stop(self) -> None:
        """Gracefully shut down WebSocket connection and thread."""
        self._running = False
        self.connection_status = ConnectionStatus.DISCONNECTED

        if self._ws:
            try:
                self._ws.close()
            except Exception as e:
                logger.warning("Error closing WebSocket: %s", str(e))

        if self._ws_thread and self._ws_thread.is_alive():
            self._ws_thread.join(timeout=5)

        logger.info("WebSocketManager stopped")
