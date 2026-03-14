"""
Order Updates WebSocket Connection Manager.
Manages real-time order status updates via FyersDataSocket (WS-3).
NON-BLOCKING: Does not pause trading on disconnect; falls back to REST API polling.
Handles reconnection, fallback mode, and connection health monitoring.
"""

import asyncio
import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from backend.services.websocket_manager import ConnectionStatus

logger = logging.getLogger(__name__)


@dataclass
class OrderUpdate:
    """Parsed order status update from FyersDataSocket."""
    order_id: str
    symbol: str
    status: str
    filled_quantity: int
    average_price: float
    timestamp: float
    message: str = ""


class OrderWebSocketManager:
    """
    Order updates WebSocket connection manager (WS-3).

    Manages real-time order status updates via FyersDataSocket.
    Handles:
    - Order update parsing and queuing via asyncio.Queue
    - Automatic reconnection with exponential backoff (1s->30s cap)
    - REST fallback mode when disconnected >10 seconds (NON-BLOCKING)
    - Connection health monitoring with heartbeat timeout (60s)

    Purpose: NON-BLOCKING — order updates can fall back to REST API polling.
    Does NOT pause trading on disconnect (unlike WS-1 market data and WS-2 depth).
    """

    HEARTBEAT_TIMEOUT_SECONDS = 60
    MAX_BACKOFF_SECONDS = 30
    FALLBACK_THRESHOLD_SECONDS = 10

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

        # Queue for downstream consumers (order management)
        self.order_queue: asyncio.Queue[OrderUpdate] = asyncio.Queue(maxsize=1000)

        # Connection health state
        self.connection_status = ConnectionStatus.DISCONNECTED
        self.last_message_timestamp: Optional[datetime] = None
        self.reconnect_attempts: int = 0

        # REST fallback state (WS-3 is non-blocking — no trading_paused)
        self._fallback_active = False
        self._pending_alerts: list[dict] = []

        logger.info(
            "OrderWebSocketManager initialized for %d symbols",
            len(symbols),
        )

    @property
    def fallback_active(self) -> bool:
        """Whether REST API fallback polling should be used."""
        return self._fallback_active

    async def start(self) -> None:
        """Start order updates WebSocket connection in a dedicated thread."""
        if self._running:
            logger.warning("OrderWebSocketManager already running")
            return

        self._running = True
        self._loop = asyncio.get_running_loop()

        self._ws_thread = threading.Thread(
            target=self._run_websocket,
            name="ws-orders",
            daemon=True,
        )
        self._ws_thread.start()
        logger.info("WebSocket order updates thread started")

    def _run_websocket(self) -> None:
        """Run FyersDataSocket for order updates in dedicated thread (blocking)."""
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

            # Note: data_type and message field names (id, filledQty, tradedPrice)
            # are based on FYERS SDK conventions — verify with real SDK during integration testing
            self._ws.subscribe(
                symbols=self._symbols,
                data_type="OrderUpdate",
            )

            self._reconnect_success()
            logger.info(
                "FyersDataSocket order updates connected, subscribed to %d symbols",
                len(self._symbols),
            )

            self._ws.connect()

        except ImportError:
            logger.error("fyers_apiv3 package not installed")
            self.connection_status = ConnectionStatus.DISCONNECTED
        except Exception as e:
            logger.error("Order WebSocket connection error: %s", str(e), exc_info=True)
            self._mark_disconnected()
            if self._running and self._loop:
                asyncio.run_coroutine_threadsafe(
                    self._handle_reconnect(), self._loop
                )

    def _on_message(self, message) -> None:
        """Handle incoming order update from FyersDataSocket."""
        try:
            if not isinstance(message, dict):
                logger.warning("Received non-dict order message: %s", type(message))
                return

            order_id = message.get("id")
            symbol = message.get("symbol")
            status = message.get("status")

            if order_id is None or not symbol or not status:
                logger.warning("Malformed order data (missing id/symbol/status): %s", message)
                return

            order = OrderUpdate(
                order_id=str(order_id),
                symbol=symbol,
                status=status,
                filled_quantity=int(message.get("filledQty", 0)),
                average_price=float(message.get("tradedPrice", 0)),
                timestamp=float(message.get("timestamp", 0)),
                message=str(message.get("message", "")),
            )

            self.last_message_timestamp = datetime.now(timezone.utc)

            # Thread-safe queue insertion via event loop
            if self._loop and not self._loop.is_closed():
                self._loop.call_soon_threadsafe(self._enqueue_order, order)

        except Exception as e:
            logger.error("Error processing order message: %s", str(e), exc_info=True)

    def _enqueue_order(self, order: OrderUpdate) -> None:
        """Enqueue order update, dropping oldest if full. Must run on event loop thread."""
        try:
            self.order_queue.put_nowait(order)
        except asyncio.QueueFull:
            try:
                self.order_queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
            try:
                self.order_queue.put_nowait(order)
            except asyncio.QueueFull:
                logger.warning("Order queue still full after drop, skipping for %s", order.order_id)

    def _on_error(self, error) -> None:
        """Handle WebSocket error - trigger reconnection."""
        logger.error("Order WebSocket error: %s", str(error))
        self._mark_disconnected()
        if self._running and self._loop:
            asyncio.run_coroutine_threadsafe(
                self._handle_reconnect(), self._loop
            )

    def _on_close(self, message) -> None:
        """Handle WebSocket close - trigger reconnection."""
        logger.warning("Order WebSocket closed: %s", str(message))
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
            "Reconnecting order WebSocket in %ds (attempt %d)",
            backoff, self.reconnect_attempts,
        )

        self._check_alert_threshold(backoff)

        await asyncio.sleep(backoff)

        if self._running:
            self._ws_thread = threading.Thread(
                target=self._run_websocket,
                name="ws-orders",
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
        if self._fallback_active:
            self._fallback_active = False
            logger.warning("REST fallback DEACTIVATED - order WebSocket reconnected")

    def _check_alert_threshold(self, backoff: int) -> None:
        """Activate REST fallback and generate alert if backoff exceeds threshold.

        WS-3 is NON-BLOCKING: does NOT set trading_paused.
        Instead, sets fallback_active for REST API polling.
        """
        if backoff > self.FALLBACK_THRESHOLD_SECONDS:
            if not self._fallback_active:
                self._fallback_active = True
                alert = {
                    "event": "websocket_disconnect",
                    "ws_name": "orders",
                    "backoff_seconds": backoff,
                    "reconnect_attempts": self.reconnect_attempts,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
                self._pending_alerts.append(alert)
                logger.warning(
                    "REST fallback ACTIVATED - order WebSocket down, backoff=%ds",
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
            "fallback_active": self._fallback_active,
        }

    def get_pending_alerts(self) -> list[dict]:
        """Return pending alert payloads (for Story 1.8 Telegram integration)."""
        return list(self._pending_alerts)

    def clear_pending_alerts(self) -> None:
        """Clear pending alerts after they've been sent."""
        self._pending_alerts.clear()

    async def stop(self) -> None:
        """Gracefully shut down order WebSocket connection and thread."""
        self._running = False
        self.connection_status = ConnectionStatus.DISCONNECTED

        if self._ws:
            try:
                self._ws.close()
            except Exception as e:
                logger.warning("Error closing order WebSocket: %s", str(e))

        if self._ws_thread and self._ws_thread.is_alive():
            self._ws_thread.join(timeout=5)

        logger.info("OrderWebSocketManager stopped")
