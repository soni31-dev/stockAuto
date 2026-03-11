"""ATR (Average True Range) volatility classification engine.

Story 6.3: ATR Volatility Classification.
Pure Python Wilder's smoothing ATR with configurable period (default 14).
Computes ATR, ATR%, ATR average, and dual volatility classification
(percentage-based and level-based) for market regime detection.
"""

import logging
from dataclasses import dataclass
from datetime import datetime

from backend.core.pattern_detector import CandleData

logger = logging.getLogger(__name__)

DEFAULT_ATR_PERIOD = 14
DEFAULT_ATR_AVERAGE_PERIOD = 20
DEFAULT_ATR_VOLATILE_MULTIPLIER = 2.0
DEFAULT_ATR_ELEVATED_MULTIPLIER = 1.5
DEFAULT_ATR_PCT_LOW_THRESHOLD = 0.5
DEFAULT_ATR_PCT_HIGH_THRESHOLD = 2.0

_DB_PARAM_MAP: dict[str, str] = {
    "atr_period": "period",
    "atr_average_period": "average_period",
    "atr_volatile_multiplier": "volatile_multiplier",
    "atr_elevated_multiplier": "elevated_multiplier",
    "atr_pct_low_threshold": "pct_low_threshold",
    "atr_pct_high_threshold": "pct_high_threshold",
}


@dataclass(frozen=True)
class ATRConfig:
    """Immutable configuration for ATR volatility classification."""

    period: int = DEFAULT_ATR_PERIOD
    average_period: int = DEFAULT_ATR_AVERAGE_PERIOD
    volatile_multiplier: float = DEFAULT_ATR_VOLATILE_MULTIPLIER
    elevated_multiplier: float = DEFAULT_ATR_ELEVATED_MULTIPLIER
    pct_low_threshold: float = DEFAULT_ATR_PCT_LOW_THRESHOLD
    pct_high_threshold: float = DEFAULT_ATR_PCT_HIGH_THRESHOLD

    @classmethod
    def defaults(cls) -> "ATRConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "ATRConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'atr'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load ATR config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        period = DEFAULT_ATR_PERIOD
        average_period = DEFAULT_ATR_AVERAGE_PERIOD
        volatile_multiplier = DEFAULT_ATR_VOLATILE_MULTIPLIER
        elevated_multiplier = DEFAULT_ATR_ELEVATED_MULTIPLIER
        pct_low_threshold = DEFAULT_ATR_PCT_LOW_THRESHOLD
        pct_high_threshold = DEFAULT_ATR_PCT_HIGH_THRESHOLD

        for row in result:
            field = _DB_PARAM_MAP.get(row.parameter_name)
            if field == "period":
                period = int(row.parameter_value)
            elif field == "average_period":
                average_period = int(row.parameter_value)
            elif field == "volatile_multiplier":
                volatile_multiplier = float(row.parameter_value)
            elif field == "elevated_multiplier":
                elevated_multiplier = float(row.parameter_value)
            elif field == "pct_low_threshold":
                pct_low_threshold = float(row.parameter_value)
            elif field == "pct_high_threshold":
                pct_high_threshold = float(row.parameter_value)

        return cls(
            period=period,
            average_period=average_period,
            volatile_multiplier=volatile_multiplier,
            elevated_multiplier=elevated_multiplier,
            pct_low_threshold=pct_low_threshold,
            pct_high_threshold=pct_high_threshold,
        )


@dataclass(frozen=True)
class ATRResult:
    """Computed ATR and volatility classification for a symbol/timeframe pair."""

    symbol: str
    timeframe: str
    atr_value: float | None
    atr_pct: float | None
    atr_avg: float | None
    atr_period: int
    volatility_class: str | None
    volatility_level: str | None


