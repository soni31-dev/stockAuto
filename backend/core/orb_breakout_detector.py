"""ORB Breakout Detection with Volume Confirmation — Story 11.2.

Detects when price breaks above orb_high (LONG) or below orb_low (SHORT),
confirms with volume > 120% of average and Nifty 50 directional alignment.
Pure engine: receives all data via parameters, no DB/WS access.
"""

import logging
from dataclasses import dataclass
from decimal import Decimal

from backend.core.orb_detector import ORBRangeData
from backend.core.pattern_detector import CandleData

logger = logging.getLogger(__name__)

# Module-level defaults
_DEFAULT_ORB_BREAKOUT_VOLUME_PCT = 1.2
_DEFAULT_ORB_BREAKOUT_VOLUME_LOOKBACK = 5
_DEFAULT_ORB_BREAKOUT_NIFTY_REQUIRED = True

_ORB_BREAKOUT_DB_PARAM_MAP: dict[str, str] = {
    "orb_breakout_volume_pct": "volume_pct",
    "orb_breakout_volume_lookback": "volume_lookback",
    "orb_breakout_nifty_required": "nifty_required",
}


@dataclass(frozen=True)
class ORBBreakoutConfig:
    """Configuration for ORB breakout detection."""

    volume_pct: float = _DEFAULT_ORB_BREAKOUT_VOLUME_PCT
    volume_lookback: int = _DEFAULT_ORB_BREAKOUT_VOLUME_LOOKBACK
    nifty_required: bool = _DEFAULT_ORB_BREAKOUT_NIFTY_REQUIRED

    @classmethod
    def defaults(cls) -> "ORBBreakoutConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "ORBBreakoutConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'orb_breakout'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load ORB breakout config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        kwargs: dict = {}
        for row in result:
            field = _ORB_BREAKOUT_DB_PARAM_MAP.get(row.parameter_name)
            if field == "volume_pct":
                kwargs["volume_pct"] = float(row.parameter_value)
            elif field == "volume_lookback":
                kwargs["volume_lookback"] = int(row.parameter_value)
            elif field == "nifty_required":
                kwargs["nifty_required"] = row.parameter_value.lower() in ("true", "1", "yes")

        return cls(**kwargs)


@dataclass(frozen=True)
class ORBBreakoutResult:
    """Result of breakout detection for a single symbol."""

    symbol: str
    breakout_type: str  # "LONG", "SHORT", "NONE"
    is_confirmed: bool
    breakout_price: Decimal | None
    orb_high: Decimal
    orb_low: Decimal
    volume_ratio: float | None
    nifty_aligned: bool
    reason: str

    @classmethod
    def no_breakout(cls, symbol: str, orb_range: ORBRangeData) -> "ORBBreakoutResult":
        """Factory for quick no-breakout results."""
        return cls(
            symbol=symbol,
            breakout_type="NONE",
            is_confirmed=False,
            breakout_price=None,
            orb_high=orb_range.orb_high,
            orb_low=orb_range.orb_low,
            volume_ratio=None,
            nifty_aligned=False,
            reason="no_breakout",
        )


class ORBBreakoutDetector:
    """Detects and confirms ORB breakouts with volume and Nifty checks."""

    def __init__(self, config: ORBBreakoutConfig | None = None) -> None:
        self.config = config if config is not None else ORBBreakoutConfig.defaults()

    def check_breakout(
        self,
        orb_range: ORBRangeData,
        current_candle: CandleData,
        recent_candles: list[CandleData],
        nifty_direction: str,
    ) -> ORBBreakoutResult:
        """Check if current candle breaks the ORB range with confirmation."""
        # Guard: invalid ORB range
        if not orb_range.is_valid:
            return ORBBreakoutResult(
                symbol=orb_range.symbol,
                breakout_type="NONE",
                is_confirmed=False,
                breakout_price=None,
                orb_high=orb_range.orb_high,
                orb_low=orb_range.orb_low,
                volume_ratio=None,
                nifty_aligned=False,
                reason="invalid_orb_range",
            )

        # Detect breakout direction (strict comparison)
        current_close = current_candle.close
        if current_close > orb_range.orb_high:
            breakout_type = "LONG"
        elif current_close < orb_range.orb_low:
            breakout_type = "SHORT"
        else:
            return ORBBreakoutResult.no_breakout(orb_range.symbol, orb_range)

        # Volume confirmation
        volume_ok, volume_ratio = self._check_volume_confirmation(
            current_candle, recent_candles
        )

        # Nifty alignment
        nifty_ok = self._check_nifty_alignment(breakout_type, nifty_direction)

        # Determine reason
        if not volume_ok and volume_ratio is None and len(recent_candles) < self.config.volume_lookback:
            reason = "insufficient_volume_data"
            if not nifty_ok:
                reason = "insufficient_volume_data_and_nifty"
        elif volume_ok and nifty_ok:
            reason = "confirmed"
        elif not volume_ok and not nifty_ok:
            reason = "unconfirmed_volume_and_nifty"
        elif not volume_ok:
            reason = "unconfirmed_volume"
        else:
            reason = "unconfirmed_nifty"

        return ORBBreakoutResult(
            symbol=orb_range.symbol,
            breakout_type=breakout_type,
            is_confirmed=volume_ok and nifty_ok,
            breakout_price=current_close,
            orb_high=orb_range.orb_high,
            orb_low=orb_range.orb_low,
            volume_ratio=volume_ratio,
            nifty_aligned=nifty_ok,
            reason=reason,
        )

    def check_breakouts(
        self,
        orb_ranges: list[ORBRangeData],
        candle_map: dict[str, list[CandleData]],
        nifty_direction: str,
    ) -> list[ORBBreakoutResult]:
        """Batch check breakouts for multiple symbols."""
        results: list[ORBBreakoutResult] = []
        for orb_range in orb_ranges:
            candles = candle_map.get(orb_range.symbol, [])
            if not candles:
                results.append(ORBBreakoutResult.no_breakout(orb_range.symbol, orb_range))
                continue
            current_candle = candles[-1]
            recent_candles = candles[:-1]
            result = self.check_breakout(orb_range, current_candle, recent_candles, nifty_direction)
            results.append(result)
        return results

    def _check_volume_confirmation(
        self, current_candle: CandleData, recent_candles: list[CandleData]
    ) -> tuple[bool, float | None]:
        """Check if current candle volume >= config.volume_pct of recent average."""
        if len(recent_candles) < self.config.volume_lookback:
            return (False, None)

        lookback = recent_candles[-self.config.volume_lookback :]
        avg_volume = sum(c.volume for c in lookback) / len(lookback)

        if avg_volume <= 0:
            return (False, None)

        ratio = current_candle.volume / avg_volume
        return (ratio >= self.config.volume_pct, ratio)

    def _check_nifty_alignment(self, breakout_type: str, nifty_direction: str) -> bool:
        """Check if Nifty 50 direction aligns with breakout."""
        if not self.config.nifty_required:
            return True

        if breakout_type == "LONG":
            return nifty_direction == "BULLISH"
        elif breakout_type == "SHORT":
            return nifty_direction == "BEARISH"

        return False
