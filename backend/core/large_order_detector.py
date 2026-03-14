"""Large Order Detector — Story 12.4.

Detects institutional-size trades from tick data.
Per-tick volume from cumulative delta, 5-minute rolling average,
>5× avg = large order, +5pts bonus if direction aligns with signal.
"""

import logging
from collections import deque
from dataclasses import dataclass

from backend.services.websocket_manager import TickData

logger = logging.getLogger(__name__)

# Module-level defaults
_DEFAULT_LARGE_ORDER_THRESHOLD_MULTIPLIER = 5.0
_DEFAULT_LARGE_ORDER_WINDOW_SECONDS = 300
_DEFAULT_LARGE_ORDER_BONUS_POINTS = 5
_DEFAULT_LARGE_ORDER_MIN_SAMPLES = 10
_DEFAULT_LARGE_ORDER_MAX_RECENT = 50

_LARGE_ORDER_DB_PARAM_MAP: dict[str, str] = {
    "large_order_threshold_multiplier": "threshold_multiplier",
    "large_order_window_seconds": "window_seconds",
    "large_order_bonus_points": "bonus_points",
    "large_order_min_samples": "min_samples",
    "large_order_max_recent": "max_recent",
}

_LARGE_ORDER_TYPE_MAP: dict[str, type] = {
    "threshold_multiplier": float,
    "window_seconds": int,
    "bonus_points": int,
    "min_samples": int,
    "max_recent": int,
}


@dataclass(frozen=True)
class LargeOrderConfig:
    """Configuration for large order detection."""

    threshold_multiplier: float = _DEFAULT_LARGE_ORDER_THRESHOLD_MULTIPLIER
    window_seconds: int = _DEFAULT_LARGE_ORDER_WINDOW_SECONDS
    bonus_points: int = _DEFAULT_LARGE_ORDER_BONUS_POINTS
    min_samples: int = _DEFAULT_LARGE_ORDER_MIN_SAMPLES
    max_recent: int = _DEFAULT_LARGE_ORDER_MAX_RECENT

    @classmethod
    def defaults(cls) -> "LargeOrderConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "LargeOrderConfig":
        from sqlalchemy import text

        try:
            rows = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM system_config WHERE category = 'large_order'"
                )
            ).fetchall()
            params = {r.parameter_name: r.parameter_value for r in rows}
        except Exception:
            logger.warning("Failed to load large order config from DB, using defaults")
            return cls()

        if not params:
            return cls()

        kwargs: dict[str, object] = {}
        for db_name, field_name in _LARGE_ORDER_DB_PARAM_MAP.items():
            raw = params.get(db_name)
            if raw is not None:
                try:
                    target_type = _LARGE_ORDER_TYPE_MAP[field_name]
                    kwargs[field_name] = target_type(raw)
                except (ValueError, TypeError):
                    logger.warning("Invalid value for %s: %r", db_name, raw)
        return cls(**kwargs)


@dataclass(frozen=True)
class LargeOrderResult:
    """Result of large order detection for a single tick."""

    symbol: str = ""
    timestamp: float = 0.0
    trade_size: int = 0
    avg_trade_size: float = 0.0
    is_large_order: bool = False
    direction: str = "UNKNOWN"
    signal_direction: str = "NONE"
    direction_aligned: bool = False
    bonus_points: int = 0
    price: float = 0.0
    sample_count: int = 0


class LargeOrderDetector:
    """Detects institutional-size trades from tick data."""

    def __init__(self, config: LargeOrderConfig | None = None) -> None:
        self.config = config if config is not None else LargeOrderConfig.defaults()
        self._prev_volumes: dict[str, int] = {}
        self._prev_ltp: dict[str, float] = {}
        self._trade_history: dict[str, deque] = {}
        self._recent_large_orders: dict[str, deque] = {}

    def process_tick(self, tick: TickData, signal_direction: str = "NONE") -> LargeOrderResult:
        sd = signal_direction.upper()
        base = dict(symbol=tick.symbol, timestamp=tick.timestamp, price=tick.ltp, signal_direction=sd)

        # 1. Compute per-tick volume from cumulative
        prev_vol = self._prev_volumes.get(tick.symbol)
        self._prev_volumes[tick.symbol] = tick.volume
        if prev_vol is None:
            trade_size = 0
        else:
            trade_size = tick.volume - prev_vol

        # 2. Infer direction from LTP change
        prev_ltp = self._prev_ltp.get(tick.symbol)
        self._prev_ltp[tick.symbol] = tick.ltp
        if prev_ltp is None or tick.ltp == prev_ltp:
            direction = "UNKNOWN"
        elif tick.ltp > prev_ltp:
            direction = "BUY"
        else:
            direction = "SELL"

        base["direction"] = direction

        # 3. Skip if no trade volume
        if trade_size <= 0:
            return LargeOrderResult(**base, trade_size=0)

        # 4. Update rolling window
        if tick.symbol not in self._trade_history:
            self._trade_history[tick.symbol] = deque()
        self._trade_history[tick.symbol].append((tick.timestamp, trade_size))

        # Prune old entries
        cutoff = tick.timestamp - self.config.window_seconds
        while self._trade_history[tick.symbol] and self._trade_history[tick.symbol][0][0] < cutoff:
            self._trade_history[tick.symbol].popleft()

        # 5. Calculate average
        hist = self._trade_history[tick.symbol]
        sample_count = len(hist)

        if sample_count < self.config.min_samples:
            avg_trade_size = 0.0
            is_large = False
        else:
            avg_trade_size = sum(s for _, s in hist) / sample_count
            is_large = trade_size > self.config.threshold_multiplier * avg_trade_size

        # 6. Direction alignment
        direction_aligned = (
            (direction == "BUY" and sd == "LONG")
            or (direction == "SELL" and sd == "SHORT")
        )
        bonus = self.config.bonus_points if (is_large and direction_aligned) else 0

        result = LargeOrderResult(
            **base,
            trade_size=trade_size,
            avg_trade_size=avg_trade_size,
            is_large_order=is_large,
            direction_aligned=direction_aligned,
            bonus_points=bonus,
            sample_count=sample_count,
        )

        # 7. Store if large
        if is_large:
            if tick.symbol not in self._recent_large_orders:
                self._recent_large_orders[tick.symbol] = deque(maxlen=self.config.max_recent)
            self._recent_large_orders[tick.symbol].appendleft(result)

        return result

    def get_recent_large_orders(self, symbol: str) -> list[LargeOrderResult]:
        """Return recent large orders for symbol, newest first."""
        dq = self._recent_large_orders.get(symbol)
        return list(dq) if dq else []

    def clear(self, symbol: str) -> None:
        """Reset all state for a symbol."""
        self._prev_volumes.pop(symbol, None)
        self._prev_ltp.pop(symbol, None)
        self._trade_history.pop(symbol, None)
        self._recent_large_orders.pop(symbol, None)

    def clear_all(self) -> None:
        """Reset all state for all symbols."""
        self._prev_volumes.clear()
        self._prev_ltp.clear()
        self._trade_history.clear()
        self._recent_large_orders.clear()
