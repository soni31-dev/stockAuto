"""EMA Gradient Scoring engine.

Story 9.1: EMA Gradient Scoring (25 pts max).

Scores EMA alignment quality (fast vs slow) and slope strength.
Aligned EMAs award 15 pts; slope strength adds 0/5/10 pts.
Total max = 25 pts.

Contains:
- EMAGradientConfig: Frozen dataclass for scoring configuration
- EMAGradientResult: Frozen dataclass for scoring results
- EMAGradientScorer: Engine class that calculates gradient scores
"""

import logging
from dataclasses import dataclass

from backend.core.indicators.ema_engine import EMACalculator, EMAResult
from backend.core.pattern_detector import CandleData

logger = logging.getLogger(__name__)

# Module-level defaults
_DEFAULT_ALIGNMENT_POINTS = 15
_DEFAULT_STEEP_SLOPE_POINTS = 10
_DEFAULT_MODERATE_SLOPE_POINTS = 5
_DEFAULT_STEEP_THRESHOLD_PCT = 0.5
_DEFAULT_MODERATE_THRESHOLD_PCT = 0.2
_DEFAULT_SLOPE_LOOKBACK = 3

# DB parameter names → class field names
_EMA_GRADIENT_DB_PARAM_MAP: dict[str, str] = {
    "ema_gradient_alignment_points": "alignment_points",
    "ema_gradient_steep_slope_points": "steep_slope_points",
    "ema_gradient_moderate_slope_points": "moderate_slope_points",
    "ema_gradient_steep_threshold_pct": "steep_threshold_pct",
    "ema_gradient_moderate_threshold_pct": "moderate_threshold_pct",
    "ema_gradient_slope_lookback": "slope_lookback",
}


@dataclass(frozen=True)
class EMAGradientConfig:
    """Immutable configuration for EMA gradient scoring."""

    alignment_points: int = _DEFAULT_ALIGNMENT_POINTS
    steep_slope_points: int = _DEFAULT_STEEP_SLOPE_POINTS
    moderate_slope_points: int = _DEFAULT_MODERATE_SLOPE_POINTS
    steep_threshold_pct: float = _DEFAULT_STEEP_THRESHOLD_PCT
    moderate_threshold_pct: float = _DEFAULT_MODERATE_THRESHOLD_PCT
    slope_lookback: int = _DEFAULT_SLOPE_LOOKBACK

    @classmethod
    def defaults(cls) -> "EMAGradientConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "EMAGradientConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'ema_gradient'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load EMA gradient config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        alignment_points = _DEFAULT_ALIGNMENT_POINTS
        steep_slope_points = _DEFAULT_STEEP_SLOPE_POINTS
        moderate_slope_points = _DEFAULT_MODERATE_SLOPE_POINTS
        steep_threshold_pct = _DEFAULT_STEEP_THRESHOLD_PCT
        moderate_threshold_pct = _DEFAULT_MODERATE_THRESHOLD_PCT
        slope_lookback = _DEFAULT_SLOPE_LOOKBACK

        for row in result:
            field = _EMA_GRADIENT_DB_PARAM_MAP.get(row.parameter_name)
            try:
                if field == "alignment_points":
                    alignment_points = int(row.parameter_value)
                elif field == "steep_slope_points":
                    steep_slope_points = int(row.parameter_value)
                elif field == "moderate_slope_points":
                    moderate_slope_points = int(row.parameter_value)
                elif field == "steep_threshold_pct":
                    steep_threshold_pct = float(row.parameter_value)
                elif field == "moderate_threshold_pct":
                    moderate_threshold_pct = float(row.parameter_value)
                elif field == "slope_lookback":
                    slope_lookback = int(row.parameter_value)
            except (ValueError, TypeError) as exc:
                logger.warning(
                    "Invalid EMA gradient config value for %s: %s, using default",
                    row.parameter_name, exc,
                )

        return cls(
            alignment_points=alignment_points,
            steep_slope_points=steep_slope_points,
            moderate_slope_points=moderate_slope_points,
            steep_threshold_pct=steep_threshold_pct,
            moderate_threshold_pct=moderate_threshold_pct,
            slope_lookback=slope_lookback,
        )


