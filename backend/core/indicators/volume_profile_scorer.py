"""Volume Profile Scorer with Recency Weighting — Story 13.5.

Builds recency-weighted volume profiles and identifies HVN/LVN:
- Days 1-5 weighted 2×, days 6-10 weighted 1.5×, days 11-20 weighted 1×
- HVN: volume >150% of weighted average
- LVN: volume <50% of weighted average
- Price near HVN: +5 pts bonus to S/R+VWAP dimension

Contains:
- VolumeProfileConfig: Frozen dataclass for scoring parameters
- VolumeProfileResult: Frozen dataclass for scoring output
- VolumeProfileScorer: Pure engine building profiles and scoring HVN proximity
"""

import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Module-level defaults
# ---------------------------------------------------------------------------

_DEFAULT_LOOKBACK_DAYS = 20
_DEFAULT_RECENCY_WEIGHT_RECENT = 2.0
_DEFAULT_RECENCY_WEIGHT_MID = 1.5
_DEFAULT_RECENCY_WEIGHT_OLD = 1.0
_DEFAULT_RECENT_DAYS = 5
_DEFAULT_MID_DAYS = 10
_DEFAULT_HVN_THRESHOLD_PCT = 1.5
_DEFAULT_LVN_THRESHOLD_PCT = 0.5
_DEFAULT_HVN_BONUS_PTS = 5
_DEFAULT_HVN_TOLERANCE_PCT = 0.003

_DB_PARAM_MAP: dict[str, str] = {
    "volume_profile_lookback_days": "lookback_days",
    "volume_profile_recency_weight_recent": "recency_weight_recent",
    "volume_profile_recency_weight_mid": "recency_weight_mid",
    "volume_profile_recency_weight_old": "recency_weight_old",
    "volume_profile_recent_days": "recent_days",
    "volume_profile_mid_days": "mid_days",
    "volume_profile_hvn_threshold_pct": "hvn_threshold_pct",
    "volume_profile_lvn_threshold_pct": "lvn_threshold_pct",
    "volume_profile_hvn_bonus_pts": "hvn_bonus_pts",
    "volume_profile_hvn_tolerance_pct": "hvn_tolerance_pct",
}

_TYPE_MAP: dict[str, type] = {
    "lookback_days": int,
    "recency_weight_recent": float,
    "recency_weight_mid": float,
    "recency_weight_old": float,
    "recent_days": int,
    "mid_days": int,
    "hvn_threshold_pct": float,
    "lvn_threshold_pct": float,
    "hvn_bonus_pts": int,
    "hvn_tolerance_pct": float,
}


# ---------------------------------------------------------------------------
# VolumeProfileConfig
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class VolumeProfileConfig:
    """Immutable configuration for volume profile scoring."""

    lookback_days: int = _DEFAULT_LOOKBACK_DAYS
    recency_weight_recent: float = _DEFAULT_RECENCY_WEIGHT_RECENT
    recency_weight_mid: float = _DEFAULT_RECENCY_WEIGHT_MID
    recency_weight_old: float = _DEFAULT_RECENCY_WEIGHT_OLD
    recent_days: int = _DEFAULT_RECENT_DAYS
    mid_days: int = _DEFAULT_MID_DAYS
    hvn_threshold_pct: float = _DEFAULT_HVN_THRESHOLD_PCT
    lvn_threshold_pct: float = _DEFAULT_LVN_THRESHOLD_PCT
    hvn_bonus_pts: int = _DEFAULT_HVN_BONUS_PTS
    hvn_tolerance_pct: float = _DEFAULT_HVN_TOLERANCE_PCT

    @classmethod
    def defaults(cls) -> "VolumeProfileConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "VolumeProfileConfig":
        from sqlalchemy import text

        try:
            rows = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM system_config WHERE category = 'volume_profile'"
                )
            ).fetchall()
            params = {r.parameter_name: r.parameter_value for r in rows}
        except Exception:
            logger.warning("Failed to load volume profile config, using defaults")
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
# VolumeProfileResult
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class VolumeProfileResult:
    """Immutable result from volume profile scoring."""

    symbol: str
    timeframe: str
    hvn_levels: list[float]
    lvn_levels: list[float]
    hvn_bonus: int
    price_near_hvn: bool
    nearest_hvn_level: float | None
    profile_available: bool
    total_levels_analyzed: int


# ---------------------------------------------------------------------------
# VolumeProfileScorer
# ---------------------------------------------------------------------------


