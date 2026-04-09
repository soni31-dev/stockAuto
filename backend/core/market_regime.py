"""Market regime classification engine.

Story 6.4: Market Regime Classification and Storage.
Combines ADX, VWAP consistency, and ATR analysis to classify market regime
as TRENDING/RANGING/VOLATILE/NEUTRAL with anti-whipsaw persistence.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum

logger = logging.getLogger(__name__)

DEFAULT_ADX_TRENDING_THRESHOLD = 25
DEFAULT_ADX_RANGING_THRESHOLD = 20
DEFAULT_VWAP_TRENDING_MAX = 0.50
DEFAULT_VWAP_RANGING_MIN = 0.70
DEFAULT_ATR_TRENDING_MAX_MULTIPLIER = 1.5
DEFAULT_VOLATILE_MULTIPLIER = 2.0
DEFAULT_PERSISTENCE_CHECKS = 2

_DB_PARAM_MAP: dict[str, str] = {
    "regime_adx_trending_threshold": "adx_trending_threshold",
    "regime_adx_ranging_threshold": "adx_ranging_threshold",
    "regime_vwap_trending_max": "vwap_trending_max",
    "regime_vwap_ranging_min": "vwap_ranging_min",
    "regime_atr_trending_max_multiplier": "atr_trending_max_multiplier",
    "regime_volatile_multiplier": "volatile_multiplier",
    "regime_persistence_checks": "persistence_checks",
}


class MarketRegime(str, Enum):
    """Market regime classification values."""

    TRENDING = "TRENDING"
    RANGING = "RANGING"
    VOLATILE = "VOLATILE"
    NEUTRAL = "NEUTRAL"


@dataclass(frozen=True)
class MarketRegimeConfig:
    """Immutable configuration for market regime classification."""

    adx_trending_threshold: int = DEFAULT_ADX_TRENDING_THRESHOLD
    adx_ranging_threshold: int = DEFAULT_ADX_RANGING_THRESHOLD
    vwap_trending_max: float = DEFAULT_VWAP_TRENDING_MAX
    vwap_ranging_min: float = DEFAULT_VWAP_RANGING_MIN
    atr_trending_max_multiplier: float = DEFAULT_ATR_TRENDING_MAX_MULTIPLIER
    volatile_multiplier: float = DEFAULT_VOLATILE_MULTIPLIER
    persistence_checks: int = DEFAULT_PERSISTENCE_CHECKS

    @classmethod
    def defaults(cls) -> "MarketRegimeConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "MarketRegimeConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'regime'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load regime config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        adx_trending_threshold = DEFAULT_ADX_TRENDING_THRESHOLD
        adx_ranging_threshold = DEFAULT_ADX_RANGING_THRESHOLD
        vwap_trending_max = DEFAULT_VWAP_TRENDING_MAX
        vwap_ranging_min = DEFAULT_VWAP_RANGING_MIN
        atr_trending_max_multiplier = DEFAULT_ATR_TRENDING_MAX_MULTIPLIER
        volatile_multiplier = DEFAULT_VOLATILE_MULTIPLIER
        persistence_checks = DEFAULT_PERSISTENCE_CHECKS

        for row in result:
            field = _DB_PARAM_MAP.get(row.parameter_name)
            if field == "adx_trending_threshold":
                adx_trending_threshold = int(row.parameter_value)
            elif field == "adx_ranging_threshold":
                adx_ranging_threshold = int(row.parameter_value)
            elif field == "vwap_trending_max":
                vwap_trending_max = float(row.parameter_value)
            elif field == "vwap_ranging_min":
                vwap_ranging_min = float(row.parameter_value)
            elif field == "atr_trending_max_multiplier":
                atr_trending_max_multiplier = float(row.parameter_value)
            elif field == "volatile_multiplier":
                volatile_multiplier = float(row.parameter_value)
            elif field == "persistence_checks":
                persistence_checks = int(row.parameter_value)

        return cls(
            adx_trending_threshold=adx_trending_threshold,
            adx_ranging_threshold=adx_ranging_threshold,
            vwap_trending_max=vwap_trending_max,
            vwap_ranging_min=vwap_ranging_min,
            atr_trending_max_multiplier=atr_trending_max_multiplier,
            volatile_multiplier=volatile_multiplier,
            persistence_checks=persistence_checks,
        )


@dataclass(frozen=True)
class MarketRegimeResult:
    """Computed regime classification for a symbol."""

    symbol: str
    regime: MarketRegime
    adx_value: float | None
    vwap_consistency_pct: float | None
    atr_value: float | None
    atr_avg: float | None
    is_confirmed: bool
    consecutive_count: int
    timestamp: datetime


class MarketRegimeClassifier:
    """Classifies market regime from ADX, VWAP, and ATR indicators with persistence."""

    def __init__(self, config: MarketRegimeConfig | None = None) -> None:
        self.config = config if config is not None else MarketRegimeConfig.defaults()
        # {symbol: (pending_regime, consecutive_count)}
        self._persistence: dict[str, tuple[MarketRegime, int]] = {}
        # {symbol: confirmed_regime}
        self._confirmed: dict[str, MarketRegime] = {}

    @staticmethod
    def classify_ema_direction(
        candle_closes: list[float],
        ema7_period: int = 7,
        ema20_period: int = 20,
    ) -> str:
        """Classify trend direction using EMA 7 vs EMA 20 alignment."""
        if len(candle_closes) < ema20_period:
            return "NEUTRAL"

        def _ema(data: list[float], period: int) -> float:
            multiplier = 2 / (period + 1)
            ema = data[0]
            for price in data[1:]:
                ema = (price - ema) * multiplier + ema
            return ema

        ema7 = _ema(candle_closes[-ema7_period * 2:], ema7_period)
        ema20 = _ema(candle_closes[-ema20_period * 2:], ema20_period)

        if ema7 > ema20:
            return "BULLISH"
        elif ema7 < ema20:
            return "BEARISH"
        return "NEUTRAL"

    def classify_raw(
        self,
        adx_value: float | None,
        vwap_consistency_pct: float | None,
        atr_value: float | None,
        atr_avg: float | None,
        ema_direction: str | None = None,
    ) -> MarketRegime:
        """Pure classification without persistence.

        Priority: VOLATILE > TRENDING > RANGING > NEUTRAL.
        Returns NEUTRAL if any required indicator is None.
        """
        if (
            adx_value is None
            or vwap_consistency_pct is None
            or atr_value is None
            or atr_avg is None
        ):
            logger.warning("Missing indicator values, defaulting to NEUTRAL")
            return MarketRegime.NEUTRAL

        # 1. VOLATILE: ATR > volatile_multiplier × ATR_avg (overrides all)
        if atr_avg > 0 and atr_value > self.config.volatile_multiplier * atr_avg:
            return MarketRegime.VOLATILE

        # 2. TRENDING: ADX > threshold AND VWAP < max AND ATR < multiplier × avg
        if (
            adx_value > self.config.adx_trending_threshold
            and vwap_consistency_pct < self.config.vwap_trending_max
            and (atr_avg == 0 or atr_value < self.config.atr_trending_max_multiplier * atr_avg)
        ):
            return MarketRegime.TRENDING

        # 3. RANGING: ADX < threshold AND VWAP > min
        if (
            adx_value < self.config.adx_ranging_threshold
            and vwap_consistency_pct > self.config.vwap_ranging_min
        ):
            return MarketRegime.RANGING

        # 4. Borderline tie-break: ADX between 20-25, use EMA direction if provided
        if (
            ema_direction is not None
            and self.config.adx_ranging_threshold <= adx_value <= self.config.adx_trending_threshold
        ):
            if ema_direction == "BULLISH":
                return MarketRegime.TRENDING
            elif ema_direction == "BEARISH":
                return MarketRegime.RANGING

        # 5. NEUTRAL: default
        return MarketRegime.NEUTRAL

    def classify(
        self,
        symbol: str,
        adx_value: float | None,
        vwap_consistency_pct: float | None,
        atr_value: float | None,
        atr_avg: float | None,
    ) -> MarketRegimeResult:
        """Classify regime with anti-whipsaw persistence tracking."""
        raw_regime = self.classify_raw(adx_value, vwap_consistency_pct, atr_value, atr_avg)
        now = datetime.now(timezone.utc)

        prev = self._persistence.get(symbol)
        if prev is not None and prev[0] == raw_regime:
            count = prev[1] + 1
        else:
            count = 1

        self._persistence[symbol] = (raw_regime, count)

        is_confirmed = count >= self.config.persistence_checks
        if is_confirmed:
            self._confirmed[symbol] = raw_regime

        return MarketRegimeResult(
            symbol=symbol,
            regime=raw_regime,
            adx_value=adx_value,
            vwap_consistency_pct=vwap_consistency_pct,
            atr_value=atr_value,
            atr_avg=atr_avg,
            is_confirmed=is_confirmed,
            consecutive_count=count,
            timestamp=now,
        )

    def get_current_regime(self, symbol: str) -> MarketRegime:
        """Return last confirmed regime for symbol (defaults to NEUTRAL)."""
        return self._confirmed.get(symbol, MarketRegime.NEUTRAL)

    def reset_persistence(self, symbol: str | None = None) -> None:
        """Clear persistence state. None clears all symbols."""
        if symbol is None:
            self._persistence.clear()
            self._confirmed.clear()
        else:
            self._persistence.pop(symbol, None)
            self._confirmed.pop(symbol, None)


def log_regime_change(session, symbol: str, result: MarketRegimeResult) -> None:
    """Insert a MarketRegimeLog record for a confirmed regime change."""
    from backend.models.market_regime import MarketRegimeLog

    record = MarketRegimeLog(
        symbol=symbol,
        regime=str(result.regime.value),
        adx_value=result.adx_value,
        vwap_consistency_pct=result.vwap_consistency_pct,
        atr_value=result.atr_value,
        atr_avg=result.atr_avg,
    )
    session.add(record)


def format_regime_alert(
    symbol: str,
    old_regime: MarketRegime,
    new_regime: MarketRegime,
    result: MarketRegimeResult,
) -> str:
    """Format a notification message for a regime change."""
    adx_str = f"{result.adx_value:.1f}" if result.adx_value is not None else "N/A"
    vwap_str = f"{result.vwap_consistency_pct * 100:.1f}%" if result.vwap_consistency_pct is not None else "N/A"
    atr_str = f"{result.atr_value:.2f}" if result.atr_value is not None else "N/A"
    atr_avg_str = f"{result.atr_avg:.2f}" if result.atr_avg is not None else "N/A"

    return (
        f"REGIME CHANGE: {symbol}\n"
        f"{old_regime.value} → {new_regime.value}\n"
        f"ADX: {adx_str} | VWAP: {vwap_str} | ATR: {atr_str} (avg: {atr_avg_str})"
    )
