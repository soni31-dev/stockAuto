"""RSI (Relative Strength Index) calculation engine.

Pure Python Wilder's smoothing RSI with configurable period (default 14).
Does NOT implement RSI gradient scoring (Epic 13 scope).
"""

import logging
from dataclasses import dataclass
from datetime import datetime

from backend.core.pattern_detector import CandleData

logger = logging.getLogger(__name__)

DEFAULT_RSI_PERIOD = 14

_DB_PARAM_MAP: dict[str, str] = {
    "rsi_period": "period",
}


@dataclass(frozen=True)
class RSIConfig:
    """Immutable configuration for RSI calculation."""

    period: int = DEFAULT_RSI_PERIOD

    @classmethod
    def defaults(cls) -> "RSIConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "RSIConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'rsi'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load RSI config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        period = DEFAULT_RSI_PERIOD
        for row in result:
            field = _DB_PARAM_MAP.get(row.parameter_name)
            if field == "period":
                period = int(row.parameter_value)

        return cls(period=period)


@dataclass(frozen=True)
class RSIResult:
    """Computed RSI value for a symbol/timeframe pair."""

    symbol: str
    timeframe: str
    rsi_value: float | None
    rsi_period: int


class RSICalculator:
    """Calculates RSI using Wilder's smoothing. Pure Python, no TA-Lib."""

    def __init__(self, config: RSIConfig | None = None) -> None:
        self.config = config if config is not None else RSIConfig.defaults()
        self._cache: dict[tuple[str, str, datetime], RSIResult] = {}

    def calculate_rsi(self, closes: list[float], period: int) -> list[float]:
        """Calculate RSI using Wilder's smoothing formula.

        Returns empty list if insufficient data (len(closes) < period + 1).
        """
        if period <= 0 or len(closes) < period + 1:
            return []

        changes = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
        gains = [max(0.0, c) for c in changes]
        losses = [max(0.0, -c) for c in changes]

        avg_gain = sum(gains[:period]) / period
        avg_loss = sum(losses[:period]) / period

        rsi_values: list[float] = []

        if avg_gain == 0 and avg_loss == 0:
            rsi_values.append(50.0)
        elif avg_loss == 0:
            rsi_values.append(100.0)
        else:
            rs = avg_gain / avg_loss
            rsi_values.append(100.0 - (100.0 / (1.0 + rs)))

        for i in range(period, len(changes)):
            avg_gain = (avg_gain * (period - 1) + gains[i]) / period
            avg_loss = (avg_loss * (period - 1) + losses[i]) / period
            if avg_gain == 0 and avg_loss == 0:
                rsi_values.append(50.0)
                continue
            elif avg_loss == 0:
                rsi_values.append(100.0)
            else:
                rs = avg_gain / avg_loss
                rsi_values.append(100.0 - (100.0 / (1.0 + rs)))

        return rsi_values

    def calculate_for_symbol(
        self,
        symbol: str,
        timeframe: str,
        candles: list[CandleData],
    ) -> RSIResult:
        """Calculate RSI for a symbol. Caches by (symbol, timeframe, last_timestamp)."""
        if not candles:
            return RSIResult(
                symbol=symbol, timeframe=timeframe,
                rsi_value=None, rsi_period=self.config.period,
            )
        last_timestamp = candles[-1].timestamp
        cache_key = (symbol, timeframe, last_timestamp)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        closes = [float(c.close) for c in candles]
        rsi_values = self.calculate_rsi(closes, self.config.period)
        rsi_value = rsi_values[-1] if rsi_values else None

        result = RSIResult(
            symbol=symbol,
            timeframe=timeframe,
            rsi_value=rsi_value,
            rsi_period=self.config.period,
        )
        self._cache[cache_key] = result
        return result

    def calculate_batch(
        self,
        candle_groups: dict[str, dict[str, list[CandleData]]],
    ) -> list[RSIResult]:
        """Batch calculate RSI for multiple timeframes and symbols."""
        results: list[RSIResult] = []
        for timeframe, symbols in candle_groups.items():
            for symbol, candles in symbols.items():
                try:
                    result = self.calculate_for_symbol(symbol, timeframe, candles)
                    results.append(result)
                except Exception:
                    logger.warning(
                        "Error calculating RSI for %s/%s, skipping",
                        symbol, timeframe,
                    )
        return results

    def clear_cache(self) -> None:
        """Clear the internal RSI cache."""
        self._cache.clear()
