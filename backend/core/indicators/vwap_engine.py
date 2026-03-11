"""VWAP (Volume Weighted Average Price) consistency engine.

Story 6.2: VWAP Consistency Analysis for Range Detection.
Pure Python cumulative VWAP with daily reset and rolling consistency metric.
Measures price stability around VWAP for market regime classification.
"""

import logging
from dataclasses import dataclass
from datetime import datetime

from backend.core.pattern_detector import CandleData

logger = logging.getLogger(__name__)

DEFAULT_VWAP_WINDOW = 20
DEFAULT_VWAP_TOLERANCE = 0.005
DEFAULT_VWAP_RANGING_THRESHOLD = 0.70

_DB_PARAM_MAP: dict[str, str] = {
    "vwap_consistency_window": "window",
    "vwap_consistency_tolerance_pct": "tolerance",
    "vwap_ranging_threshold": "ranging_threshold",
}


@dataclass(frozen=True)
class VWAPConfig:
    """Immutable configuration for VWAP consistency analysis."""

    window: int = DEFAULT_VWAP_WINDOW
    tolerance: float = DEFAULT_VWAP_TOLERANCE
    ranging_threshold: float = DEFAULT_VWAP_RANGING_THRESHOLD

    @classmethod
    def defaults(cls) -> "VWAPConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "VWAPConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'vwap'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load VWAP config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        window = DEFAULT_VWAP_WINDOW
        tolerance = DEFAULT_VWAP_TOLERANCE
        ranging_threshold = DEFAULT_VWAP_RANGING_THRESHOLD

        for row in result:
            field = _DB_PARAM_MAP.get(row.parameter_name)
            if field == "window":
                window = int(row.parameter_value)
            elif field == "tolerance":
                tolerance = float(row.parameter_value)
            elif field == "ranging_threshold":
                ranging_threshold = float(row.parameter_value)

        return cls(
            window=window,
            tolerance=tolerance,
            ranging_threshold=ranging_threshold,
        )


@dataclass(frozen=True)
class VWAPResult:
    """Computed VWAP and consistency values for a symbol/timeframe pair."""

    symbol: str
    timeframe: str
    vwap_value: float | None
    consistency_pct: float | None
    window_size: int
    is_ranging: bool | None


class VWAPCalculator:
    """Calculates VWAP and consistency metric. Pure Python, no TA-Lib."""

    def __init__(self, config: VWAPConfig | None = None) -> None:
        self.config = config if config is not None else VWAPConfig.defaults()
        self._cache: dict[tuple[str, str, datetime], VWAPResult] = {}

    def calculate_vwap(self, candles: list[CandleData]) -> list[float]:
        """Calculate cumulative VWAP for each candle with daily reset.

        VWAP = cumulative(typical_price * volume) / cumulative(volume)
        Typical price = (high + low + close) / 3
        Resets at day boundary (date change in timestamps).
        Zero-volume candles carry forward previous VWAP.
        Returns empty list if no candles.
        """
        if not candles:
            return []

        vwap_values: list[float] = []
        cum_tp_vol = 0.0
        cum_vol = 0.0
        prev_date = candles[0].timestamp.date()
        prev_vwap = 0.0

        for candle in candles:
            current_date = candle.timestamp.date()

            # Daily reset
            if current_date != prev_date:
                cum_tp_vol = 0.0
                cum_vol = 0.0
                prev_vwap = 0.0
                prev_date = current_date

            volume = candle.volume
            if volume > 0:
                tp = (float(candle.high) + float(candle.low) + float(candle.close)) / 3.0
                cum_tp_vol += tp * volume
                cum_vol += volume
                prev_vwap = cum_tp_vol / cum_vol

            vwap_values.append(prev_vwap)

        return vwap_values

    def calculate_consistency(
        self,
        closes: list[float],
        vwap_values: list[float],
        window: int,
        tolerance: float,
    ) -> float | None:
        """Calculate VWAP consistency over the last `window` candles.

        Returns percentage (0.0 to 1.0) of candles where
        |close - vwap| / vwap <= tolerance.
        Returns None if insufficient data (fewer than window candles).
        """
        if len(closes) < window or len(vwap_values) < window:
            return None

        within_count = 0
        for i in range(len(closes) - window, len(closes)):
            vwap = vwap_values[i]
            close = closes[i]
            if vwap == 0.0:
                # Zero VWAP: only count as within if close is also zero
                if close == 0.0:
                    within_count += 1
            else:
                deviation = abs(close - vwap) / vwap
                if deviation <= tolerance:
                    within_count += 1

        return within_count / window

    def calculate_for_symbol(
        self,
        symbol: str,
        timeframe: str,
        candles: list[CandleData],
    ) -> VWAPResult:
        """Calculate VWAP and consistency for a symbol. Caches by (symbol, timeframe, last_timestamp)."""
        if not candles:
            return VWAPResult(
                symbol=symbol, timeframe=timeframe,
                vwap_value=None, consistency_pct=None,
                window_size=self.config.window, is_ranging=None,
            )

        last_timestamp = candles[-1].timestamp
        cache_key = (symbol, timeframe, last_timestamp)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        vwap_values = self.calculate_vwap(candles)
        vwap_value = vwap_values[-1] if vwap_values else None

        closes = [float(c.close) for c in candles]
        consistency_pct = self.calculate_consistency(
            closes, vwap_values, self.config.window, self.config.tolerance,
        )

        is_ranging: bool | None = None
        if consistency_pct is not None:
            is_ranging = consistency_pct >= self.config.ranging_threshold

        result = VWAPResult(
            symbol=symbol,
            timeframe=timeframe,
            vwap_value=vwap_value,
            consistency_pct=consistency_pct,
            window_size=self.config.window,
            is_ranging=is_ranging,
        )
        self._cache[cache_key] = result
        return result

    def calculate_batch(
        self,
        candle_groups: dict[str, dict[str, list[CandleData]]],
    ) -> list[VWAPResult]:
        """Batch calculate VWAP for multiple timeframes and symbols."""
        results: list[VWAPResult] = []
        for timeframe, symbols in candle_groups.items():
            for symbol, candles in symbols.items():
                try:
                    result = self.calculate_for_symbol(symbol, timeframe, candles)
                    results.append(result)
                except Exception:
                    logger.warning(
                        "Error calculating VWAP for %s/%s, skipping",
                        symbol, timeframe,
                    )
        return results

    def clear_cache(self) -> None:
        """Clear the internal VWAP cache."""
        self._cache.clear()
