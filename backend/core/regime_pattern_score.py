"""Regime-conditional pattern confidence adjustment.

The existing pattern_filter.py is binary (allow/block). This module is a
graduated adjustment: each (pattern_type, regime) pair gets a confidence
delta added to the pattern's base confidence. Trades still go through the
6-dim integration; the regime adjustment just nudges scores.

Defaults (signed deltas, applied to the dimension-integrated final score):

  TRENDING:  breakout +10  continuation +5   reversal -10
  RANGING:   reversal +10  continuation -5   breakout -15
  VOLATILE:  any -10 (we already filter unrecognised; this nudges everything down)
  NEUTRAL:   no adjustment

Pure function — caller passes pattern_name and regime; module returns delta.
"""

from __future__ import annotations

from dataclasses import dataclass

from backend.core.pattern_filter import get_pattern_type


@dataclass(frozen=True)
class RegimePatternConfig:
    """Configuration for regime-pattern score adjustments."""

    enabled: bool = True

    # (regime, pattern_type) → delta
    trending_breakout: int = 10
    trending_continuation: int = 5
    trending_reversal: int = -10

    ranging_reversal: int = 10
    ranging_continuation: int = -5
    ranging_breakout: int = -15

    volatile_any: int = -10
    neutral_any: int = 0
    unknown_any: int = 0

    @classmethod
    def defaults(cls) -> "RegimePatternConfig":
        return cls()


@dataclass(frozen=True)
class RegimePatternAdjustment:
    """Result of regime-pattern lookup."""

    pattern_name: str
    pattern_type: str | None
    regime: str
    delta: int
    reason: str


_REGIME_VALUES = {"TRENDING", "RANGING", "VOLATILE", "NEUTRAL"}


def get_regime_adjustment(
    pattern_name: str,
    regime: str,
    config: RegimePatternConfig | None = None,
) -> RegimePatternAdjustment:
    """Look up the (pattern_type, regime) confidence delta.

    Returns 0 delta when the matrix has no rule (e.g. NEUTRAL).
    """
    cfg = config if config is not None else RegimePatternConfig.defaults()
    pattern_type = get_pattern_type(pattern_name)
    regime_u = (regime or "").upper()

    if not cfg.enabled:
        return RegimePatternAdjustment(
            pattern_name, pattern_type, regime_u, 0, "DISABLED",
        )

    if regime_u not in _REGIME_VALUES:
        return RegimePatternAdjustment(
            pattern_name, pattern_type, regime_u, 0, "UNKNOWN_REGIME",
        )

    if regime_u == "NEUTRAL":
        return RegimePatternAdjustment(
            pattern_name, pattern_type, regime_u, cfg.neutral_any, "NEUTRAL_REGIME",
        )

    if regime_u == "VOLATILE":
        return RegimePatternAdjustment(
            pattern_name, pattern_type, regime_u, cfg.volatile_any, "VOLATILE_PENALTY",
        )

    if pattern_type is None:
        return RegimePatternAdjustment(
            pattern_name, None, regime_u, cfg.unknown_any, "UNKNOWN_PATTERN",
        )

    if regime_u == "TRENDING":
        delta = {
            "breakout": cfg.trending_breakout,
            "continuation": cfg.trending_continuation,
            "reversal": cfg.trending_reversal,
        }.get(pattern_type, 0)
        return RegimePatternAdjustment(
            pattern_name, pattern_type, regime_u, delta,
            f"TRENDING_{pattern_type.upper()}",
        )

    if regime_u == "RANGING":
        delta = {
            "reversal": cfg.ranging_reversal,
            "continuation": cfg.ranging_continuation,
            "breakout": cfg.ranging_breakout,
        }.get(pattern_type, 0)
        return RegimePatternAdjustment(
            pattern_name, pattern_type, regime_u, delta,
            f"RANGING_{pattern_type.upper()}",
        )

    return RegimePatternAdjustment(
        pattern_name, pattern_type, regime_u, 0, "NO_RULE",
    )


def apply_regime_adjustment(
    base_score: int,
    pattern_name: str,
    regime: str,
    config: RegimePatternConfig | None = None,
) -> tuple[int, RegimePatternAdjustment]:
    """Convenience: return (adjusted_score, adjustment_record).

    Adjusted score is clamped to [0, 100].
    """
    adj = get_regime_adjustment(pattern_name, regime, config)
    new_score = max(0, min(100, base_score + adj.delta))
    return new_score, adj
