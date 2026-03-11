"""ADX (Average Directional Index) calculation engine.

Story 6.1: ADX Calculation for Trend Strength.
Pure Python Wilder's smoothing ADX with configurable period (default 14).
Computes +DI, -DI, and ADX for market regime classification.
"""

import logging
from dataclasses import dataclass
from datetime import datetime

from backend.core.pattern_detector import CandleData

logger = logging.getLogger(__name__)

DEFAULT_ADX_PERIOD = 14
DEFAULT_ADX_TRENDING_THRESHOLD = 25.0
DEFAULT_ADX_RANGING_THRESHOLD = 20.0

_DB_PARAM_MAP: dict[str, str] = {
    "adx_period": "period",
    "adx_trending_threshold": "trending_threshold",
    "adx_ranging_threshold": "ranging_threshold",
}


@dataclass(frozen=True)
class ADXConfig:
    """Immutable configuration for ADX calculation."""

    period: int = DEFAULT_ADX_PERIOD
    trending_threshold: float = DEFAULT_ADX_TRENDING_THRESHOLD
    ranging_threshold: float = DEFAULT_ADX_RANGING_THRESHOLD

    @classmethod
    def defaults(cls) -> "ADXConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "ADXConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'adx'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load ADX config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        period = DEFAULT_ADX_PERIOD
        trending_threshold = DEFAULT_ADX_TRENDING_THRESHOLD
        ranging_threshold = DEFAULT_ADX_RANGING_THRESHOLD

        for row in result:
            field = _DB_PARAM_MAP.get(row.parameter_name)
            if field == "period":
                period = int(row.parameter_value)
            elif field == "trending_threshold":
                trending_threshold = float(row.parameter_value)
            elif field == "ranging_threshold":
                ranging_threshold = float(row.parameter_value)

        return cls(
            period=period,
            trending_threshold=trending_threshold,
            ranging_threshold=ranging_threshold,
        )


@dataclass(frozen=True)
class ADXResult:
    """Computed ADX values for a symbol/timeframe pair."""

    symbol: str
    timeframe: str
    adx_value: float | None
    plus_di: float | None
    minus_di: float | None
    adx_period: int
    is_trending: bool | None
    is_ranging: bool | None


