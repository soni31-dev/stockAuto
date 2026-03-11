"""MACD (Moving Average Convergence Divergence) calculation engine.

Pure Python MACD using EMA from ema_engine. Configurable periods
(default 12/26/9). Does NOT implement MACD histogram acceleration
scoring (Epic 13 scope).
"""

import logging
from dataclasses import dataclass
from datetime import datetime

from backend.core.indicators.ema_engine import EMACalculator
from backend.core.pattern_detector import CandleData

logger = logging.getLogger(__name__)

DEFAULT_MACD_FAST = 12
DEFAULT_MACD_SLOW = 26
DEFAULT_MACD_SIGNAL = 9

_DB_PARAM_MAP: dict[str, str] = {
    "macd_fast_period": "fast_period",
    "macd_slow_period": "slow_period",
    "macd_signal_period": "signal_period",
}


@dataclass(frozen=True)
class MACDConfig:
    """Immutable configuration for MACD calculation."""

    fast_period: int = DEFAULT_MACD_FAST
    slow_period: int = DEFAULT_MACD_SLOW
    signal_period: int = DEFAULT_MACD_SIGNAL

    @classmethod
    def defaults(cls) -> "MACDConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "MACDConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'macd'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load MACD config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        fast = DEFAULT_MACD_FAST
        slow = DEFAULT_MACD_SLOW
        signal = DEFAULT_MACD_SIGNAL

        for row in result:
            field = _DB_PARAM_MAP.get(row.parameter_name)
            if field == "fast_period":
                fast = int(row.parameter_value)
            elif field == "slow_period":
                slow = int(row.parameter_value)
            elif field == "signal_period":
                signal = int(row.parameter_value)

        return cls(fast_period=fast, slow_period=slow, signal_period=signal)


@dataclass(frozen=True)
class MACDResult:
    """Computed MACD values for a symbol/timeframe pair."""

    symbol: str
    timeframe: str
    macd_line: float | None
    signal_line: float | None
    histogram: float | None
    histogram_increasing: bool


class MACDCalculator:
    """Calculates MACD using EMA from ema_engine. Pure Python, no TA-Lib."""

    def __init__(self, config: MACDConfig | None = None) -> None:
        self.config = config if config is not None else MACDConfig.defaults()
        self._ema_calc = EMACalculator()
        self._cache: dict[tuple[str, str, datetime], MACDResult] = {}

    def calculate_macd(
        self,
        closes: list[float],
        fast_period: int,
        slow_period: int,
        signal_period: int,
    ) -> tuple[list[float], list[float], list[float]]:
        """Calculate MACD line, signal line, and histogram.

        Returns ([], [], []) if insufficient data.
        MACD line = fast EMA - slow EMA (aligned to slow EMA length).
        Signal line = EMA of MACD line.
        Histogram = MACD line - signal line.
        """
        fast_ema = self._ema_calc.calculate_ema(closes, fast_period)
        slow_ema = self._ema_calc.calculate_ema(closes, slow_period)

        if not fast_ema or not slow_ema:
            return [], [], []

        # Align: slow EMA is shorter, trim fast EMA to match
        offset = len(fast_ema) - len(slow_ema)
        aligned_fast = fast_ema[offset:]

        macd_line = [f - s for f, s in zip(aligned_fast, slow_ema)]

        # Signal line = EMA of MACD line
        signal_values = self._ema_calc.calculate_ema(macd_line, signal_period)

        if not signal_values:
            return [], [], []

        # Align MACD line to signal line length
        sig_offset = len(macd_line) - len(signal_values)
        aligned_macd = macd_line[sig_offset:]

        histogram = [m - s for m, s in zip(aligned_macd, signal_values)]

        return aligned_macd, signal_values, histogram

    def calculate_for_symbol(
        self,
        symbol: str,
        timeframe: str,
        candles: list[CandleData],
    ) -> MACDResult:
        """Calculate MACD for a symbol. Caches by (symbol, timeframe, last_timestamp)."""
        if not candles:
            return MACDResult(
                symbol=symbol, timeframe=timeframe,
                macd_line=None, signal_line=None, histogram=None,
                histogram_increasing=False,
            )
        last_timestamp = candles[-1].timestamp
        cache_key = (symbol, timeframe, last_timestamp)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        closes = [float(c.close) for c in candles]
        macd_line, signal_line, histogram = self.calculate_macd(
            closes,
            self.config.fast_period,
            self.config.slow_period,
            self.config.signal_period,
        )

        if not macd_line:
            result = MACDResult(
                symbol=symbol,
                timeframe=timeframe,
                macd_line=None,
                signal_line=None,
                histogram=None,
                histogram_increasing=False,
            )
        else:
            hist_increasing = (
                len(histogram) >= 2 and histogram[-1] > histogram[-2]
            )
            result = MACDResult(
                symbol=symbol,
                timeframe=timeframe,
                macd_line=macd_line[-1],
                signal_line=signal_line[-1],
                histogram=histogram[-1],
                histogram_increasing=hist_increasing,
            )

        self._cache[cache_key] = result
        return result

    def calculate_batch(
        self,
        candle_groups: dict[str, dict[str, list[CandleData]]],
    ) -> list[MACDResult]:
        """Batch calculate MACD for multiple timeframes and symbols."""
        results: list[MACDResult] = []
        for timeframe, symbols in candle_groups.items():
            for symbol, candles in symbols.items():
                try:
                    result = self.calculate_for_symbol(symbol, timeframe, candles)
                    results.append(result)
                except Exception:
                    logger.warning(
                        "Error calculating MACD for %s/%s, skipping",
                        symbol, timeframe,
                    )
        return results

    def clear_cache(self) -> None:
        """Clear the internal MACD cache."""
        self._cache.clear()