class VolumeProfileScorer:
    """Builds recency-weighted volume profiles and scores HVN proximity.

    Pure engine: receives price-volume history via parameters. Does NOT query DB.
    """

    def __init__(self, config: VolumeProfileConfig | None = None) -> None:
        self.config = config if config is not None else VolumeProfileConfig.defaults()

    def build_profile(
        self,
        price_volume_history: list[tuple[float, float, int]] | None,
    ) -> tuple[list[float], list[float]]:
        """Build recency-weighted volume profile, identify HVN and LVN.

        Args:
            price_volume_history: List of (price_level, volume, day_age) tuples.
                day_age: 0 = most recent, 19 = oldest.

        Returns:
            Tuple of (hvn_levels, lvn_levels) as sorted lists.
        """
        if not price_volume_history:
            return ([], [])

        # Aggregate weighted volume by price level
        weighted_volumes: dict[float, float] = {}
        for price_level, volume, day_age in price_volume_history:
            weight = self._get_recency_weight(day_age)
            weighted_vol = volume * weight
            weighted_volumes[price_level] = (
                weighted_volumes.get(price_level, 0.0) + weighted_vol
            )

        if not weighted_volumes:
            return ([], [])

        # Calculate average weighted volume
        avg_volume = sum(weighted_volumes.values()) / len(weighted_volumes)

        if avg_volume <= 0:
            return ([], [])

        # Identify HVN and LVN
        hvn_threshold = avg_volume * self.config.hvn_threshold_pct
        lvn_threshold = avg_volume * self.config.lvn_threshold_pct

        hvn_levels = sorted(
            level for level, vol in weighted_volumes.items() if vol > hvn_threshold
        )
        lvn_levels = sorted(
            level for level, vol in weighted_volumes.items() if vol < lvn_threshold
        )

        return (hvn_levels, lvn_levels)

    def score(
        self,
        symbol: str,
        timeframe: str,
        current_price: float | None,
        price_volume_history: list[tuple[float, float, int]] | None = None,
    ) -> VolumeProfileResult:
        """Score HVN proximity from volume profile.

        Args:
            symbol: Stock symbol.
            timeframe: Timeframe string.
            current_price: Current price, or None.
            price_volume_history: List of (price_level, volume, day_age) tuples.

        Returns:
            VolumeProfileResult with HVN bonus and profile details.
        """
        if current_price is None:
            return self._zero_result(symbol, timeframe)

        if not price_volume_history:
            return VolumeProfileResult(
                symbol=symbol, timeframe=timeframe,
                hvn_levels=[], lvn_levels=[],
                hvn_bonus=0, price_near_hvn=False,
                nearest_hvn_level=None, profile_available=False,
                total_levels_analyzed=0,
            )

        hvn_levels, lvn_levels = self.build_profile(price_volume_history)

        # Count unique price levels
        unique_levels = set()
        for price_level, _, _ in price_volume_history:
            unique_levels.add(price_level)

        # Check HVN proximity
        hvn_bonus, nearest_hvn = self._score_hvn_proximity(current_price, hvn_levels)

        return VolumeProfileResult(
            symbol=symbol, timeframe=timeframe,
            hvn_levels=hvn_levels, lvn_levels=lvn_levels,
            hvn_bonus=hvn_bonus, price_near_hvn=hvn_bonus > 0,
            nearest_hvn_level=nearest_hvn,
            profile_available=True,
            total_levels_analyzed=len(unique_levels),
        )

    def _get_recency_weight(self, day_age: int) -> float:
        """Get recency weight for a given day age."""
        if day_age < self.config.recent_days:
            return self.config.recency_weight_recent
        elif day_age < self.config.mid_days:
            return self.config.recency_weight_mid
        else:
            return self.config.recency_weight_old

    def _score_hvn_proximity(
        self, current_price: float, hvn_levels: list[float],
    ) -> tuple[int, float | None]:
        """Check if current price is near any HVN level, return nearest."""
        if not hvn_levels:
            return (0, None)

        nearest_hvn: float | None = None
        min_distance = float("inf")

        for hvn_level in hvn_levels:
            if hvn_level == 0.0:
                continue
            distance_pct = abs(current_price - hvn_level) / hvn_level
            if distance_pct <= self.config.hvn_tolerance_pct and distance_pct < min_distance:
                min_distance = distance_pct
                nearest_hvn = hvn_level

        if nearest_hvn is not None:
            return (self.config.hvn_bonus_pts, nearest_hvn)

        return (0, None)

    def _zero_result(self, symbol: str, timeframe: str) -> VolumeProfileResult:
        """Return zero-bonus result for missing data."""
        return VolumeProfileResult(
            symbol=symbol, timeframe=timeframe,
            hvn_levels=[], lvn_levels=[],
            hvn_bonus=0, price_near_hvn=False,
            nearest_hvn_level=None, profile_available=False,
            total_levels_analyzed=0,
        )
