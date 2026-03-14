"""S/R + VWAP Combined Scorer — Story 13.4.

Scores S/R proximity and VWAP proximity independently, with confluence bonus:
- Price near S/R zone (±0.3%): 10 pts
- Price near VWAP (±0.3%): 10 pts
- S/R and VWAP aligned (±0.5%): +5 pts confluence bonus
- Total capped at 15 pts

Contains:
- SRVWAPCombinedConfig: Frozen dataclass for scoring parameters
- SRVWAPCombinedResult: Frozen dataclass for scoring output
- SRVWAPCombinedScorer: Pure engine scoring S/R + VWAP with confluence
"""

import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Module-level defaults
# ---------------------------------------------------------------------------

_DEFAULT_SR_TOLERANCE_PCT = 0.003
_DEFAULT_VWAP_TOLERANCE_PCT = 0.003
_DEFAULT_CONFLUENCE_TOLERANCE_PCT = 0.005
_DEFAULT_SR_PROXIMITY_PTS = 10
_DEFAULT_VWAP_PROXIMITY_PTS = 10
_DEFAULT_CONFLUENCE_BONUS_PTS = 5
_DEFAULT_MAX_SCORE = 15

_DB_PARAM_MAP: dict[str, str] = {
    "sr_vwap_sr_tolerance_pct": "sr_tolerance_pct",
    "sr_vwap_vwap_tolerance_pct": "vwap_tolerance_pct",
    "sr_vwap_confluence_tolerance_pct": "confluence_tolerance_pct",
    "sr_vwap_sr_proximity_pts": "sr_proximity_pts",
    "sr_vwap_vwap_proximity_pts": "vwap_proximity_pts",
    "sr_vwap_confluence_bonus_pts": "confluence_bonus_pts",
    "sr_vwap_max_score": "max_score",
}

_TYPE_MAP: dict[str, type] = {
    "sr_tolerance_pct": float,
    "vwap_tolerance_pct": float,
    "confluence_tolerance_pct": float,
    "sr_proximity_pts": int,
    "vwap_proximity_pts": int,
    "confluence_bonus_pts": int,
    "max_score": int,
}


# ---------------------------------------------------------------------------
# SRVWAPCombinedConfig
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SRVWAPCombinedConfig:
    """Immutable configuration for S/R + VWAP combined scoring."""

    sr_tolerance_pct: float = _DEFAULT_SR_TOLERANCE_PCT
    vwap_tolerance_pct: float = _DEFAULT_VWAP_TOLERANCE_PCT
    confluence_tolerance_pct: float = _DEFAULT_CONFLUENCE_TOLERANCE_PCT
    sr_proximity_pts: int = _DEFAULT_SR_PROXIMITY_PTS
    vwap_proximity_pts: int = _DEFAULT_VWAP_PROXIMITY_PTS
    confluence_bonus_pts: int = _DEFAULT_CONFLUENCE_BONUS_PTS
    max_score: int = _DEFAULT_MAX_SCORE

    @classmethod
    def defaults(cls) -> "SRVWAPCombinedConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "SRVWAPCombinedConfig":
        from sqlalchemy import text

        try:
            rows = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM system_config WHERE category = 'sr_vwap_combined'"
                )
            ).fetchall()
            params = {r.parameter_name: r.parameter_value for r in rows}
        except Exception:
            logger.warning("Failed to load S/R+VWAP combined config, using defaults")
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
# SRVWAPCombinedResult
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SRVWAPCombinedResult:
    """Immutable result from S/R + VWAP combined scoring."""

    symbol: str
    timeframe: str
    sr_score: int
    vwap_score: int
    confluence_score: int
    total_score: int
    price_near_sr: bool
    price_near_vwap: bool
    confluence_detected: bool
    nearest_sr_level: float | None
    vwap_value: float | None
    current_price: float | None


# ---------------------------------------------------------------------------
# SRVWAPCombinedScorer
# ---------------------------------------------------------------------------


