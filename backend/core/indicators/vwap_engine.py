"""VWAP (Volume Weighted Average Price) engine.

Story 6.2: VWAP Consistency Analysis for Range Detection.
Story 9.2: VWAP with ±1SD and ±2SD Bands.

Pure Python cumulative VWAP with daily reset, rolling consistency metric,
and standard deviation bands for pullback detection.
"""

import logging
import math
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


@dataclass(frozen=True)
class VWAPBandsResult:
    """VWAP with SD band snapshot for a symbol/timeframe pair."""

    symbol: str
    timeframe: str
    vwap_value: float | None
    upper_1sd: float | None
    lower_1sd: float | None
    upper_2sd: float | None
    lower_2sd: float | None
    current_sd: float | None
    price_zone: str  # ABOVE_2SD, ABOVE_1SD, NEAR_VWAP, BELOW_1SD, BELOW_2SD, UNKNOWN


class VWAPCalculator:
    """Calculates VWAP and consistency metric. Pure Python, no TA-Lib."""

    def __init__(self, config: VWAPConfig | None = None) -> None:
        self.config = config if config is not None else VWAPConfig.defaults()
        self._cache: dict[tuple[str, str, datetime], VWAPResult] = {}
        self._bands_cache: dict[tuple[str, str, datetime], VWAPBandsResult] = {}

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

    def calculate_sd_bands(
        self, candles: list[CandleData],
    ) -> tuple[list[float], list[float], list[float], list[float], list[float]]:
        """Calculate VWAP with ±1SD and ±2SD bands per candle.

        Returns (vwap_series, upper_1sd, lower_1sd, upper_2sd, lower_2sd).
        Uses population SD (divide by N). Resets on daily boundary.
        """
        if not candles:
            return ([], [], [], [], [])

        vwap_series = self.calculate_vwap(candles)

        upper_1sd: list[float] = []
        lower_1sd: list[float] = []
        upper_2sd: list[float] = []
        lower_2sd: list[float] = []

        sum_sq_dev = 0.0
        count = 0
        prev_date = candles[0].timestamp.date()
        prev_sd = 0.0

        for i, candle in enumerate(candles):
            current_date = candle.timestamp.date()

            # Daily reset
            if current_date != prev_date:
                sum_sq_dev = 0.0
                count = 0
                prev_sd = 0.0
                prev_date = current_date

            vwap = vwap_series[i]
            close = float(candle.close)

            if candle.volume > 0:
                count += 1
                dev = close - vwap
                sum_sq_dev += dev * dev
                sd = math.sqrt(sum_sq_dev / count)
                prev_sd = sd
            else:
                # Zero-volume: carry forward previous SD
                sd = prev_sd

            upper_1sd.append(vwap + sd)
            lower_1sd.append(vwap - sd)
            upper_2sd.append(vwap + 2 * sd)
            lower_2sd.append(vwap - 2 * sd)

        return (vwap_series, upper_1sd, lower_1sd, upper_2sd, lower_2sd)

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

    def calculate_bands_for_symbol(
        self,
        symbol: str,
        timeframe: str,
        candles: list[CandleData],
    ) -> VWAPBandsResult:
        """Calculate VWAP SD bands for a symbol. Caches by (symbol, timeframe, last_timestamp)."""
        if not candles:
            return VWAPBandsResult(
                symbol=symbol, timeframe=timeframe,
                vwap_value=None, upper_1sd=None, lower_1sd=None,
                upper_2sd=None, lower_2sd=None,
                current_sd=None, price_zone="UNKNOWN",
            )

        last_timestamp = candles[-1].timestamp
        cache_key = (symbol, timeframe, last_timestamp)
        cached = self._bands_cache.get(cache_key)
        if cached is not None:
            return cached

        vwap_s, u1, l1, u2, l2 = self.calculate_sd_bands(candles)

        vwap_value = vwap_s[-1]
        upper_1sd = u1[-1]
        lower_1sd = l1[-1]
        upper_2sd = u2[-1]
        lower_2sd = l2[-1]
        current_sd = (upper_1sd - vwap_value)  # sd = upper_1sd - vwap

        close = float(candles[-1].close)
        price_zone = self._classify_price_zone(
            close, vwap_value, upper_1sd, lower_1sd, upper_2sd, lower_2sd,
        )

        result = VWAPBandsResult(
            symbol=symbol, timeframe=timeframe,
            vwap_value=vwap_value, upper_1sd=upper_1sd, lower_1sd=lower_1sd,
            upper_2sd=upper_2sd, lower_2sd=lower_2sd,
            current_sd=current_sd, price_zone=price_zone,
        )
        self._bands_cache[cache_key] = result
        return result

    @staticmethod
    def _classify_price_zone(
        close: float, vwap: float,
        upper_1sd: float, lower_1sd: float,
        upper_2sd: float, lower_2sd: float,
    ) -> str:
        """Classify price position relative to VWAP SD bands.

        ABOVE_2SD:  close > upper_2sd
        ABOVE_1SD:  upper_1sd < close <= upper_2sd
        NEAR_VWAP:  lower_1sd <= close <= upper_1sd
        BELOW_1SD:  lower_2sd <= close < lower_1sd
        BELOW_2SD:  close < lower_2sd
        """
        if close > upper_2sd:
            return "ABOVE_2SD"
        if close > upper_1sd:
            return "ABOVE_1SD"
        if close < lower_2sd:
            return "BELOW_2SD"
        if close < lower_1sd:
            return "BELOW_1SD"
        return "NEAR_VWAP"

    def clear_cache(self) -> None:
        """Clear the internal VWAP caches."""
        self._cache.clear()
        self._bands_cache.clear()
