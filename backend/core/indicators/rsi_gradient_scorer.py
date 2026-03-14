"""RSI Gradient Scorer — Story 13.2.

Scores RSI with zone-based scoring and gradient bonus:
- Optimal (50-60): 15 pts
- Acceptable (40-50, 60-70): 10 pts
- Intermediate (30-40): 7 pts
- Extreme (<30, >70): 5 pts
- Gradient bonus: +5 pts if RSI direction aligns with trade

Contains:
- RSIGradientConfig: Frozen dataclass for scoring parameters
- RSIGradientResult: Frozen dataclass for scoring output
- RSIGradientScorer: Pure engine scoring RSI zones and gradient
"""

import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Module-level defaults
# ---------------------------------------------------------------------------

_DEFAULT_OPTIMAL_MIN = 50
_DEFAULT_OPTIMAL_MAX = 60
_DEFAULT_OPTIMAL_PTS = 15
_DEFAULT_ACCEPTABLE_PTS = 10
_DEFAULT_INTERMEDIATE_PTS = 7
_DEFAULT_EXTREME_PTS = 5
_DEFAULT_GRADIENT_BONUS_PTS = 5
_DEFAULT_GRADIENT_LOOKBACK = 3

_DB_PARAM_MAP: dict[str, str] = {
    "rsi_gradient_optimal_min": "optimal_min",
    "rsi_gradient_optimal_max": "optimal_max",
    "rsi_gradient_optimal_pts": "optimal_pts",
    "rsi_gradient_acceptable_pts": "acceptable_pts",
    "rsi_gradient_intermediate_pts": "intermediate_pts",
    "rsi_gradient_extreme_pts": "extreme_pts",
    "rsi_gradient_bonus_pts": "gradient_bonus_pts",
    "rsi_gradient_lookback": "gradient_lookback",
}

_TYPE_MAP: dict[str, type] = {
    "optimal_min": int,
    "optimal_max": int,
    "optimal_pts": int,
    "acceptable_pts": int,
    "intermediate_pts": int,
    "extreme_pts": int,
    "gradient_bonus_pts": int,
    "gradient_lookback": int,
}


# ---------------------------------------------------------------------------
# RSIGradientConfig
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RSIGradientConfig:
    """Immutable configuration for RSI gradient scoring."""

    optimal_min: int = _DEFAULT_OPTIMAL_MIN
    optimal_max: int = _DEFAULT_OPTIMAL_MAX
    optimal_pts: int = _DEFAULT_OPTIMAL_PTS
    acceptable_pts: int = _DEFAULT_ACCEPTABLE_PTS
    intermediate_pts: int = _DEFAULT_INTERMEDIATE_PTS
    extreme_pts: int = _DEFAULT_EXTREME_PTS
    gradient_bonus_pts: int = _DEFAULT_GRADIENT_BONUS_PTS
    gradient_lookback: int = _DEFAULT_GRADIENT_LOOKBACK

    @classmethod
    def defaults(cls) -> "RSIGradientConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "RSIGradientConfig":
        from sqlalchemy import text

        try:
            rows = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM system_config WHERE category = 'rsi_gradient'"
                )
            ).fetchall()
            params = {r.parameter_name: r.parameter_value for r in rows}
        except Exception:
            logger.warning("Failed to load RSI gradient config, using defaults")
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
# RSIGradientResult
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RSIGradientResult:
    """Immutable result from RSI gradient scoring."""

    symbol: str
    timeframe: str
    zone_score: int
    gradient_score: int
    total_score: int
    rsi_value: float | None
    rsi_zone: str       # "optimal" | "acceptable" | "intermediate" | "extreme" | "none"
    gradient_direction: str  # "increasing" | "decreasing" | "flat" | "none"
    trade_direction: str


# ---------------------------------------------------------------------------
# RSIGradientScorer
# ---------------------------------------------------------------------------


class RSIGradientScorer:
    """Scores RSI based on zone placement and gradient direction.

    Pure engine: receives RSI value and previous values, does NOT query DB.
    """

    def __init__(self, config: RSIGradientConfig | None = None) -> None:
        self.config = config if config is not None else RSIGradientConfig.defaults()

    def score(
        self,
        symbol: str,
        timeframe: str,
        rsi_value: float | None,
        previous_rsi_values: list[float] | None = None,
        trade_direction: str = "NONE",
    ) -> RSIGradientResult:
        """Score RSI based on zone and gradient.

        Args:
            symbol: Stock symbol.
            timeframe: Timeframe string.
            rsi_value: Current RSI value (0-100), or None.
            previous_rsi_values: List of prior RSI values for gradient calc.
            trade_direction: "LONG", "SHORT", or "NONE".

        Returns:
            RSIGradientResult with zone score, gradient bonus, and total.
        """
        if rsi_value is None:
            return RSIGradientResult(
                symbol=symbol, timeframe=timeframe,
                zone_score=0, gradient_score=0, total_score=0,
                rsi_value=None, rsi_zone="none",
                gradient_direction="none", trade_direction=trade_direction,
            )

        zone_score, rsi_zone = self._score_zone(rsi_value)
        gradient_score, gradient_direction = self._score_gradient(
            rsi_value, previous_rsi_values or [], trade_direction,
        )

        return RSIGradientResult(
            symbol=symbol, timeframe=timeframe,
            zone_score=zone_score,
            gradient_score=gradient_score,
            total_score=zone_score + gradient_score,
            rsi_value=rsi_value,
            rsi_zone=rsi_zone,
            gradient_direction=gradient_direction,
            trade_direction=trade_direction,
        )

    def _score_zone(self, rsi: float) -> tuple[int, str]:
        """Determine zone score based on RSI value."""
        cfg = self.config

        if cfg.optimal_min <= rsi <= cfg.optimal_max:
            return (cfg.optimal_pts, "optimal")

        # Acceptable: 40-50 or 60-70 (using boundaries relative to optimal)
        acceptable_lower_min = cfg.optimal_min - 10  # 40
        acceptable_upper_max = cfg.optimal_max + 10  # 70

        if acceptable_lower_min <= rsi < cfg.optimal_min:
            return (cfg.acceptable_pts, "acceptable")
        if cfg.optimal_max < rsi <= acceptable_upper_max:
            return (cfg.acceptable_pts, "acceptable")

        # Intermediate: 30-40
        intermediate_min = acceptable_lower_min - 10  # 30
        if intermediate_min <= rsi < acceptable_lower_min:
            return (cfg.intermediate_pts, "intermediate")

        # Extreme: <30 or >70
        return (cfg.extreme_pts, "extreme")

    def _score_gradient(
        self,
        current_rsi: float,
        previous_values: list[float],
        trade_direction: str,
    ) -> tuple[int, str]:
        """Score gradient bonus based on RSI direction alignment."""
        if not previous_values:
            return (0, "none")

        # Respect gradient_lookback — only use the last N values
        values = previous_values[-self.config.gradient_lookback:]
        earliest = values[0]
        if current_rsi > earliest:
            direction = "increasing"
        elif current_rsi < earliest:
            direction = "decreasing"
        else:
            direction = "flat"

        td = trade_direction.upper() if isinstance(trade_direction, str) else "NONE"

        if direction == "increasing" and td == "LONG":
            return (self.config.gradient_bonus_pts, direction)
        if direction == "decreasing" and td == "SHORT":
            return (self.config.gradient_bonus_pts, direction)

        return (0, direction)
