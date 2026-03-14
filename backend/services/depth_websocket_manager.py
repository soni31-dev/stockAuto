"""
Market Depth WebSocket Connection Manager.
Manages 5-level order book depth data via FyersDataSocket for OBI calculation.
Handles reconnection, trading pause on prolonged disconnect, dynamic symbol
subscription, and connection health monitoring.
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
class DepthLevel:
    """Single level of market depth (bid or ask)."""
    price: float
    quantity: int


@dataclass
class DepthData:
    """Parsed 5-level market depth from FyersDataSocket."""
    symbol: str
    timestamp: float
    bids: list[DepthLevel]
    asks: list[DepthLevel]


class DepthWebSocketManager:
    """
    Market depth WebSocket connection manager (WS-2).

    Manages 5-level order book depth subscriptions via FyersDataSocket.
    Handles:
    - Depth data parsing and queuing via asyncio.Queue
    - Dynamic symbol subscription/unsubscription
    - Automatic reconnection with exponential backoff (1s->30s cap)
    - Trading pause when disconnected >10 seconds (CRITICAL PATH)
    - Connection health monitoring with heartbeat timeout (60s)

    Purpose: CRITICAL PATH - depth data for Order Book Imbalance (OBI).
    If down >10s, all new trades are paused (same as market data WS).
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
        self._active_symbols: set[str] = set(symbols)
        self._running = False
        self._ws = None
        self._ws_thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None

        # Queue for downstream consumers (order_flow_analyzer)
        self.depth_queue: asyncio.Queue[DepthData] = asyncio.Queue(maxsize=1000)

        # Connection health state
        self.connection_status = ConnectionStatus.DISCONNECTED
        self.last_message_timestamp: Optional[datetime] = None
        self.reconnect_attempts: int = 0

        # Trading pause state
        self._trading_paused = False
        self._pending_alerts: list[dict] = []

        logger.info(
            "DepthWebSocketManager initialized for %d symbols",
            len(symbols),
        )

    @property
    def trading_paused(self) -> bool:
        """Whether trading is paused due to depth WebSocket disconnect."""
        return self._trading_paused

    async def start(self) -> None:
        """Start depth WebSocket connection in a dedicated thread."""
        if self._running:
            logger.warning("DepthWebSocketManager already running")
            return

        self._running = True
        self._loop = asyncio.get_running_loop()

        self._ws_thread = threading.Thread(
            target=self._run_websocket,
            name="ws-depth-data",
            daemon=True,
        )
        self._ws_thread.start()
        logger.info("WebSocket depth data thread started")

    def _run_websocket(self) -> None:
        """Run FyersDataSocket for depth in dedicated thread (blocking)."""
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
                symbols=list(self._active_symbols),
                data_type="DepthUpdate",
            )

            self._reconnect_success()
            logger.info(
                "FyersDataSocket depth connected, subscribed to %d symbols",
                len(self._active_symbols),
            )

            self._ws.connect()

        except ImportError:
            logger.error("fyers_apiv3 package not installed")
            self.connection_status = ConnectionStatus.DISCONNECTED
        except Exception as e:
            logger.error("Depth WebSocket connection error: %s", str(e), exc_info=True)
            self._mark_disconnected()
            if self._running and self._loop:
                asyncio.run_coroutine_threadsafe(
                    self._handle_reconnect(), self._loop
                )

    def _on_message(self, message) -> None:
        """Handle incoming depth data from FyersDataSocket."""
        try:
            if not isinstance(message, dict):
                logger.warning("Received non-dict depth message: %s", type(message))
                return

            symbol = message.get("symbol")
            if not symbol:
                logger.warning("Malformed depth data (missing symbol): %s", message)
                return

            bids = []
            asks = []
            for i in range(1, 6):
                bid_price = message.get(f"bidPrice{i}")
                bid_qty = message.get(f"bidQty{i}")
                ask_price = message.get(f"askPrice{i}")
                ask_qty = message.get(f"askQty{i}")

                if bid_price is None or bid_qty is None or ask_price is None or ask_qty is None:
                    logger.warning("Incomplete depth level %d for %s", i, symbol)
                    return

                bids.append(DepthLevel(price=float(bid_price), quantity=int(bid_qty)))
                asks.append(DepthLevel(price=float(ask_price), quantity=int(ask_qty)))

            depth = DepthData(
                symbol=symbol,
                timestamp=float(message.get("timestamp", 0)),
                bids=bids,
                asks=asks,
            )

            self.last_message_timestamp = datetime.now(timezone.utc)

            # Thread-safe queue insertion via event loop
            if self._loop and not self._loop.is_closed():
                self._loop.call_soon_threadsafe(self._enqueue_depth, depth)

        except Exception as e:
            logger.error("Error processing depth message: %s", str(e), exc_info=True)

    def _enqueue_depth(self, depth: DepthData) -> None:
        """Enqueue depth data, dropping oldest if full. Must run on event loop thread."""
        try:
            self.depth_queue.put_nowait(depth)
        except asyncio.QueueFull:
            try:
                self.depth_queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
            try:
                self.depth_queue.put_nowait(depth)
            except asyncio.QueueFull:
                logger.warning("Depth queue still full after drop, skipping for %s", depth.symbol)

    def _on_error(self, error) -> None:
        """Handle WebSocket error - trigger reconnection."""
        logger.error("Depth WebSocket error: %s", str(error))
        self._mark_disconnected()
        if self._running and self._loop:
            asyncio.run_coroutine_threadsafe(
                self._handle_reconnect(), self._loop
            )

    def _on_close(self, message) -> None:
        """Handle WebSocket close - trigger reconnection."""
        logger.warning("Depth WebSocket closed: %s", str(message))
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
            "Reconnecting depth WebSocket in %ds (attempt %d)",
            backoff, self.reconnect_attempts,
        )

        self._check_trading_pause(backoff)

        await asyncio.sleep(backoff)

        if self._running:
            self._ws_thread = threading.Thread(
                target=self._run_websocket,
                name="ws-depth-data",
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
            logger.warning("Trading RESUMED - depth WebSocket reconnected")

    def _check_trading_pause(self, backoff: int) -> None:
        """Pause trading if backoff exceeds threshold."""
        if backoff > self.TRADING_PAUSE_THRESHOLD_SECONDS:
            if not self._trading_paused:
                self._trading_paused = True
                alert = {
                    "event": "websocket_disconnect",
                    "ws_name": "depth",
                    "backoff_seconds": backoff,
                    "reconnect_attempts": self.reconnect_attempts,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
                self._pending_alerts.append(alert)
                logger.warning(
                    "Trading PAUSED - depth WebSocket down, backoff=%ds",
                    backoff,
                )

    def subscribe_symbol(self, symbol: str) -> None:
        """Add a symbol to depth subscriptions.

        Note: Updates internal tracking set. The FyersDataSocket SDK does not
        support dynamic subscribe while connected; the symbol will be included
        in the subscription list on the next reconnection cycle.
        """
        self._active_symbols.add(symbol)
        logger.info("Depth subscription added: %s", symbol)

    def unsubscribe_symbol(self, symbol: str) -> None:
        """Remove a symbol from depth subscriptions.

        Note: Updates internal tracking set. The FyersDataSocket SDK does not
        support dynamic unsubscribe while connected; the symbol will be excluded
        from the subscription list on the next reconnection cycle.
        """
        self._active_symbols.discard(symbol)
        logger.info("Depth subscription removed: %s", symbol)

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
            "active_symbols": len(self._active_symbols),
        }

    def get_pending_alerts(self) -> list[dict]:
        """Return pending alert payloads (for Story 1.8 Telegram integration)."""
        return list(self._pending_alerts)

    def clear_pending_alerts(self) -> None:
        """Clear pending alerts after they've been sent."""
        self._pending_alerts.clear()

    async def stop(self) -> None:
        """Gracefully shut down depth WebSocket connection and thread."""
        self._running = False
        self.connection_status = ConnectionStatus.DISCONNECTED

        if self._ws:
            try:
                self._ws.close()
            except Exception as e:
                logger.warning("Error closing depth WebSocket: %s", str(e))

        if self._ws_thread and self._ws_thread.is_alive():
            self._ws_thread.join(timeout=5)

        logger.info("DepthWebSocketManager stopped")
