"""MACD Histogram Acceleration Scorer — Story 13.3.

Scores MACD histogram with acceleration-based scoring and crossover bonus:
- Increasing (current > earliest of lookback): 15 pts
- Flat (positive but not increasing): 10 pts
- Decreasing (negative or zero): 5 pts
- Crossover bonus: +5 pts if histogram crosses in trade direction

Contains:
- MACDHistogramConfig: Frozen dataclass for scoring parameters
- MACDHistogramResult: Frozen dataclass for scoring output
- MACDHistogramScorer: Pure engine scoring histogram acceleration and crossover
"""

import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Module-level defaults
# ---------------------------------------------------------------------------

_DEFAULT_INCREASING_PTS = 15
_DEFAULT_FLAT_PTS = 10
_DEFAULT_DECREASING_PTS = 5
_DEFAULT_CROSSOVER_BONUS_PTS = 5
_DEFAULT_LOOKBACK = 3

_DB_PARAM_MAP: dict[str, str] = {
    "macd_histogram_increasing_pts": "increasing_pts",
    "macd_histogram_flat_pts": "flat_pts",
    "macd_histogram_decreasing_pts": "decreasing_pts",
    "macd_histogram_crossover_bonus_pts": "crossover_bonus_pts",
    "macd_histogram_lookback": "lookback",
}

_TYPE_MAP: dict[str, type] = {
    "increasing_pts": int,
    "flat_pts": int,
    "decreasing_pts": int,
    "crossover_bonus_pts": int,
    "lookback": int,
}


# ---------------------------------------------------------------------------
# MACDHistogramConfig
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MACDHistogramConfig:
    """Immutable configuration for MACD histogram scoring."""

    increasing_pts: int = _DEFAULT_INCREASING_PTS
    flat_pts: int = _DEFAULT_FLAT_PTS
    decreasing_pts: int = _DEFAULT_DECREASING_PTS
    crossover_bonus_pts: int = _DEFAULT_CROSSOVER_BONUS_PTS
    lookback: int = _DEFAULT_LOOKBACK

    @classmethod
    def defaults(cls) -> "MACDHistogramConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "MACDHistogramConfig":
        from sqlalchemy import text

        try:
            rows = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM system_config WHERE category = 'macd_histogram'"
                )
            ).fetchall()
            params = {r.parameter_name: r.parameter_value for r in rows}
        except Exception:
            logger.warning("Failed to load MACD histogram config, using defaults")
            return cls()

        if not params:
            return cls()

        kwargs: dict[str, object] = {}
        for db_name, field_name in _DB_PARAM_MAP.items():
            raw = params.get(db_name)
            if raw is not None:
                try:
                    target_type = _TYPE_MAP[field_name]
                    kwargs[field_name] = target_type(raw)
                except (ValueError, TypeError):
                    logger.warning("Invalid value for %s: %r", db_name, raw)
        return cls(**kwargs)


# ---------------------------------------------------------------------------
# MACDHistogramResult
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MACDHistogramResult:
    """Immutable result from MACD histogram scoring."""

    symbol: str
    timeframe: str
    acceleration_score: int
    crossover_score: int
    total_score: int
    histogram_value: float | None
    acceleration_state: str  # "increasing" | "flat" | "decreasing" | "none"
    crossover_detected: bool
    trade_direction: str


# ---------------------------------------------------------------------------
# MACDHistogramScorer
# ---------------------------------------------------------------------------


class MACDHistogramScorer:
    """Scores MACD histogram based on acceleration and crossover.

    Pure engine: receives histogram values, does NOT query DB.
    """

    def __init__(self, config: MACDHistogramConfig | None = None) -> None:
        self.config = config if config is not None else MACDHistogramConfig.defaults()

    def score(
        self,
        symbol: str,
        timeframe: str,
        histogram_value: float | None,
        previous_histogram_values: list[float] | None = None,
        trade_direction: str = "NONE",
    ) -> MACDHistogramResult:
        """Score MACD histogram based on acceleration and crossover.

        Args:
            symbol: Stock symbol.
            timeframe: Timeframe string.
            histogram_value: Current MACD histogram value, or None.
            previous_histogram_values: List of prior histogram values.
            trade_direction: "LONG", "SHORT", or "NONE".

        Returns:
            MACDHistogramResult with acceleration score, crossover bonus, and total.
        """
        if histogram_value is None:
            return MACDHistogramResult(
                symbol=symbol, timeframe=timeframe,
                acceleration_score=0, crossover_score=0, total_score=0,
                histogram_value=None, acceleration_state="none",
                crossover_detected=False, trade_direction=trade_direction,
            )

        prev = previous_histogram_values or []
        accel_score, accel_state = self._score_acceleration(histogram_value, prev)
        cross_score, cross_detected = self._score_crossover(
            histogram_value, prev, trade_direction,
        )

        return MACDHistogramResult(
            symbol=symbol, timeframe=timeframe,
            acceleration_score=accel_score,
            crossover_score=cross_score,
            total_score=accel_score + cross_score,
            histogram_value=histogram_value,
            acceleration_state=accel_state,
            crossover_detected=cross_detected,
            trade_direction=trade_direction,
        )

    def _score_acceleration(
        self, current: float, previous_values: list[float],
    ) -> tuple[int, str]:
        """Determine acceleration score based on histogram direction."""
        cfg = self.config

        # Negative or zero histogram → always decreasing
        if current <= 0:
            return (cfg.decreasing_pts, "decreasing")

        # No previous values → fallback: positive = flat
        if not previous_values:
            return (cfg.flat_pts, "flat")

        # Respect lookback — only use the last N values
        values = previous_values[-cfg.lookback:]
        earliest = values[0]

        if current > earliest:
            return (cfg.increasing_pts, "increasing")

        # Positive but not increasing → flat
        return (cfg.flat_pts, "flat")

    def _score_crossover(
        self,
        current: float,
        previous_values: list[float],
        trade_direction: str,
    ) -> tuple[int, bool]:
        """Score crossover bonus based on histogram sign change."""
        if not previous_values:
            return (0, False)

        td = trade_direction.upper() if isinstance(trade_direction, str) else "NONE"

        # Use last 2 previous values for crossover detection
        recent = previous_values[-2:] if len(previous_values) >= 2 else previous_values

        # Bullish crossover: any recent value negative AND current positive
        if td == "LONG" and current > 0:
            if any(v < 0 for v in recent):
                return (self.config.crossover_bonus_pts, True)

        # Bearish crossover: any recent value positive AND current negative
        if td == "SHORT" and current < 0:
            if any(v > 0 for v in recent):
                return (self.config.crossover_bonus_pts, True)

        return (0, False)