@dataclass(frozen=True)
class EMAGradientResult:
    """Immutable result from EMA gradient scoring."""

    symbol: str
    timeframe: str
    alignment_score: int
    slope_score: int
    total_score: int
    is_aligned: bool
    slope_pct: float
    trade_direction: str  # "LONG", "SHORT", or "NONE"


class EMAGradientScorer:
    """Scores EMA gradient based on alignment quality and slope strength.

    Pure engine: receives EMAResult and candle data, does NOT query DB.
    """

    def __init__(self, config: EMAGradientConfig | None = None) -> None:
        self.config = config if config is not None else EMAGradientConfig.defaults()
        self._ema_calculator = EMACalculator()

    def score(
        self, ema_result: EMAResult, candles: list[CandleData],
    ) -> EMAGradientResult:
        """Score EMA gradient based on alignment and slope.

        Args:
            ema_result: Computed EMA values (fast_ema, slow_ema).
            candles: Raw candle data for slope calculation.

        Returns:
            EMAGradientResult with alignment score, slope score, and total.
        """
        symbol = ema_result.symbol
        timeframe = ema_result.timeframe

        # 1. Check for None EMAs
        if ema_result.fast_ema is None or ema_result.slow_ema is None:
            return EMAGradientResult(
                symbol=symbol, timeframe=timeframe,
                alignment_score=0, slope_score=0, total_score=0,
                is_aligned=False, slope_pct=0.0, trade_direction="NONE",
            )

        # 2. Determine alignment
        fast = ema_result.fast_ema
        slow = ema_result.slow_ema

        if fast > slow:
            trade_direction = "LONG"
            is_aligned = True
        elif fast < slow:
            trade_direction = "SHORT"
            is_aligned = True
        else:
            trade_direction = "NONE"
            is_aligned = False

        if not is_aligned:
            return EMAGradientResult(
                symbol=symbol, timeframe=timeframe,
                alignment_score=0, slope_score=0, total_score=0,
                is_aligned=False, slope_pct=0.0, trade_direction="NONE",
            )

        # 3. Alignment score
        alignment_score = self.config.alignment_points

        # 4. Calculate slope
        slope_pct = self._calculate_slope_pct(
            candles, ema_result.fast_period, self.config.slope_lookback,
        )

        # 5. Slope score based on thresholds
        abs_slope = abs(slope_pct)
        if abs_slope > self.config.steep_threshold_pct:
            slope_score = self.config.steep_slope_points
        elif abs_slope >= self.config.moderate_threshold_pct:
            slope_score = self.config.moderate_slope_points
        else:
            slope_score = 0

        total_score = alignment_score + slope_score

        logger.info(
            "EMA gradient: symbol=%s tf=%s direction=%s alignment=%d slope=%.4f%% slope_score=%d total=%d",
            symbol, timeframe, trade_direction, alignment_score,
            slope_pct, slope_score, total_score,
        )

        return EMAGradientResult(
            symbol=symbol, timeframe=timeframe,
            alignment_score=alignment_score, slope_score=slope_score,
            total_score=total_score, is_aligned=True,
            slope_pct=slope_pct, trade_direction=trade_direction,
        )

    def _calculate_slope_pct(
        self, candles: list[CandleData], fast_period: int, lookback: int,
    ) -> float:
        """Calculate percentage change of fast EMA over lookback window.

        Returns 0.0 if insufficient data.
        """
        if not candles or fast_period <= 0:
            return 0.0

        closes = [float(c.close) for c in candles]
        ema_values = self._ema_calculator.calculate_ema(closes, fast_period)

        if len(ema_values) < lookback:
            return 0.0

        ema_recent = ema_values[-1]
        ema_prev = ema_values[-lookback]

        if ema_prev == 0.0:
            return 0.0

        return (ema_recent - ema_prev) / ema_prev * 100
