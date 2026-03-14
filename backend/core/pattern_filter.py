"""Regime-based pattern filtering engine.

Story 6.5: Regime-Based Pattern Filtering.
Filters detected patterns based on current market regime to avoid
false signals in incompatible conditions.

- RANGING: Only allows reversal patterns (configurable)
- VOLATILE: Only allows high-confidence patterns (>= threshold)
- TRENDING/NEUTRAL: All patterns allowed
"""

import logging
from dataclasses import dataclass

from backend.core.market_regime import MarketRegime
from backend.core.pattern_detector import ChartPatternResult, PatternResult

logger = logging.getLogger(__name__)

# Module-level defaults
DEFAULT_ENABLE_PATTERN_FILTERING = True
DEFAULT_RANGING_ALLOWED_TYPES: tuple[str, ...] = ("reversal",)
DEFAULT_VOLATILE_MIN_CONFIDENCE = 70  # baseline 60 + modifier 10
_VOLATILE_BASELINE = 60

# DB parameter names → processing keys
_DB_PARAM_MAP: dict[str, str] = {
    "pattern_filter_enabled": "enabled",
    "pattern_filter_ranging_allowed_types": "ranging_allowed_types",
    "pattern_filter_volatile_min_modifier": "volatile_min_modifier",
}

# Pattern type classification map (from pattern_detector.py patterns)
PATTERN_TYPE_MAP: dict[str, str] = {
    # Single-candle REVERSAL patterns
    "Hammer": "reversal",
    "Shooting Star": "reversal",
    "Doji": "reversal",
    "Marubozu": "continuation",  # strong momentum, continuation signal
    # Dual-candle REVERSAL patterns
    "Bullish Engulfing": "reversal",
    "Bearish Engulfing": "reversal",
    "Piercing Pattern": "reversal",
    "Dark Cloud Cover": "reversal",
    # Triple-candle patterns
    "Morning Star": "reversal",
    "Evening Star": "reversal",
    "Three White Soldiers": "continuation",  # strong directional
    "Three Black Crows": "continuation",  # strong directional
    # Chart REVERSAL patterns
    "Double Top": "reversal",
    "Double Bottom": "reversal",
    "Head & Shoulders": "reversal",
    # Chart BREAKOUT patterns
    "Triangle Breakout": "breakout",
    # SPECIAL patterns
    "Fake Breakout": "special",  # reversal-intent but special detection
}


def get_pattern_type(pattern_name: str) -> str | None:
    """Look up pattern type from PATTERN_TYPE_MAP. Returns None for unrecognized patterns."""
    return PATTERN_TYPE_MAP.get(pattern_name)


@dataclass(frozen=True)
class PatternFilterConfig:
    """Immutable configuration for regime-based pattern filtering."""

    enabled: bool = DEFAULT_ENABLE_PATTERN_FILTERING
    ranging_allowed_types: tuple[str, ...] = tuple(DEFAULT_RANGING_ALLOWED_TYPES)
    volatile_min_confidence: int = DEFAULT_VOLATILE_MIN_CONFIDENCE

    @classmethod
    def defaults(cls) -> "PatternFilterConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "PatternFilterConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'pattern_filtering'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load pattern filter config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        enabled = DEFAULT_ENABLE_PATTERN_FILTERING
        ranging_allowed_types: list[str] = list(DEFAULT_RANGING_ALLOWED_TYPES)
        volatile_min_confidence = DEFAULT_VOLATILE_MIN_CONFIDENCE

        for row in result:
            field = _DB_PARAM_MAP.get(row.parameter_name)
            if field == "enabled":
                enabled = row.parameter_value.lower() in ("true", "1", "yes")
            elif field == "ranging_allowed_types":
                ranging_allowed_types = [
                    t.strip() for t in row.parameter_value.split(",") if t.strip()
                ]
            elif field == "volatile_min_modifier":
                volatile_min_confidence = _VOLATILE_BASELINE + int(row.parameter_value)

        return cls(
            enabled=enabled,
            ranging_allowed_types=tuple(ranging_allowed_types),
            volatile_min_confidence=volatile_min_confidence,
        )


@dataclass(frozen=True)
class PatternFilterResult:
    """Result of regime-based pattern filtering evaluation."""

    pattern_name: str
    pattern_type: str | None
    regime: str
    allowed: bool
    reason: str | None


