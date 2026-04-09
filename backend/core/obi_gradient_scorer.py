"""OBI Gradient Scorer — Story 12.3.

Scores OBI (Order Book Imbalance) gradient for confidence scoring.
3-component scoring: base (15pts) + gradient (10pts) + extreme (5pts) = 30pts max.
Stateful: maintains per-symbol OBI history deque for gradient computation.
"""

import logging
from collections import deque
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# Module-level defaults
_DEFAULT_OBI_SCORING_STRONG_THRESHOLD = 0.3
_DEFAULT_OBI_SCORING_EXTREME_THRESHOLD = 0.6
_DEFAULT_OBI_SCORING_BASE_POINTS = 15
_DEFAULT_OBI_SCORING_GRADIENT_POINTS = 10
_DEFAULT_OBI_SCORING_EXTREME_POINTS = 5
_DEFAULT_OBI_SCORING_MAX_SCORE = 30
_DEFAULT_OBI_SCORING_GRADIENT_LOOKBACK_SECONDS = 5

_OBI_SCORING_DB_PARAM_MAP: dict[str, str] = {
    "obi_scoring_strong_threshold": "strong_threshold",
    "obi_scoring_extreme_threshold": "extreme_threshold",
    "obi_scoring_base_points": "base_points",
    "obi_scoring_gradient_points": "gradient_points",
    "obi_scoring_extreme_points": "extreme_points",
    "obi_scoring_max_score": "max_score",
    "obi_scoring_gradient_lookback_seconds": "gradient_lookback_seconds",
}

_OBI_SCORING_TYPE_MAP: dict[str, type] = {
    "strong_threshold": float,
    "extreme_threshold": float,
    "base_points": int,
    "gradient_points": int,
    "extreme_points": int,
    "max_score": int,
    "gradient_lookback_seconds": int,
}


@dataclass(frozen=True)
class OBIGradientConfig:
    """Configuration for OBI gradient scoring."""

    strong_threshold: float = _DEFAULT_OBI_SCORING_STRONG_THRESHOLD
    extreme_threshold: float = _DEFAULT_OBI_SCORING_EXTREME_THRESHOLD
    base_points: int = _DEFAULT_OBI_SCORING_BASE_POINTS
    gradient_points: int = _DEFAULT_OBI_SCORING_GRADIENT_POINTS
    extreme_points: int = _DEFAULT_OBI_SCORING_EXTREME_POINTS
    max_score: int = _DEFAULT_OBI_SCORING_MAX_SCORE
    gradient_lookback_seconds: int = _DEFAULT_OBI_SCORING_GRADIENT_LOOKBACK_SECONDS

    @classmethod
    def defaults(cls) -> "OBIGradientConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "OBIGradientConfig":
        from sqlalchemy import text

        try:
            rows = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM system_config WHERE category = 'obi_scoring'"
                )
            ).fetchall()
            params = {r.parameter_name: r.parameter_value for r in rows}
        except Exception:
            logger.warning("Failed to load OBI scoring config, using defaults")
            return cls()

        if not params:
            return cls()

        kwargs: dict[str, object] = {}
        for db_name, field_name in _OBI_SCORING_DB_PARAM_MAP.items():
            raw = params.get(db_name)
            if raw is not None:
                try:
                    target_type = _OBI_SCORING_TYPE_MAP[field_name]
                    kwargs[field_name] = target_type(raw)
                except (ValueError, TypeError):
                    logger.warning("Invalid value for %s: %r", db_name, raw)
        return cls(**kwargs)


@dataclass(frozen=True)
class OBIGradientResult:
    """Result of OBI gradient scoring."""

    symbol: str = ""
    obi_value: float = 0.0
    trade_direction: str = ""
    base_score: int = 0
    gradient_score: int = 0
    extreme_score: int = 0
    total_score: int = 0
    obi_confirms_direction: bool = False
    gradient_confirms: bool = False
    is_extreme: bool = False
    gradient_value: float = 0.0
    reason: str = ""


class OBIGradientScorer:
    """Scores OBI gradient for confidence engine integration."""

    def __init__(self, config: OBIGradientConfig | None = None) -> None:
        self.config = config if config is not None else OBIGradientConfig.defaults()
        self._history: dict[str, deque] = {}

    def update_and_score(
        self,
        symbol: str,
        obi_value: float,
        timestamp: float,
        trade_direction: str,
    ) -> OBIGradientResult:
        """Update OBI history and compute gradient score.

        Args:
            symbol: Stock symbol
            obi_value: Current OBI value from OBICalculator
            timestamp: Unix timestamp
            trade_direction: "LONG" or "SHORT"

        Returns:
            OBIGradientResult with 3-component scoring breakdown
        """
        td = trade_direction.upper()
        base = dict(symbol=symbol, obi_value=obi_value, trade_direction=td)

        # Guard: invalid direction
        if td not in ("LONG", "SHORT"):
            return OBIGradientResult(**base, reason="invalid_direction")

        # Always prune history to prevent stale data accumulation
        # (even on non-match paths, so old entries don't persist)
        if symbol in self._history:
            cutoff = timestamp - self.config.gradient_lookback_seconds
            while self._history[symbol] and self._history[symbol][0][0] < cutoff:
                self._history[symbol].popleft()

        # Direction check
        if td == "LONG":
            direction_matches = obi_value >= self.config.strong_threshold
        else:
            direction_matches = obi_value <= -self.config.strong_threshold

        if not direction_matches:
            return OBIGradientResult(**base, reason="no_direction_match")

        # Update history (only on match — gradient tracks matching OBI trend)
        if symbol not in self._history:
            self._history[symbol] = deque()
        self._history[symbol].append((timestamp, obi_value))

        # Base score — graduated bands based on |OBI|
        abs_obi = abs(obi_value)
        if abs_obi >= 0.3:
            base_score = self.config.base_points  # 15
        elif abs_obi >= 0.15:
            base_score = 10
        elif abs_obi >= 0.05:
            base_score = 5
        else:
            base_score = 0

        # Gradient
        gradient_value = 0.0
        gradient_confirms = False
        hist = self._history[symbol]
        if len(hist) >= 2:
            oldest_obi = hist[0][1]
            gradient_value = obi_value - oldest_obi
            gradient_confirms = (td == "LONG" and gradient_value > 0) or (
                td == "SHORT" and gradient_value < 0
            )
        gradient_score = self.config.gradient_points if gradient_confirms else 0

        # Extreme bonus
        is_extreme = abs(obi_value) >= self.config.extreme_threshold
        extreme_score = self.config.extreme_points if is_extreme else 0

        # Cap total
        total_score = min(
            base_score + gradient_score + extreme_score, self.config.max_score
        )

        return OBIGradientResult(
            symbol=symbol,
            obi_value=obi_value,
            trade_direction=td,
            base_score=base_score,
            gradient_score=gradient_score,
            extreme_score=extreme_score,
            total_score=total_score,
            obi_confirms_direction=True,
            gradient_confirms=gradient_confirms,
            is_extreme=is_extreme,
            gradient_value=gradient_value,
            reason="scored",
        )

    def clear(self, symbol: str) -> None:
        """Clear history for a symbol."""
        self._history.pop(symbol, None)

    def clear_all(self) -> None:
        """Clear all symbol histories."""
        self._history.clear()