class ADXCalculator:
    """Calculates ADX using Wilder's smoothing. Pure Python, no TA-Lib."""

    def __init__(self, config: ADXConfig | None = None) -> None:
        self.config = config if config is not None else ADXConfig.defaults()
        self._cache: dict[tuple[str, str, datetime], ADXResult] = {}

    def calculate_adx(
        self,
        highs: list[float],
        lows: list[float],
        closes: list[float],
        period: int,
    ) -> tuple[list[float], list[float], list[float]]:
        """Calculate +DI, -DI, and ADX using Wilder's smoothing.

        Returns (plus_di_list, minus_di_list, adx_list).
        Returns ([], [], []) if insufficient data or invalid period.
        """
        n = len(closes)
        if period <= 0 or n < period + 1 or len(highs) != n or len(lows) != n:
            return [], [], []

        # Step 1: Calculate TR, +DM, -DM for each bar (starting from index 1)
        tr_list: list[float] = []
        plus_dm_list: list[float] = []
        minus_dm_list: list[float] = []

        for i in range(1, n):
            high_low = highs[i] - lows[i]
            high_prev_close = abs(highs[i] - closes[i - 1])
            low_prev_close = abs(lows[i] - closes[i - 1])
            tr = max(high_low, high_prev_close, low_prev_close)
            tr_list.append(tr)

            up_move = highs[i] - highs[i - 1]
            down_move = lows[i - 1] - lows[i]

            plus_dm = up_move if up_move > 0 and up_move > down_move else 0.0
            minus_dm = down_move if down_move > 0 and down_move > up_move else 0.0

            plus_dm_list.append(plus_dm)
            minus_dm_list.append(minus_dm)

        # Step 2: Wilder's smoothing for TR, +DM, -DM (first value = sum of first period)
        if len(tr_list) < period:
            return [], [], []

        smoothed_tr = sum(tr_list[:period])
        smoothed_plus_dm = sum(plus_dm_list[:period])
        smoothed_minus_dm = sum(minus_dm_list[:period])

        plus_di_list: list[float] = []
        minus_di_list: list[float] = []
        dx_list: list[float] = []

        # First DI values
        if smoothed_tr == 0:
            plus_di_list.append(0.0)
            minus_di_list.append(0.0)
        else:
            plus_di_list.append(100.0 * smoothed_plus_dm / smoothed_tr)
            minus_di_list.append(100.0 * smoothed_minus_dm / smoothed_tr)

        di_sum = plus_di_list[0] + minus_di_list[0]
        dx_list.append(100.0 * abs(plus_di_list[0] - minus_di_list[0]) / di_sum if di_sum != 0 else 0.0)

        # Subsequent smoothed values
        for i in range(period, len(tr_list)):
            smoothed_tr = smoothed_tr - (smoothed_tr / period) + tr_list[i]
            smoothed_plus_dm = smoothed_plus_dm - (smoothed_plus_dm / period) + plus_dm_list[i]
            smoothed_minus_dm = smoothed_minus_dm - (smoothed_minus_dm / period) + minus_dm_list[i]

            if smoothed_tr == 0:
                plus_di_list.append(0.0)
                minus_di_list.append(0.0)
            else:
                plus_di_list.append(100.0 * smoothed_plus_dm / smoothed_tr)
                minus_di_list.append(100.0 * smoothed_minus_dm / smoothed_tr)

            di_sum = plus_di_list[-1] + minus_di_list[-1]
            dx_list.append(100.0 * abs(plus_di_list[-1] - minus_di_list[-1]) / di_sum if di_sum != 0 else 0.0)

        # Step 3: ADX = Wilder's smoothed average of DX
        adx_list: list[float] = []
        if len(dx_list) < period:
            return plus_di_list, minus_di_list, adx_list

        first_adx = sum(dx_list[:period]) / period
        adx_list.append(first_adx)

        for i in range(period, len(dx_list)):
            adx_val = (adx_list[-1] * (period - 1) + dx_list[i]) / period
            adx_list.append(adx_val)

        return plus_di_list, minus_di_list, adx_list

    def calculate_for_symbol(
        self,
        symbol: str,
        timeframe: str,
        candles: list[CandleData],
    ) -> ADXResult:
        """Calculate ADX for a symbol. Caches by (symbol, timeframe, last_timestamp)."""
        if not candles:
            return ADXResult(
                symbol=symbol, timeframe=timeframe,
                adx_value=None, plus_di=None, minus_di=None,
                adx_period=self.config.period,
                is_trending=None, is_ranging=None,
            )

        last_timestamp = candles[-1].timestamp
        cache_key = (symbol, timeframe, last_timestamp)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        highs = [float(c.high) for c in candles]
        lows = [float(c.low) for c in candles]
        closes = [float(c.close) for c in candles]

        plus_di_vals, minus_di_vals, adx_vals = self.calculate_adx(
            highs, lows, closes, self.config.period,
        )

        adx_value = adx_vals[-1] if adx_vals else None
        plus_di = plus_di_vals[-1] if plus_di_vals else None
        minus_di = minus_di_vals[-1] if minus_di_vals else None

        is_trending: bool | None = None
        is_ranging: bool | None = None
        if adx_value is not None:
            is_trending = adx_value > self.config.trending_threshold
            is_ranging = adx_value < self.config.ranging_threshold

        result = ADXResult(
            symbol=symbol,
            timeframe=timeframe,
            adx_value=adx_value,
            plus_di=plus_di,
            minus_di=minus_di,
            adx_period=self.config.period,
            is_trending=is_trending,
            is_ranging=is_ranging,
        )
        self._cache[cache_key] = result
        return result

    def calculate_batch(
        self,
        candle_groups: dict[str, dict[str, list[CandleData]]],
    ) -> list[ADXResult]:
        """Batch calculate ADX for multiple timeframes and symbols."""
        results: list[ADXResult] = []
        for timeframe, symbols in candle_groups.items():
            for symbol, candles in symbols.items():
                try:
                    result = self.calculate_for_symbol(symbol, timeframe, candles)
                    results.append(result)
                except Exception:
                    logger.warning(
                        "Error calculating ADX for %s/%s, skipping",
                        symbol, timeframe,
                    )
        return results

    def clear_cache(self) -> None:
        """Clear the internal ADX cache."""
        self._cache.clear()