class RegimePatternFilter:
    """Evaluates patterns against market regime filtering rules."""

    def __init__(self, config: PatternFilterConfig | None = None) -> None:
        self.config = config if config is not None else PatternFilterConfig.defaults()
        self._filter_stats: dict[str, int] = {}

    def evaluate(
        self, pattern: PatternResult | ChartPatternResult, regime: MarketRegime
    ) -> PatternFilterResult:
        """Evaluate a single pattern against regime filtering rules.

        Returns PatternFilterResult indicating whether the pattern is allowed.
        """
        pattern_type = get_pattern_type(pattern.name)
        regime_value = regime.value

        # Filter disabled — allow everything
        if not self.config.enabled:
            logger.info("Pattern filter disabled, allowing %s", pattern.name)
            return PatternFilterResult(
                pattern_name=pattern.name,
                pattern_type=pattern_type,
                regime=regime_value,
                allowed=True,
                reason=None,
            )

        # TRENDING and NEUTRAL — allow all patterns
        if regime in (MarketRegime.TRENDING, MarketRegime.NEUTRAL):
            return PatternFilterResult(
                pattern_name=pattern.name,
                pattern_type=pattern_type,
                regime=regime_value,
                allowed=True,
                reason=None,
            )

        # VOLATILE — unrecognized patterns must be blocked
        if pattern_type is None and regime == MarketRegime.VOLATILE:
            reason = (
                "Unrecognized pattern not allowed in VOLATILE regime: "
                f"{pattern.name}"
            )
            logger.info(
                "REGIME_PATTERN_MISMATCH: %s type=UNRECOGNIZED regime=%s — %s",
                pattern.name,
                regime_value,
                reason,
            )
            self._filter_stats[regime_value] = (
                self._filter_stats.get(regime_value, 0) + 1
            )
            return PatternFilterResult(
                pattern_name=pattern.name,
                pattern_type=None,
                regime=regime_value,
                allowed=False,
                reason="UNRECOGNIZED_PATTERN_IN_VOLATILE",
            )

        # Unrecognized pattern in non-VOLATILE regime — allow with warning
        if pattern_type is None:
            logger.warning(
                "Pattern not classified: %s, allowing by default", pattern.name
            )
            return PatternFilterResult(
                pattern_name=pattern.name,
                pattern_type=None,
                regime=regime_value,
                allowed=True,
                reason=None,
            )

        # RANGING — only allowed pattern types pass
        if regime == MarketRegime.RANGING:
            if pattern_type not in self.config.ranging_allowed_types:
                reason = (
                    f"Pattern type not allowed in RANGING regime: "
                    f"{pattern.name} ({pattern_type})"
                )
                logger.info(
                    "REGIME_PATTERN_MISMATCH: %s type=%s regime=%s — %s",
                    pattern.name,
                    pattern_type,
                    regime_value,
                    reason,
                )
                self._filter_stats[regime_value] = (
                    self._filter_stats.get(regime_value, 0) + 1
                )
                return PatternFilterResult(
                    pattern_name=pattern.name,
                    pattern_type=pattern_type,
                    regime=regime_value,
                    allowed=False,
                    reason=reason,
                )
            return PatternFilterResult(
                pattern_name=pattern.name,
                pattern_type=pattern_type,
                regime=regime_value,
                allowed=True,
                reason=None,
            )

        # VOLATILE — only high-confidence patterns pass
        if regime == MarketRegime.VOLATILE:
            if pattern.confidence < self.config.volatile_min_confidence:
                reason = (
                    f"Pattern reliability too low for VOLATILE regime: "
                    f"{pattern.name} confidence={pattern.confidence} "
                    f"(min={self.config.volatile_min_confidence})"
                )
                logger.info(
                    "REGIME_PATTERN_MISMATCH: %s type=%s regime=%s — %s",
                    pattern.name,
                    pattern_type,
                    regime_value,
                    reason,
                )
                self._filter_stats[regime_value] = (
                    self._filter_stats.get(regime_value, 0) + 1
                )
                return PatternFilterResult(
                    pattern_name=pattern.name,
                    pattern_type=pattern_type,
                    regime=regime_value,
                    allowed=False,
                    reason=reason,
                )
            return PatternFilterResult(
                pattern_name=pattern.name,
                pattern_type=pattern_type,
                regime=regime_value,
                allowed=True,
                reason=None,
            )

        # Fallback (should not reach here)
        return PatternFilterResult(
            pattern_name=pattern.name,
            pattern_type=pattern_type,
            regime=regime_value,
            allowed=True,
            reason=None,
        )

    def evaluate_batch(
        self,
        patterns: list[PatternResult | ChartPatternResult],
        regime: MarketRegime,
    ) -> list[PatternFilterResult]:
        """Evaluate a batch of patterns against regime filtering rules."""
        return [self.evaluate(p, regime) for p in patterns]

    def get_filter_stats(self) -> dict[str, int]:
        """Return counts of blocked patterns per regime."""
        return dict(self._filter_stats)

    def reset_stats(self) -> None:
        """Clear filter statistics counters."""
        self._filter_stats.clear()
