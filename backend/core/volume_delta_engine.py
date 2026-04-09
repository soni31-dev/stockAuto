"""Volume Delta Engine — Story 12.2.

Calculates aggressive buy vs sell volume over a rolling window from
tick data + market depth. Pure engine: receives TickData and DepthData
via parameters, no DB/WS access.
"""

import logging
from collections import deque
from dataclasses import dataclass

from backend.services.depth_websocket_manager import DepthData
from backend.services.websocket_manager import TickData

logger = logging.getLogger(__name__)

# Module-level defaults
_DEFAULT_VOLUME_DELTA_WINDOW_SECONDS = 60

_VOLUME_DELTA_DB_PARAM_MAP: dict[str, str] = {
    "volume_delta_window_seconds": "window_seconds",
}

_VOLUME_DELTA_TYPE_MAP: dict[str, type] = {
    "window_seconds": int,
}


@dataclass(frozen=True)
class VolumeDeltaConfig:
    """Configuration for volume delta calculation."""

    window_seconds: int = _DEFAULT_VOLUME_DELTA_WINDOW_SECONDS

    @classmethod
    def defaults(cls) -> "VolumeDeltaConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "VolumeDeltaConfig":
        from sqlalchemy import text

        try:
            rows = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM system_config WHERE category = 'volume_delta'"
                )
            ).fetchall()
            params = {r.parameter_name: r.parameter_value for r in rows}
        except Exception:
            logger.warning("Failed to load volume delta config from DB, using defaults")
            return cls()

        if not params:
            return cls()

        kwargs: dict[str, object] = {}
        for db_name, field_name in _VOLUME_DELTA_DB_PARAM_MAP.items():
            raw = params.get(db_name)
            if raw is not None:
                try:
                    target_type = _VOLUME_DELTA_TYPE_MAP[field_name]
                    kwargs[field_name] = target_type(raw)
                except (ValueError, TypeError):
                    logger.warning("Invalid value for %s: %r", db_name, raw)
        return cls(**kwargs)


@dataclass(frozen=True)
class VolumeDeltaResult:
    """Result of volume delta calculation."""

    symbol: str
    timestamp: float
    aggressive_buy_volume: int
    aggressive_sell_volume: int
    volume_delta: int
    window_seconds: int
    tick_count: int


class VolumeDeltaCalculator:
    """Calculates aggressive buy/sell volume delta over a rolling window."""

    def __init__(self, config: VolumeDeltaConfig | None = None) -> None:
        self.config = config if config is not None else VolumeDeltaConfig.defaults()
        self._windows: dict[str, deque[tuple[float, int, int]]] = {}
        self._prev_volumes: dict[str, int] = {}

    def update(self, tick: TickData, depth: DepthData) -> VolumeDeltaResult:
        """Process a tick and return updated volume delta.

        Args:
            tick: Tick data with cumulative volume
            depth: Market depth for bid/ask classification

        Returns:
            VolumeDeltaResult with rolling window aggregation
        """
        symbol = tick.symbol

        # First-tick baseline
        if symbol not in self._prev_volumes:
            self._prev_volumes[symbol] = tick.volume
            if symbol not in self._windows:
                self._windows[symbol] = deque()
            return VolumeDeltaResult(
                symbol=symbol,
                timestamp=tick.timestamp,
                aggressive_buy_volume=0,
                aggressive_sell_volume=0,
                volume_delta=0,
                window_seconds=self.config.window_seconds,
                tick_count=0,
            )

        # Compute per-tick volume
        tick_vol = tick.volume - self._prev_volumes[symbol]
        self._prev_volumes[symbol] = tick.volume

        if symbol not in self._windows:
            self._windows[symbol] = deque()

        # Classify and add to window (only if positive volume)
        if tick_vol > 0:
            best_bid = depth.bids[0].price if depth.bids else 0.0
            best_ask = depth.asks[0].price if depth.asks else 0.0
            side = self._classify_trade(tick.ltp, best_bid, best_ask)
            buy_vol = tick_vol if side == "BUY" else 0
            sell_vol = tick_vol if side == "SELL" else 0
            self._windows[symbol].append((tick.timestamp, buy_vol, sell_vol))

        # Prune window
        cutoff = tick.timestamp - self.config.window_seconds
        while self._windows[symbol] and self._windows[symbol][0][0] < cutoff:
            self._windows[symbol].popleft()

        # Aggregate
        total_buy = sum(entry[1] for entry in self._windows[symbol])
        total_sell = sum(entry[2] for entry in self._windows[symbol])

        return VolumeDeltaResult(
            symbol=symbol,
            timestamp=tick.timestamp,
            aggressive_buy_volume=total_buy,
            aggressive_sell_volume=total_sell,
            volume_delta=total_buy - total_sell,
            window_seconds=self.config.window_seconds,
            tick_count=len(self._windows[symbol]),
        )

    def _classify_trade(self, ltp: float, best_bid: float, best_ask: float) -> str:
        """Classify trade as aggressive BUY or SELL.

        - ltp >= best_ask → aggressive BUY (buyer lifting the ask)
        - ltp <= best_bid → aggressive SELL (seller hitting the bid)
        - Inside spread: compare to mid-price
        - Exactly at mid → SELL (conservative for long signals)
        - Empty depth (bid=0, ask=0) → SELL (conservative)
        """
        if best_bid == 0.0 and best_ask == 0.0:
            return "SELL"
        if ltp >= best_ask:
            return "BUY"
        if ltp <= best_bid:
            return "SELL"

        mid = (best_bid + best_ask) / 2.0
        if ltp > mid:
            return "BUY"
        return "SELL"  # ltp <= mid (includes exactly at mid)

    def clear(self, symbol: str) -> None:
        """Remove all state for a symbol."""
        self._windows.pop(symbol, None)
        self._prev_volumes.pop(symbol, None)

    def clear_all(self) -> None:
        """Purge all tracking state."""
        self._windows.clear()
        self._prev_volumes.clear()

    @staticmethod
    def score_volume_delta(delta: float, avg_volume: float) -> int:
        """Score 0-15 based on volume delta strength relative to average volume."""
        if avg_volume <= 0:
            return 0
        normalized = abs(delta) / avg_volume
        if normalized >= 0.3:
            return 15
        elif normalized >= 0.15:
            return 10
        elif normalized >= 0.05:
            return 5
        return 0
