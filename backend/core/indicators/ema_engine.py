"""Timeframe-specific EMA configuration and calculation.

Provides per-timeframe EMA periods (5M=20/50, 15M=13/26, 1H=9/21) and
a pure Python EMA calculator with internal caching. Does NOT implement
confidence scoring or EMA gradient analysis — those are later stories.
"""

import logging
from dataclasses import dataclass
from datetime import datetime

from backend.core.pattern_detector import CandleData

logger = logging.getLogger(__name__)

# Module-level defaults (match database/seeds/ema_config.sql)
DEFAULT_EMA_PERIODS = (("5m", (20, 50)), ("15m", (13, 26)), ("1h", (9, 21)))

# DB parameter names use 'ema_' prefix with timeframe and fast/slow designation.
_DB_PARAM_MAP: dict[str, tuple[str, str]] = {
    "ema_5m_fast": ("5m", "fast"),
    "ema_5m_slow": ("5m", "slow"),
    "ema_15m_fast": ("15m", "fast"),
    "ema_15m_slow": ("15m", "slow"),
    "ema_1h_fast": ("1h", "fast"),
    "ema_1h_slow": ("1h", "slow"),
}


@dataclass(frozen=True)
class EMAConfig:
    """Immutable configuration for per-timeframe EMA periods (fast, slow)."""

    periods: tuple[tuple[str, tuple[int, int]], ...] = DEFAULT_EMA_PERIODS

    @classmethod
    def defaults(cls) -> "EMAConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "EMAConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'ema'"
                )
            ).fetchall()
        except Exception:
            logger.warning(
                "Failed to load EMA config from DB, using defaults"
            )
            return cls.defaults()

        if not result:
            return cls.defaults()

        # Start with defaults, override with DB values
        period_map: dict[str, dict[str, int]] = {}
        for tf, (fast, slow) in DEFAULT_EMA_PERIODS:
            period_map[tf] = {"fast": fast, "slow": slow}

        for row in result:
            mapping = _DB_PARAM_MAP.get(row.parameter_name)
            if mapping is None:
                continue
            tf, designation = mapping
            if row.data_type == "int":
                if tf not in period_map:
                    period_map[tf] = {"fast": 0, "slow": 0}
                period_map[tf][designation] = int(row.parameter_value)

        # Reconstruct preserving default ordering, append any new timeframes sorted
        default_order = [tf for tf, _ in DEFAULT_EMA_PERIODS]
        ordered = [(tf, (period_map[tf]["fast"], period_map[tf]["slow"])) for tf in default_order if tf in period_map]
        extra = sorted(tf for tf in period_map if tf not in default_order)
        for tf in extra:
            ordered.append((tf, (period_map[tf]["fast"], period_map[tf]["slow"])))
        periods = tuple(ordered)
        return cls(periods=periods)

    def get_periods(self, timeframe: str) -> tuple[int, int]:
        """Get (fast_period, slow_period) for a timeframe. Returns (0, 0) for unknown."""
        for tf, periods in self.periods:
            if tf == timeframe:
                return periods
        return (0, 0)


@dataclass(frozen=True)
class EMAResult:
    """Computed EMA values for a symbol/timeframe pair."""

    symbol: str
    timeframe: str
    fast_ema: float | None
    slow_ema: float | None
    fast_period: int
    slow_period: int
    price_above_fast: bool
    price_above_slow: bool


class EMACalculator:
    """Calculates per-timeframe EMAs with internal caching.

    Pure Python EMA — no TA-Lib or pandas dependency.
    """

    def __init__(self, config: EMAConfig | None = None) -> None:
        self.config = config if config is not None else EMAConfig.defaults()
        self._cache: dict[tuple[str, str, datetime], EMAResult] = {}

    def calculate_ema(self, closes: list[float], period: int) -> list[float]:
        """Calculate EMA using standard formula.

        Returns empty list if insufficient data (len(closes) < period).
        First value is SMA seed, then exponential smoothing.
        """
        if period <= 0 or len(closes) < period:
            return []

        multiplier = 2 / (period + 1)
        ema_values = [sum(closes[:period]) / period]  # SMA seed

        for price in closes[period:]:
            ema_values.append(
                (price - ema_values[-1]) * multiplier + ema_values[-1]
            )

        return ema_values

    def calculate_for_symbol(
        self,
        symbol: str,
        timeframe: str,
        candles: list[CandleData],
    ) -> EMAResult:
        """Calculate fast/slow EMA for a symbol on a given timeframe.

        Caches results by (symbol, timeframe, last_candle_timestamp).
        """
        if not candles:
            fast_period, slow_period = self.config.get_periods(timeframe)
            return EMAResult(
                symbol=symbol,
                timeframe=timeframe,
                fast_ema=None,
                slow_ema=None,
                fast_period=fast_period,
                slow_period=slow_period,
                price_above_fast=False,
                price_above_slow=False,
            )

        fast_period, slow_period = self.config.get_periods(timeframe)
        last_timestamp = candles[-1].timestamp

        # Check cache
        cache_key = (symbol, timeframe, last_timestamp)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        closes = [float(c.close) for c in candles]
        current_price = closes[-1]

        # Calculate fast EMA
        fast_values = self.calculate_ema(closes, fast_period)
        fast_ema = fast_values[-1] if fast_values else None

        # Calculate slow EMA
        slow_values = self.calculate_ema(closes, slow_period)
        slow_ema = slow_values[-1] if slow_values else None

        result = EMAResult(
            symbol=symbol,
            timeframe=timeframe,
            fast_ema=fast_ema,
            slow_ema=slow_ema,
            fast_period=fast_period,
            slow_period=slow_period,
            price_above_fast=current_price > fast_ema if fast_ema is not None else False,
            price_above_slow=current_price > slow_ema if slow_ema is not None else False,
        )

        self._cache[cache_key] = result
        return result

    def calculate_batch(
        self,
        candle_groups: dict[str, dict[str, list[CandleData]]],
    ) -> list[EMAResult]:
        """Batch calculate EMAs for multiple timeframes and symbols.

        candle_groups: {timeframe → {symbol → [CandleData, ...]}}
        Per-symbol error handling: bad symbols are skipped with a warning.
        """
        results: list[EMAResult] = []

        for timeframe, symbols in candle_groups.items():
            for symbol, candles in symbols.items():
                try:
                    result = self.calculate_for_symbol(symbol, timeframe, candles)
                    results.append(result)
                except Exception:
                    logger.warning(
                        "Error calculating EMA for %s/%s, skipping",
                        symbol, timeframe,
                    )

        return results

    def clear_cache(self) -> None:
        """Clear the internal EMA cache."""
        self._cache.clear()
