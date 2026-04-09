"""OBI (Order Book Imbalance) Engine — Story 12.1.

Calculates OBI from 5-level market depth data. Pure engine: receives DepthData
via parameters, no DB/WS access.
"""

import logging
from dataclasses import dataclass

from backend.services.depth_websocket_manager import DepthData

logger = logging.getLogger(__name__)

# Module-level defaults
DEFAULT_OBI_STRONG_THRESHOLD = 0.3
DEFAULT_OBI_CACHE_TTL_SECONDS = 1

_DB_PARAM_MAP: dict[str, str] = {
    "obi_strong_threshold": "strong_threshold",
    "obi_cache_ttl_seconds": "cache_ttl_seconds",
}

_OBI_TYPE_MAP: dict[str, type] = {
    "strong_threshold": float,
    "cache_ttl_seconds": int,
}


@dataclass(frozen=True)
class OBIConfig:
    """Configuration for OBI calculation."""

    strong_threshold: float = DEFAULT_OBI_STRONG_THRESHOLD
    cache_ttl_seconds: int = DEFAULT_OBI_CACHE_TTL_SECONDS  # Used by orchestrator for cache invalidation timing

    @classmethod
    def defaults(cls) -> "OBIConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "OBIConfig":
        from sqlalchemy import text

        try:
            rows = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM system_config WHERE category = 'obi'"
                )
            ).fetchall()
            params = {r.parameter_name: r.parameter_value for r in rows}
        except Exception:
            logger.warning("Failed to load OBI config from DB, using defaults")
            return cls()

        if not params:
            return cls()

        kwargs: dict[str, object] = {}
        for db_name, field_name in _DB_PARAM_MAP.items():
            raw = params.get(db_name)
            if raw is not None:
                try:
                    target_type = _OBI_TYPE_MAP[field_name]
                    kwargs[field_name] = target_type(raw)
                except (ValueError, TypeError):
                    logger.warning("Invalid value for %s: %r", db_name, raw)
        return cls(**kwargs)


@dataclass(frozen=True)
class OBIResult:
    """Result of OBI calculation."""

    symbol: str
    timestamp: float
    obi_value: float
    signal: str  # "STRONG_BUY", "STRONG_SELL", "NEUTRAL"
    bid_total: int
    ask_total: int


class OBICalculator:
    """Calculates Order Book Imbalance from 5-level market depth."""

    def __init__(self, config: OBIConfig | None = None) -> None:
        self.config = config if config is not None else OBIConfig.defaults()
        self._cache: dict[str, tuple[float, OBIResult]] = {}

    def calculate(self, depth: DepthData) -> OBIResult:
        """Calculate OBI from depth data.

        Args:
            depth: 5-level market depth from WebSocket

        Returns:
            OBIResult with obi_value, signal, and totals
        """
        # Check cache
        cached = self._cache.get(depth.symbol)
        if cached and cached[0] == depth.timestamp:
            return cached[1]

        bid_total = sum(level.quantity for level in depth.bids)
        ask_total = sum(level.quantity for level in depth.asks)

        if bid_total + ask_total == 0:
            obi_value = 0.0
        else:
            obi_value = (bid_total - ask_total) / (bid_total + ask_total)

        # Classify signal
        if obi_value >= self.config.strong_threshold:
            signal = "STRONG_BUY"
        elif obi_value <= -self.config.strong_threshold:
            signal = "STRONG_SELL"
        else:
            signal = "NEUTRAL"

        result = OBIResult(
            symbol=depth.symbol,
            timestamp=depth.timestamp,
            obi_value=obi_value,
            signal=signal,
            bid_total=bid_total,
            ask_total=ask_total,
        )
        self._cache[depth.symbol] = (depth.timestamp, result)
        return result

    def clear_cache(self) -> None:
        """Purge all cached OBI results."""
        self._cache.clear()

    @staticmethod
    def detect_large_orders(order_quantities: list[float], multiplier: float = 5.0) -> list[bool]:
        """Flag orders exceeding multiplier x average size as institutional."""
        if not order_quantities:
            return []
        avg = sum(order_quantities) / len(order_quantities)
        if avg <= 0:
            return [False] * len(order_quantities)
        return [qty > multiplier * avg for qty in order_quantities]