class SRVWAPCombinedScorer:
    """Scores S/R proximity and VWAP proximity independently with confluence bonus.

    Pure engine: receives price, S/R levels, and VWAP value. Does NOT query DB.
    """

    def __init__(self, config: SRVWAPCombinedConfig | None = None) -> None:
        self.config = config if config is not None else SRVWAPCombinedConfig.defaults()

    def score(
        self,
        symbol: str,
        timeframe: str,
        current_price: float | None,
        sr_levels: list[float] | None = None,
        vwap_value: float | None = None,
    ) -> SRVWAPCombinedResult:
        """Score S/R + VWAP combined with confluence bonus.

        Args:
            symbol: Stock symbol.
            timeframe: Timeframe string.
            current_price: Current price, or None.
            sr_levels: List of S/R price levels, or None.
            vwap_value: VWAP value, or None.

        Returns:
            SRVWAPCombinedResult with sr_score, vwap_score, confluence, and total.
        """
        if current_price is None:
            return self._zero_result(symbol, timeframe, vwap_value)

        # S/R proximity
        sr_score, nearest_sr = self._score_sr(current_price, sr_levels)

        # VWAP proximity
        vwap_score = self._score_vwap(current_price, vwap_value)

        # Confluence bonus (only if both scores > 0)
        confluence_score, confluence_detected = self._score_confluence(
            sr_score, vwap_score, sr_levels, vwap_value,
        )

        total = min(sr_score + vwap_score + confluence_score, self.config.max_score)

        return SRVWAPCombinedResult(
            symbol=symbol, timeframe=timeframe,
            sr_score=sr_score, vwap_score=vwap_score,
            confluence_score=confluence_score, total_score=total,
            price_near_sr=sr_score > 0,
            price_near_vwap=vwap_score > 0,
            confluence_detected=confluence_detected,
            nearest_sr_level=nearest_sr,
            vwap_value=vwap_value or None,
            current_price=current_price,
        )

    def _score_sr(
        self, current_price: float, sr_levels: list[float] | None,
    ) -> tuple[int, float | None]:
        """Score S/R proximity. Returns (score, nearest_matching_level)."""
        if not sr_levels:
            return (0, None)

        for sr_level in sr_levels:
            if sr_level == 0.0:
                continue
            distance_pct = abs(current_price - sr_level) / sr_level
            if distance_pct <= self.config.sr_tolerance_pct:
                return (self.config.sr_proximity_pts, sr_level)

        return (0, None)

    def _score_vwap(self, current_price: float, vwap_value: float | None) -> int:
        """Score VWAP proximity."""
        if vwap_value is None or vwap_value == 0.0:
            return 0

        distance_pct = abs(current_price - vwap_value) / vwap_value
        if distance_pct <= self.config.vwap_tolerance_pct:
            return self.config.vwap_proximity_pts
        return 0

    def _score_confluence(
        self,
        sr_score: int,
        vwap_score: int,
        sr_levels: list[float] | None,
        vwap_value: float | None,
    ) -> tuple[int, bool]:
        """Score confluence bonus when S/R and VWAP align."""
        # Both must be scoring for confluence to apply
        if sr_score == 0 or vwap_score == 0:
            return (0, False)

        if not sr_levels or vwap_value is None or vwap_value == 0.0:
            return (0, False)

        for sr_level in sr_levels:
            if sr_level == 0.0:
                continue
            distance_pct = abs(sr_level - vwap_value) / vwap_value
            if distance_pct <= self.config.confluence_tolerance_pct:
                return (self.config.confluence_bonus_pts, True)

        return (0, False)

    def _zero_result(
        self, symbol: str, timeframe: str, vwap_value: float | None,
    ) -> SRVWAPCombinedResult:
        """Return zero-score result for missing data."""
        return SRVWAPCombinedResult(
            symbol=symbol, timeframe=timeframe,
            sr_score=0, vwap_score=0, confluence_score=0, total_score=0,
            price_near_sr=False, price_near_vwap=False,
            confluence_detected=False,
            nearest_sr_level=None, vwap_value=vwap_value or None, current_price=None,
        )
