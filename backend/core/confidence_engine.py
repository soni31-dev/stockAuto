"""Base confidence score calculation with threshold enforcement.

Combines pattern strength (0-40), EMA alignment (0-20), volume (0-10),
RSI neutral momentum (0-10), and MACD histogram direction (0-10)
into a base confidence score (max 90). Classifies results into
BLOCKED (<60), NORMAL (60-70), or HIGH (>70) confidence tiers.

NOTE: The canonical 6-dimension scoring engine is
`dimension_integration_engine.DimensionIntegrationEngine`. This engine
provides pattern-level base scoring. For full trade gating, use the
6-dimension engine which integrates Order Flow, EMA, RSI, MACD,
S/R+VWAP, and FII/DII with proper weights.

Supports event-based threshold adjustments (Story 5.2) via optional
EventAdjustment parameter that raises the minimum confidence threshold
during high-impact market events.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from backend.core.indicators.ema_engine import EMAResult
from backend.core.indicators.macd_engine import MACDResult
from backend.core.indicators.rsi_engine import RSIResult
from backend.core.pattern_detector import ChartPatternResult, CandleData, PatternResult

if TYPE_CHECKING:
    from backend.services.event_adjustment_service import EventAdjustment

logger = logging.getLogger(__name__)

# Module-level defaults (match database/seeds/confidence_config.sql)
DEFAULT_PATTERN_SCORES = (("single", 20), ("dual", 30), ("triple", 40), ("chart", 40))
DEFAULT_EMA_SCORES = (("both", 20), ("mixed", 10), ("none", 0))
DEFAULT_VOLUME_THRESHOLDS = (("high_pct", 1.5), ("high_score", 10), ("normal_pct", 1.0), ("normal_score", 5))
DEFAULT_VOLUME_AVG_PERIOD = 20
DEFAULT_MIN_CONFIDENCE = 60
DEFAULT_HIGH_CONFIDENCE = 70
DEFAULT_POSITION_SIZE_BONUS = 0.20
MAX_BASE_SCORE = 90

# Confidence level constants
CONFIDENCE_BLOCKED = "BLOCKED"
CONFIDENCE_NORMAL = "NORMAL"
CONFIDENCE_HIGH = "HIGH"

# Block reason constants
BLOCK_CONFIDENCE_TOO_LOW = "CONFIDENCE_TOO_LOW"
BLOCK_EVENT_CONFIDENCE_TOO_LOW = "EVENT_CONFIDENCE_TOO_LOW"
BLOCK_EVENT_TRADING_DISABLED = "EVENT_TRADING_DISABLED"

# DB parameter names → internal field mapping
_DB_PARAM_MAP: dict[str, str] = {
    "confidence_pattern_single": "pattern_single",
    "confidence_pattern_dual": "pattern_dual",
    "confidence_pattern_triple": "pattern_triple",
    "confidence_pattern_chart": "pattern_chart",
    "confidence_ema_both": "ema_both",
    "confidence_ema_mixed": "ema_mixed",
    "confidence_ema_none": "ema_none",
    "confidence_volume_high_pct": "volume_high_pct",
    "confidence_volume_high_score": "volume_high_score",
    "confidence_volume_normal_pct": "volume_normal_pct",
    "confidence_volume_normal_score": "volume_normal_score",
    "confidence_volume_avg_period": "volume_avg_period",
    "confidence_min_threshold": "min_confidence",
    "confidence_high_threshold": "high_threshold",
    "confidence_position_size_bonus": "position_size_bonus",
    "confidence_rsi_optimal_min": "rsi_optimal_min",
    "confidence_rsi_optimal_max": "rsi_optimal_max",
    "confidence_rsi_optimal_points": "rsi_optimal_points",
    "confidence_macd_bullish_points": "macd_bullish_points",
}


@dataclass(frozen=True)
class ConfidenceConfig:
    """Immutable configuration for base confidence scoring parameters."""

    pattern_scores: tuple[tuple[str, int], ...] = DEFAULT_PATTERN_SCORES
    ema_scores: tuple[tuple[str, int], ...] = DEFAULT_EMA_SCORES
    volume_thresholds: tuple[tuple[str, float | int], ...] = DEFAULT_VOLUME_THRESHOLDS
    volume_avg_period: int = DEFAULT_VOLUME_AVG_PERIOD
    min_confidence: int = DEFAULT_MIN_CONFIDENCE
    high_threshold: int = DEFAULT_HIGH_CONFIDENCE
    position_size_bonus: float = DEFAULT_POSITION_SIZE_BONUS
    rsi_optimal_min: float = 40.0
    rsi_optimal_max: float = 60.0
    rsi_optimal_points: int = 10
    macd_bullish_points: int = 10

    @classmethod
    def defaults(cls) -> "ConfidenceConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "ConfidenceConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'confidence'"
                )
            ).fetchall()
        except Exception:
            logger.warning(
                "Failed to load confidence config from DB, using defaults"
            )
            return cls.defaults()

        if not result:
            return cls.defaults()

        # Start with defaults
        pattern_map = dict(DEFAULT_PATTERN_SCORES)
        ema_map = dict(DEFAULT_EMA_SCORES)
        volume_map = dict(DEFAULT_VOLUME_THRESHOLDS)
        vol_avg_period = DEFAULT_VOLUME_AVG_PERIOD
        min_conf = DEFAULT_MIN_CONFIDENCE
        high_thresh = DEFAULT_HIGH_CONFIDENCE
        pos_bonus = DEFAULT_POSITION_SIZE_BONUS
        rsi_optimal_min = 40.0
        rsi_optimal_max = 60.0
        rsi_optimal_points = 10
        macd_bullish_points = 10

        for row in result:
            field = _DB_PARAM_MAP.get(row.parameter_name)
            if field is None:
                continue

            if field == "volume_avg_period":
                vol_avg_period = int(row.parameter_value)
            elif field == "min_confidence":
                min_conf = int(row.parameter_value)
            elif field == "high_threshold":
                high_thresh = int(row.parameter_value)
            elif field == "position_size_bonus":
                pos_bonus = float(row.parameter_value)
            elif field == "rsi_optimal_min":
                rsi_optimal_min = float(row.parameter_value)
            elif field == "rsi_optimal_max":
                rsi_optimal_max = float(row.parameter_value)
            elif field == "rsi_optimal_points":
                rsi_optimal_points = int(row.parameter_value)
            elif field == "macd_bullish_points":
                macd_bullish_points = int(row.parameter_value)
            elif field.startswith("pattern_"):
                key = field.replace("pattern_", "")
                pattern_map[key] = int(row.parameter_value)
            elif field.startswith("ema_"):
                key = field.replace("ema_", "")
                ema_map[key] = int(row.parameter_value)
            elif field.startswith("volume_"):
                key = field.replace("volume_", "")
                if row.data_type == "float":
                    volume_map[key] = float(row.parameter_value)
                else:
                    volume_map[key] = int(row.parameter_value)

        # Reconstruct preserving default ordering
        default_pattern_order = [k for k, _ in DEFAULT_PATTERN_SCORES]
        pattern_scores = tuple(
            (k, pattern_map[k]) for k in default_pattern_order if k in pattern_map
        )
        default_ema_order = [k for k, _ in DEFAULT_EMA_SCORES]
        ema_scores = tuple(
            (k, ema_map[k]) for k in default_ema_order if k in ema_map
        )
        default_vol_order = [k for k, _ in DEFAULT_VOLUME_THRESHOLDS]
        volume_thresholds = tuple(
            (k, volume_map[k]) for k in default_vol_order if k in volume_map
        )

        return cls(
            pattern_scores=pattern_scores,
            ema_scores=ema_scores,
            volume_thresholds=volume_thresholds,
            volume_avg_period=vol_avg_period,
            min_confidence=min_conf,
            high_threshold=high_thresh,
            position_size_bonus=pos_bonus,
            rsi_optimal_min=rsi_optimal_min,
            rsi_optimal_max=rsi_optimal_max,
            rsi_optimal_points=rsi_optimal_points,
            macd_bullish_points=macd_bullish_points,
        )

    def get_pattern_score(self, pattern_type: str) -> int:
        """Get score for a pattern type. Returns 0 for unknown types."""
        for ptype, score in self.pattern_scores:
            if ptype == pattern_type:
                return score
        return 0

    def get_ema_score(self, alignment: str) -> int:
        """Get score for an EMA alignment type. Returns 0 for unknown."""
        for atype, score in self.ema_scores:
            if atype == alignment:
                return score
        return 0

    def _get_volume_threshold(self, key: str) -> float | int:
        """Get a volume threshold value by key."""
        for k, v in self.volume_thresholds:
            if k == key:
                return v
        return 0


@dataclass(frozen=True)
class ConfidenceResult:
    """Base confidence score result for a pattern detection."""

    symbol: str
    timeframe: str
    pattern_score: int
    ema_score: int
    volume_score: int
    total_score: int
    max_possible: int
    trade_allowed: bool
    pattern_name: str
    pattern_type: str
    rsi_score: int = 0
    macd_score: int = 0
    confidence_level: str = CONFIDENCE_NORMAL
    block_reason: str = ""
    position_size_modifier: float = 1.0
    event_adjusted_threshold: int | None = None
    event_active_events: tuple[str, ...] = ()


class BaseConfidenceScorer:
    """Calculates base confidence score from pattern, EMA, volume, RSI, and MACD.

    Max 90 points (pattern 0-40 + EMA 0-20 + volume 0-10 + RSI 0-10 + MACD 0-10).
    Classifies into BLOCKED (<50), NORMAL (50-70), HIGH (>70) tiers.
    """

    def __init__(self, config: ConfidenceConfig | None = None) -> None:
        self.config = config if config is not None else ConfidenceConfig.defaults()

    def classify_pattern(
        self, pattern: PatternResult | ChartPatternResult,
    ) -> str:
        """Classify pattern type from confidence value ranges.

        ChartPatternResult → "chart"
        PatternResult.confidence ≤ 60 → "single"
        PatternResult.confidence 61-69 → "dual"
        PatternResult.confidence ≥ 70 → "triple"
        """
        if isinstance(pattern, ChartPatternResult):
            return "chart"
        if pattern.confidence <= 60:
            return "single"
        elif pattern.confidence <= 69:
            return "dual"
        else:
            return "triple"

    def score_pattern(
        self, pattern: PatternResult | ChartPatternResult,
    ) -> int:
        """Score a pattern based on its classified type."""
        pattern_type = self.classify_pattern(pattern)
        return self.config.get_pattern_score(pattern_type)

    def score_ema_alignment(self, ema_result: EMAResult | None) -> int:
        """Score EMA alignment based on price position relative to EMAs."""
        if ema_result is None:
            return self.config.get_ema_score("none")

        if ema_result.price_above_fast and ema_result.price_above_slow:
            return self.config.get_ema_score("both")
        elif ema_result.price_above_fast or ema_result.price_above_slow:
            return self.config.get_ema_score("mixed")
        else:
            return self.config.get_ema_score("none")

    def score_volume(
        self, candles: list[CandleData], period: int | None = None,
    ) -> int:
        """Score volume relative to recent average.

        Excludes current candle from average calculation.
        Returns 0 if insufficient data.
        """
        avg_period = period or self.config.volume_avg_period

        if len(candles) < 2:
            return 0

        current_volume = candles[-1].volume
        # Exclude current candle from average
        if len(candles) > avg_period:
            historical = candles[-(avg_period + 1):-1]
        else:
            historical = candles[:-1]

        if not historical:
            return 0

        avg_volume = sum(c.volume for c in historical) / len(historical)
        if avg_volume <= 0:
            return 0

        ratio = current_volume / avg_volume

        high_pct = self.config._get_volume_threshold("high_pct")
        high_score = int(self.config._get_volume_threshold("high_score"))
        normal_pct = self.config._get_volume_threshold("normal_pct")
        normal_score = int(self.config._get_volume_threshold("normal_score"))

        if ratio > high_pct:
            return high_score
        elif ratio > normal_pct:
            return normal_score
        else:
            return 0

    def classify_confidence_level(
        self, total_score: int, threshold_override: int | None = None,
    ) -> str:
        """Classify confidence score into BLOCKED, NORMAL, or HIGH tier."""
        threshold = threshold_override if threshold_override is not None else self.config.min_confidence
        if total_score < threshold:
            return CONFIDENCE_BLOCKED
        elif total_score > self.config.high_threshold:
            return CONFIDENCE_HIGH
        else:
            return CONFIDENCE_NORMAL

    def get_block_reason(
        self, confidence_level: str, event_adjusted: bool = False,
    ) -> str:
        """Get block reason for a confidence level. Empty string if not blocked."""
        if confidence_level == CONFIDENCE_BLOCKED:
            return BLOCK_EVENT_CONFIDENCE_TOO_LOW if event_adjusted else BLOCK_CONFIDENCE_TOO_LOW
        return ""

    def get_position_size_modifier(self, confidence_level: str) -> float:
        """Get position size modifier. 0.0=blocked, 1.0=normal, 1.0+bonus=high."""
        if confidence_level == CONFIDENCE_BLOCKED:
            return 0.0
        elif confidence_level == CONFIDENCE_HIGH:
            return 1.0 + self.config.position_size_bonus
        return 1.0

    def score_rsi(self, rsi_result: RSIResult | None) -> int:
        """Score RSI neutral momentum. Optimal range = configured points, else 0."""
        if rsi_result is None or rsi_result.rsi_value is None:
            return 0
        if self.config.rsi_optimal_min <= rsi_result.rsi_value <= self.config.rsi_optimal_max:
            return self.config.rsi_optimal_points
        return 0

    def score_macd(self, macd_result: MACDResult | None) -> int:
        """Score MACD histogram direction. Increasing = configured points, else 0."""
        if macd_result is None:
            return 0
        if macd_result.histogram_increasing:
            return self.config.macd_bullish_points
        return 0

    def calculate(
        self,
        pattern: PatternResult | ChartPatternResult,
        ema_result: EMAResult | None,
        candles: list[CandleData],
        rsi_result: RSIResult | None = None,
        macd_result: MACDResult | None = None,
        event_adjustment: EventAdjustment | None = None,
    ) -> ConfidenceResult:
        """Calculate base confidence score for a pattern detection.

        Combines pattern (0-40) + EMA (0-20) + volume (0-10) +
        RSI (0-10) + MACD (0-10) = max 90.

        If event_adjustment is provided, the confidence threshold is raised
        and trading may be blocked entirely for disabled events.
        """
        pattern_type = self.classify_pattern(pattern)
        pattern_score = self.config.get_pattern_score(pattern_type)
        ema_score = self.score_ema_alignment(ema_result)
        volume_score = self.score_volume(candles)
        rsi_score = self.score_rsi(rsi_result)
        macd_score = self.score_macd(macd_result)

        total = pattern_score + ema_score + volume_score + rsi_score + macd_score

        # Event adjustment: check trading disabled first
        event_adjusted_threshold: int | None = None
        event_active_events: tuple[str, ...] = ()
        effective_threshold = self.config.min_confidence

        if event_adjustment is not None:
            event_active_events = event_adjustment.active_events
            if not event_adjustment.trading_enabled:
                logger.info(
                    "Trade blocked for %s on %s: %s (events=%s)",
                    pattern.symbol,
                    pattern.timeframe,
                    BLOCK_EVENT_TRADING_DISABLED,
                    event_active_events,
                )
                return ConfidenceResult(
                    symbol=pattern.symbol,
                    timeframe=pattern.timeframe,
                    pattern_score=pattern_score,
                    ema_score=ema_score,
                    volume_score=volume_score,
                    total_score=total,
                    max_possible=MAX_BASE_SCORE,
                    trade_allowed=False,
                    pattern_name=pattern.name,
                    pattern_type=pattern_type,
                    rsi_score=rsi_score,
                    macd_score=macd_score,
                    confidence_level=CONFIDENCE_BLOCKED,
                    block_reason=BLOCK_EVENT_TRADING_DISABLED,
                    position_size_modifier=0.0,
                    event_adjusted_threshold=None,
                    event_active_events=event_active_events,
                )

            if event_adjustment.total_confidence_adjustment != 0:
                adjusted = self.config.min_confidence + event_adjustment.total_confidence_adjustment
                effective_threshold = max(0, min(adjusted, 100))
                event_adjusted_threshold = effective_threshold
                if adjusted > 100:
                    logger.warning(
                        "Confidence threshold clamped to 100 (was %d)", adjusted,
                    )

        has_event_adjustment = event_adjusted_threshold is not None
        confidence_level = self.classify_confidence_level(total, effective_threshold if has_event_adjustment else None)
        trade_allowed = confidence_level != CONFIDENCE_BLOCKED
        block_reason = self.get_block_reason(confidence_level, event_adjusted=has_event_adjustment)
        position_size_modifier = self.get_position_size_modifier(confidence_level)

        if not trade_allowed:
            logger.info(
                "Trade blocked for %s on %s: %s (score=%d, threshold=%d)",
                pattern.symbol,
                pattern.timeframe,
                block_reason,
                total,
                effective_threshold,
            )

        return ConfidenceResult(
            symbol=pattern.symbol,
            timeframe=pattern.timeframe,
            pattern_score=pattern_score,
            ema_score=ema_score,
            volume_score=volume_score,
            total_score=total,
            max_possible=MAX_BASE_SCORE,
            trade_allowed=trade_allowed,
            pattern_name=pattern.name,
            pattern_type=pattern_type,
            rsi_score=rsi_score,
            macd_score=macd_score,
            confidence_level=confidence_level,
            block_reason=block_reason,
            position_size_modifier=position_size_modifier,
            event_adjusted_threshold=event_adjusted_threshold,
            event_active_events=event_active_events,
        )

    def calculate_batch(
        self,
        entries: list[
            tuple[
                PatternResult | ChartPatternResult,
                EMAResult | None,
                list[CandleData],
                RSIResult | None,
                MACDResult | None,
            ]
            | tuple[
                PatternResult | ChartPatternResult,
                EMAResult | None,
                list[CandleData],
            ]
        ],
        event_adjustment: EventAdjustment | None = None,
    ) -> list[ConfidenceResult]:
        """Batch calculate confidence for multiple entries.

        Per-entry error handling: bad entries are skipped with a warning.
        Accepts 3-tuples (backward compat) or 5-tuples (with RSI/MACD).
        event_adjustment is applied uniformly to all entries in the batch.
        """
        results: list[ConfidenceResult] = []

        for entry in entries:
            try:
                if len(entry) == 5:
                    pattern, ema_result, candles, rsi_result, macd_result = entry
                else:
                    pattern, ema_result, candles = entry
                    rsi_result = None
                    macd_result = None
                result = self.calculate(
                    pattern, ema_result, candles, rsi_result, macd_result,
                    event_adjustment=event_adjustment,
                )
                results.append(result)
            except Exception:
                logger.warning(
                    "Error calculating confidence for entry %d, skipping",
                    len(results) + 1,
                )

        return results
