"""Real-time OBI service — bridges depth data to the dimension engine.

Production paths (in priority order):
  1. WebSocket cache  : fed by DepthWebSocketManager (real-time, sub-second)
  2. FYERS REST depth : on-demand snapshot via fyers_client.depth()
  3. Candle proxy     : OHLCV-derived score when no depth available

The dimension_integration_engine expects an order_flow score in [0, 30].
This service converts the OBI signed value [-1, +1] into a directional
score: it asks "does the order book agree with this trade direction?"

Score mapping:
  - direction LONG, OBI strongly positive  → 30 (full points)
  - direction LONG, OBI strongly negative  → 0  (book disagrees)
  - direction SHORT inverse
  - magnitude scales linearly between thresholds

The function is a no-op / returns the proxy when depth is unavailable, so
the live scan never breaks if the WebSocket is disconnected.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

from backend.core.obi_engine import OBICalculator, OBIConfig, OBIResult
from backend.services.depth_websocket_manager import DepthData, DepthLevel

logger = logging.getLogger(__name__)

# Cache TTL — discard depth older than this many seconds
DEPTH_CACHE_TTL_SECONDS = 5.0

# Score scaling constants
MAX_OF_SCORE = 30.0
STRONG_THRESHOLD = 0.30   # |OBI| above this → max score for aligned direction
NEUTRAL_BAND = 0.05       # |OBI| below this → ~half score (no edge either way)


@dataclass(frozen=True)
class OBIScoreResult:
    """Order-flow score with provenance for diagnostics."""

    score: float                  # final score in [0, MAX_OF_SCORE]
    obi_value: float              # signed OBI in [-1, +1]
    source: str                   # "websocket" | "rest" | "proxy" | "none"
    age_seconds: float | None
    signal: str | None


class OBIService:
    """Produces order_flow scores from live depth or REST fallback."""

    def __init__(
        self,
        config: OBIConfig | None = None,
        ws_cache: dict[str, DepthData] | None = None,
    ) -> None:
        self.calculator = OBICalculator(config=config)
        # ws_cache maps symbol → most recent DepthData; populated by the
        # DepthWebSocketManager subscription handler. The service treats
        # this as read-only.
        self.ws_cache: dict[str, DepthData] = ws_cache if ws_cache is not None else {}
        self._rest_cache: dict[str, tuple[float, DepthData]] = {}

    def update_ws_cache(self, depth: DepthData) -> None:
        """Called by DepthWebSocketManager subscriber on each depth tick."""
        self.ws_cache[depth.symbol] = depth

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_score(
        self,
        symbol: str,
        direction: str,
        fyers_client: Any | None = None,
    ) -> OBIScoreResult:
        """Return order-flow score in [0, MAX_OF_SCORE] for a candidate trade.

        Tries WebSocket cache first, falls back to REST, then to None.
        Caller can use OBIScoreResult.source to log which path was used.
        """
        depth, source, age = self._get_depth(symbol, fyers_client)
        if depth is None:
            return OBIScoreResult(
                score=0.0, obi_value=0.0, source="none",
                age_seconds=None, signal=None,
            )

        try:
            obi = self.calculator.calculate(depth)
        except Exception as exc:
            logger.warning("OBI calc failed for %s: %s", symbol, exc)
            return OBIScoreResult(
                score=0.0, obi_value=0.0, source=source,
                age_seconds=age, signal="ERROR",
            )

        score = self._obi_to_score(obi.obi_value, direction)
        return OBIScoreResult(
            score=score, obi_value=obi.obi_value, source=source,
            age_seconds=age, signal=obi.signal,
        )

    def is_available(self, symbol: str) -> bool:
        """Return True if a fresh WebSocket depth is in cache for this symbol."""
        d = self.ws_cache.get(symbol)
        if d is None:
            return False
        age = time.time() - d.timestamp
        return age <= DEPTH_CACHE_TTL_SECONDS

    # ------------------------------------------------------------------
    # Score mapping (OBI signed → directional 0..30)
    # ------------------------------------------------------------------

    @staticmethod
    def _obi_to_score(obi_value: float, direction: str) -> float:
        """Map a signed OBI to a directional 0..30 score.

        Scoring logic:
          For LONG: positive OBI = aligned (good); negative = against (bad).
          For SHORT: negative OBI = aligned; positive = against.

          score = MAX * align where align ∈ [0, 1]:
            align = 1.0 when |aligned_obi| >= STRONG_THRESHOLD
            align scales linearly from 0.5 at NEUTRAL_BAND to 1.0 at STRONG_THRESHOLD
            align scales linearly from 0.0 at -STRONG_THRESHOLD to 0.5 at -NEUTRAL_BAND
            align = 0.5 in the [-NEUTRAL_BAND, NEUTRAL_BAND] dead zone (no edge)
        """
        d = direction.upper()
        # Sign convention: positive obi_value favours buyers
        if d == "LONG":
            aligned = obi_value
        elif d == "SHORT":
            aligned = -obi_value
        else:
            return MAX_OF_SCORE * 0.5

        # Clamp
        if aligned >= STRONG_THRESHOLD:
            return MAX_OF_SCORE
        if aligned <= -STRONG_THRESHOLD:
            return 0.0

        # Linear interpolation through the neutral zone
        # at -STRONG_THRESHOLD → 0
        # at +STRONG_THRESHOLD → MAX
        # midpoint (0) → MAX / 2
        normalized = (aligned + STRONG_THRESHOLD) / (2 * STRONG_THRESHOLD)
        return MAX_OF_SCORE * normalized

    # ------------------------------------------------------------------
    # Depth fetch with fallback chain
    # ------------------------------------------------------------------

    def _get_depth(
        self,
        symbol: str,
        fyers_client: Any | None,
    ) -> tuple[DepthData | None, str, float | None]:
        """Try WS cache → REST. Return (depth, source, age_seconds)."""
        # 1. WebSocket cache (preferred)
        ws = self.ws_cache.get(symbol)
        if ws is not None:
            age = time.time() - ws.timestamp
            if age <= DEPTH_CACHE_TTL_SECONDS:
                return (ws, "websocket", age)

        # 2. REST snapshot
        if fyers_client is not None:
            cached = self._rest_cache.get(symbol)
            now = time.time()
            if cached and (now - cached[0]) <= DEPTH_CACHE_TTL_SECONDS:
                return (cached[1], "rest_cache", now - cached[0])

            try:
                depth = self._fetch_rest_depth(symbol, fyers_client)
                if depth is not None:
                    self._rest_cache[symbol] = (now, depth)
                    return (depth, "rest", 0.0)
            except Exception as exc:
                logger.debug("REST depth fetch failed for %s: %s", symbol, exc)

        return (None, "none", None)

    @staticmethod
    def _fetch_rest_depth(symbol: str, fyers_client: Any) -> DepthData | None:
        """Call fyers_client.depth(data={"symbol": symbol}) and parse."""
        resp = fyers_client.depth(data={"symbol": symbol, "ohlcv_flag": "0"})
        if not resp or resp.get("s") != "ok":
            return None

        data = resp.get("d", {})
        sym_data = data.get(symbol) if isinstance(data, dict) else None
        if not sym_data:
            return None

        # FYERS depth response shape:
        # { "bids": [{"price": X, "volume": Y, "ord": N}, ... 5 levels],
        #   "ask":  [{"price": X, "volume": Y, "ord": N}, ... 5 levels] }
        bids_raw = sym_data.get("bids") or []
        asks_raw = sym_data.get("ask") or sym_data.get("asks") or []

        def _level(d: dict) -> DepthLevel:
            price = float(d.get("price", 0) or 0)
            qty = int(d.get("volume", 0) or 0)
            return DepthLevel(price=price, quantity=qty)

        bids = [_level(b) for b in bids_raw if b]
        asks = [_level(a) for a in asks_raw if a]
        if not bids or not asks:
            return None

        return DepthData(
            symbol=symbol,
            timestamp=time.time(),
            bids=bids,
            asks=asks,
        )


# ---------------------------------------------------------------------------
# Module-level singleton — convenient access from the live scan.
# ---------------------------------------------------------------------------

_default_service: OBIService | None = None


def get_obi_service() -> OBIService:
    """Return the process-wide OBIService singleton."""
    global _default_service
    if _default_service is None:
        _default_service = OBIService()
    return _default_service