class ATRCalculator:
    """Calculates ATR and volatility classifications. Pure Python, no TA-Lib."""

    def __init__(self, config: ATRConfig | None = None) -> None:
        self.config = config if config is not None else ATRConfig.defaults()
        self._cache: dict[tuple[str, str, datetime], ATRResult] = {}

    def calculate_atr(
        self,
        highs: list[float],
        lows: list[float],
        closes: list[float],
        period: int,
    ) -> list[float]:
        """Calculate ATR using Wilder's smoothing.

        Returns list of ATR values. Length = len(data) - period.
        Returns empty list if insufficient data or invalid period.
        """
        n = len(closes)
        if period <= 0 or n < period + 1 or len(highs) != n or len(lows) != n:
            return []

        # Step 1: Calculate True Range for each bar (starting from index 1)
        tr_list: list[float] = []
        for i in range(1, n):
            high_low = highs[i] - lows[i]
            high_prev_close = abs(highs[i] - closes[i - 1])
            low_prev_close = abs(lows[i] - closes[i - 1])
            tr = max(high_low, high_prev_close, low_prev_close)
            tr_list.append(tr)

        if len(tr_list) < period:
            return []

        # Step 2: Wilder's smoothing
        # First ATR = mean of first `period` TR values
        atr_values: list[float] = []
        first_atr = sum(tr_list[:period]) / period
        atr_values.append(first_atr)

        # Subsequent ATR = (prev_ATR × (period - 1) + current_TR) / period
        for i in range(period, len(tr_list)):
            atr_val = (atr_values[-1] * (period - 1) + tr_list[i]) / period
            atr_values.append(atr_val)

        return atr_values

    def calculate_atr_pct(self, atr_value: float, close_price: float) -> float | None:
        """Calculate ATR as percentage of close price.

        Returns None if close_price is 0.
        """
        if close_price == 0.0:
            return None
        return (atr_value / close_price) * 100.0

    def calculate_atr_average(
        self, atr_values: list[float], average_period: int
    ) -> float | None:
        """Calculate simple moving average of last N ATR values.

        Returns None if insufficient data.
        """
        if len(atr_values) < average_period:
            return None
        return sum(atr_values[-average_period:]) / average_period

    def classify_by_percentage(self, atr_pct: float) -> str:
        """Classify volatility by ATR% thresholds.

        Returns "LOW", "NORMAL", or "HIGH".
        """
        if atr_pct < self.config.pct_low_threshold:
            return "LOW"
        if atr_pct > self.config.pct_high_threshold:
            return "HIGH"
        return "NORMAL"

    def classify_by_level(self, atr_value: float, atr_avg: float) -> str:
        """Classify volatility by ATR relative to its average.

        Returns "NORMAL", "ELEVATED", or "HIGH".
        """
        if atr_avg == 0.0:
            return "NORMAL"
        if atr_value >= self.config.volatile_multiplier * atr_avg:
            return "HIGH"
        if atr_value >= self.config.elevated_multiplier * atr_avg:
            return "ELEVATED"
        return "NORMAL"

    def calculate_for_symbol(
        self,
        symbol: str,
        timeframe: str,
        candles: list[CandleData],
    ) -> ATRResult:
        """Calculate ATR and classifications for a symbol. Caches by (symbol, timeframe, last_timestamp)."""
        if not candles:
            return ATRResult(
                symbol=symbol, timeframe=timeframe,
                atr_value=None, atr_pct=None, atr_avg=None,
                atr_period=self.config.period,
                volatility_class=None, volatility_level=None,
            )

        last_timestamp = candles[-1].timestamp
        cache_key = (symbol, timeframe, last_timestamp)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        highs = [float(c.high) for c in candles]
        lows = [float(c.low) for c in candles]
        closes = [float(c.close) for c in candles]

        atr_values = self.calculate_atr(highs, lows, closes, self.config.period)

        if not atr_values:
            result = ATRResult(
                symbol=symbol, timeframe=timeframe,
                atr_value=None, atr_pct=None, atr_avg=None,
                atr_period=self.config.period,
                volatility_class=None, volatility_level=None,
            )
            self._cache[cache_key] = result
            return result

        atr_value = atr_values[-1]
        close_price = closes[-1]

        atr_pct = self.calculate_atr_pct(atr_value, close_price)
        atr_avg = self.calculate_atr_average(atr_values, self.config.average_period)

        volatility_class: str | None = None
        if atr_pct is not None:
            volatility_class = self.classify_by_percentage(atr_pct)

        volatility_level: str | None = None
        if atr_avg is not None:
            volatility_level = self.classify_by_level(atr_value, atr_avg)

        result = ATRResult(
            symbol=symbol,
            timeframe=timeframe,
            atr_value=atr_value,
            atr_pct=atr_pct,
            atr_avg=atr_avg,
            atr_period=self.config.period,
            volatility_class=volatility_class,
            volatility_level=volatility_level,
        )
        self._cache[cache_key] = result
        return result

    def calculate_batch(
        self,
        candle_groups: dict[str, dict[str, list[CandleData]]],
    ) -> list[ATRResult]:
        """Batch calculate ATR for multiple timeframes and symbols."""
        results: list[ATRResult] = []
        for timeframe, symbols in candle_groups.items():
            for symbol, candles in symbols.items():
                try:
                    result = self.calculate_for_symbol(symbol, timeframe, candles)
                    results.append(result)
                except Exception:
                    logger.warning(
                        "Error calculating ATR for %s/%s, skipping",
                        symbol, timeframe,
                    )
        return results

    def clear_cache(self) -> None:
        """Clear the internal ATR cache."""
        self._cache.clear()
