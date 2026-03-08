"""Base confidence score calculation.

Combines pattern strength (0-40), EMA alignment (0-20), and volume (0-10)
into a base confidence score (max 70 in Phase 0.3). Does NOT implement
RSI/MACD scoring (Story 3.6) or threshold enforcement logic (Story 3.7).
"""

import logging
from dataclasses import dataclass

from backend.core.indicators.ema_engine import EMAResult
from backend.core.pattern_detector import ChartPatternResult, CandleData, PatternResult

logger = logging.getLogger(__name__)

# Module-level defaults (match database/seeds/confidence_config.sql)
DEFAULT_PATTERN_SCORES = (("single", 20), ("dual", 30), ("triple", 40), ("chart", 40))
DEFAULT_EMA_SCORES = (("both", 20), ("mixed", 10), ("none", 0))
DEFAULT_VOLUME_THRESHOLDS = (("high_pct", 1.5), ("high_score", 10), ("normal_pct", 1.0), ("normal_score", 5))
DEFAULT_VOLUME_AVG_PERIOD = 20
DEFAULT_MIN_CONFIDENCE = 50
MAX_BASE_SCORE = 70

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
}


@dataclass(frozen=True)
class ConfidenceConfig:
    """Immutable configuration for base confidence scoring parameters."""

    pattern_scores: tuple[tuple[str, int], ...] = DEFAULT_PATTERN_SCORES
    ema_scores: tuple[tuple[str, int], ...] = DEFAULT_EMA_SCORES
    volume_thresholds: tuple[tuple[str, float | int], ...] = DEFAULT_VOLUME_THRESHOLDS
    volume_avg_period: int = DEFAULT_VOLUME_AVG_PERIOD
    min_confidence: int = DEFAULT_MIN_CONFIDENCE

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

        for row in result:
            field = _DB_PARAM_MAP.get(row.parameter_name)
            if field is None:
                continue

            if field == "volume_avg_period":
                vol_avg_period = int(row.parameter_value)
            elif field == "min_confidence":
                min_conf = int(row.parameter_value)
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


class BaseConfidenceScorer:
    """Calculates base confidence score from pattern, EMA, and volume.

    Phase 0.3: max 70 points (pattern 0-40 + EMA 0-20 + volume 0-10).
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

    def calculate(
        self,
        pattern: PatternResult | ChartPatternResult,
        ema_result: EMAResult | None,
        candles: list[CandleData],
    ) -> ConfidenceResult:
        """Calculate base confidence score for a pattern detection.

        Combines pattern (0-40) + EMA (0-20) + volume (0-10) = max 70.
        """
        pattern_type = self.classify_pattern(pattern)
        pattern_score = self.config.get_pattern_score(pattern_type)
        ema_score = self.score_ema_alignment(ema_result)
        volume_score = self.score_volume(candles)

        total = pattern_score + ema_score + volume_score
        trade_allowed = total >= self.config.min_confidence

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
        )

    def calculate_batch(
        self,
        entries: list[
            tuple[
                PatternResult | ChartPatternResult,
                EMAResult | None,
                list[CandleData],
            ]
        ],
    ) -> list[ConfidenceResult]:
        """Batch calculate confidence for multiple entries.

        Per-entry error handling: bad entries are skipped with a warning.
        """
        results: list[ConfidenceResult] = []

        for entry in entries:
            try:
                pattern, ema_result, candles = entry
                result = self.calculate(pattern, ema_result, candles)
                results.append(result)
            except Exception:
                logger.warning(
                    "Error calculating confidence for entry %d, skipping",
                    len(results) + 1,
                )

        return results
