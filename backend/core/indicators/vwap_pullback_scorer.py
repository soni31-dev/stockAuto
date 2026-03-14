"""VWAP Pullback Detection with S/R Confluence Bonus.

Story 9.3: Awards +10 pts for price within ±0.3% of VWAP (pullback zone),
and +5 pts bonus if VWAP aligns with a known S/R level (±0.5% tolerance).
Total max = 15 pts.

Contains:
- VWAPPullbackConfig: Frozen dataclass for scoring configuration
- VWAPPullbackResult: Frozen dataclass for scoring results
- VWAPPullbackScorer: Engine class that calculates pullback scores
"""

import logging
from dataclasses import dataclass
from decimal import Decimal

logger = logging.getLogger(__name__)

# Module-level defaults
_DEFAULT_PULLBACK_TOLERANCE_PCT = 0.003
_DEFAULT_SR_CONFLUENCE_TOLERANCE_PCT = 0.005
_DEFAULT_PULLBACK_POINTS = 10
_DEFAULT_SR_CONFLUENCE_BONUS = 5
_DEFAULT_MAX_SCORE = 15

# DB parameter names → class field names
_VWAP_PB_DB_PARAM_MAP: dict[str, str] = {
    "vwap_pullback_tolerance_pct": "pullback_tolerance_pct",
    "vwap_sr_confluence_tolerance_pct": "sr_confluence_tolerance_pct",
    "vwap_pullback_points": "pullback_points",
    "vwap_sr_confluence_bonus": "sr_confluence_bonus",
    "vwap_pullback_max_score": "max_score",
}


@dataclass(frozen=True)
class VWAPPullbackConfig:
    """Immutable configuration for VWAP pullback scoring."""

    pullback_tolerance_pct: float = _DEFAULT_PULLBACK_TOLERANCE_PCT
    sr_confluence_tolerance_pct: float = _DEFAULT_SR_CONFLUENCE_TOLERANCE_PCT
    pullback_points: int = _DEFAULT_PULLBACK_POINTS
    sr_confluence_bonus: int = _DEFAULT_SR_CONFLUENCE_BONUS
    max_score: int = _DEFAULT_MAX_SCORE

    @classmethod
    def defaults(cls) -> "VWAPPullbackConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "VWAPPullbackConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'vwap_pullback'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load VWAP pullback config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        pullback_tolerance_pct = _DEFAULT_PULLBACK_TOLERANCE_PCT
        sr_confluence_tolerance_pct = _DEFAULT_SR_CONFLUENCE_TOLERANCE_PCT
        pullback_points = _DEFAULT_PULLBACK_POINTS
        sr_confluence_bonus = _DEFAULT_SR_CONFLUENCE_BONUS
        max_score = _DEFAULT_MAX_SCORE

        for row in result:
            field = _VWAP_PB_DB_PARAM_MAP.get(row.parameter_name)
            try:
                if field == "pullback_tolerance_pct":
                    pullback_tolerance_pct = float(row.parameter_value)
                elif field == "sr_confluence_tolerance_pct":
                    sr_confluence_tolerance_pct = float(row.parameter_value)
                elif field == "pullback_points":
                    pullback_points = int(row.parameter_value)
                elif field == "sr_confluence_bonus":
                    sr_confluence_bonus = int(row.parameter_value)
                elif field == "max_score":
                    max_score = int(row.parameter_value)
            except (ValueError, TypeError) as exc:
                logger.warning(
                    "Invalid VWAP pullback config value for %s: %s, using default",
                    row.parameter_name, exc,
                )

        return cls(
            pullback_tolerance_pct=pullback_tolerance_pct,
            sr_confluence_tolerance_pct=sr_confluence_tolerance_pct,
            pullback_points=pullback_points,
            sr_confluence_bonus=sr_confluence_bonus,
            max_score=max_score,
        )


@dataclass(frozen=True)
class VWAPPullbackResult:
    """Immutable result from VWAP pullback scoring."""

    symbol: str
    timeframe: str
    is_pullback: bool
    pullback_score: int
    has_confluence: bool
    confluence_score: int
    total_score: int
    price_distance_pct: float | None
    vwap_value: float | None
    matching_sr_level: Decimal | None


class VWAPPullbackScorer:
    """Scores VWAP pullback with optional S/R confluence bonus.

    Pure engine: receives current price, VWAP value, and S/R levels.
    Does NOT query the database or call VWAPCalculator.
    """

    def __init__(self, config: VWAPPullbackConfig | None = None) -> None:
        self.config = config if config is not None else VWAPPullbackConfig.defaults()

    def score(
        self,
        symbol: str,
        timeframe: str,
        current_price: Decimal,
        vwap_value: float | None,
        sr_levels: list[Decimal] | None = None,
    ) -> VWAPPullbackResult:
        """Score VWAP pullback with optional S/R confluence.

        Args:
            symbol: Stock symbol.
            timeframe: Candle timeframe.
            current_price: Current close price (Decimal).
            vwap_value: VWAP value (float) or None if unavailable.
            sr_levels: List of support/resistance price levels (Decimal).

        Returns:
            VWAPPullbackResult with pullback score, confluence, and total.
        """
        # Guard: VWAP unavailable
        if vwap_value is None or vwap_value == 0.0:
            if vwap_value is None:
                logger.warning("VWAP unavailable for %s/%s, returning zero score", symbol, timeframe)
            else:
                logger.warning("VWAP is zero for %s/%s, returning zero score", symbol, timeframe)
            return VWAPPullbackResult(
                symbol=symbol, timeframe=timeframe,
                is_pullback=False, pullback_score=0,
                has_confluence=False, confluence_score=0,
                total_score=0, price_distance_pct=None,
                vwap_value=vwap_value, matching_sr_level=None,
            )

        # Calculate price distance from VWAP
        price_f = float(current_price)
        price_distance_pct = abs(price_f - vwap_value) / vwap_value

        # Check pullback
        is_pullback = price_distance_pct <= self.config.pullback_tolerance_pct
        pullback_score = self.config.pullback_points if is_pullback else 0

        # Check S/R confluence (only if pullback detected)
        has_confluence = False
        confluence_score = 0
        matching_sr_level: Decimal | None = None

        if is_pullback and sr_levels:
            for sr_level in sr_levels:
                sr_f = float(sr_level)
                if sr_f == 0.0:
                    continue  # skip zero S/R levels
                sr_distance_pct = abs(vwap_value - sr_f) / sr_f
                if sr_distance_pct <= self.config.sr_confluence_tolerance_pct:
                    has_confluence = True
                    confluence_score = self.config.sr_confluence_bonus
                    matching_sr_level = sr_level
                    break  # first match only, no stacking

        total_score = min(pullback_score + confluence_score, self.config.max_score)

        logger.info(
            "VWAP pullback: symbol=%s tf=%s pullback=%s dist=%.4f%% confluence=%s total=%d",
            symbol, timeframe, is_pullback, price_distance_pct * 100,
            has_confluence, total_score,
        )

        return VWAPPullbackResult(
            symbol=symbol, timeframe=timeframe,
            is_pullback=is_pullback, pullback_score=pullback_score,
            has_confluence=has_confluence, confluence_score=confluence_score,
            total_score=total_score, price_distance_pct=price_distance_pct,
            vwap_value=vwap_value, matching_sr_level=matching_sr_level,
        )
