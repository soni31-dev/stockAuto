"""Opening Range Breakout (ORB) setup preparation module.

Captures high/low prices during the 9:15-9:45 AM IST opening window
for each watchlist symbol, calculates range percentages, and validates
minimum range thresholds for ORB strategy eligibility (consumed by Epic 11).
"""

import logging
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from backend.core.pattern_detector import CandleData

logger = logging.getLogger(__name__)

# Module-level defaults (match database/seeds/orb_config.sql)
ORB_CAPTURE_START = "09:15"
ORB_CAPTURE_END = "09:45"
ORB_MIN_RANGE_PCT = Decimal("0.5")

# DB parameter names use 'orb_' prefix for namespace safety in system_config.
# This mapping converts DB names → field names explicitly.
_DB_PARAM_MAP: dict[str, str] = {
    "orb_capture_start_time": "capture_start_time",
    "orb_capture_end_time": "capture_end_time",
    "orb_min_range_pct": "min_range_pct",
    "orb_capture_enabled": "capture_enabled",
}


def _parse_time(time_str: str) -> tuple[int, int]:
    """Parse 'HH:MM' string, returning (hour, minute). Raises ValueError on bad format."""
    parts = time_str.split(":")
    if len(parts) != 2:
        raise ValueError(f"Invalid time format '{time_str}', expected HH:MM")
    return int(parts[0]), int(parts[1])


@dataclass(frozen=True)
class ORBRangeData:
    """Captured ORB range data for a single symbol."""

    symbol: str
    trade_date: date
    orb_high: Decimal
    orb_low: Decimal
    range_pct: Decimal
    breakout_high_level: Decimal
    breakout_low_level: Decimal
    is_valid: bool
    capture_start: datetime
    capture_end: datetime


@dataclass(frozen=True)
class ORBConfig:
    """Configuration for ORB range capture."""

    capture_start_time: str = ORB_CAPTURE_START
    capture_end_time: str = ORB_CAPTURE_END
    min_range_pct: Decimal = ORB_MIN_RANGE_PCT
    capture_enabled: bool = True

    @classmethod
    def defaults(cls) -> "ORBConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "ORBConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'orb'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load ORB config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        db_values: dict = {}
        field_names = set(cls.__dataclass_fields__.keys())

        for row in result:
            name = _DB_PARAM_MAP.get(row.parameter_name, row.parameter_name)
            if name not in field_names:
                continue
            value = row.parameter_value
            data_type = row.data_type
            if data_type == "int":
                db_values[name] = int(value)
            elif data_type == "float":
                db_values[name] = Decimal(value)
            elif data_type == "bool":
                db_values[name] = value.lower() in ("true", "1", "yes")
            elif data_type == "string":
                db_values[name] = value

        return cls(**db_values)


class ORBSetupDetector:
    """Detects and captures ORB ranges for watchlist symbols."""

    def __init__(self, config: ORBConfig | None = None) -> None:
        self.config = config if config is not None else ORBConfig.defaults()

    def capture_range(
        self,
        candles: list[CandleData],
        symbol: str,
        trade_date: date,
    ) -> ORBRangeData | None:
        """Capture ORB high/low from candles for a single symbol.

        Returns ORBRangeData with is_valid based on min_range_pct threshold,
        or None if capture is disabled, no candles provided, or data is invalid.
        """
        if not self.config.capture_enabled:
            return None

        if not candles:
            return None

        orb_high = max(c.high for c in candles)
        orb_low = min(c.low for c in candles)

        if orb_low <= 0:
            logger.warning("ORB low is zero/negative for %s, skipping", symbol)
            return None

        range_pct = ((orb_high - orb_low) / orb_low) * Decimal("100")
        is_valid = range_pct >= self.config.min_range_pct

        try:
            start_h, start_m = _parse_time(self.config.capture_start_time)
            end_h, end_m = _parse_time(self.config.capture_end_time)
        except ValueError:
            logger.warning(
                "Invalid capture time config ('%s'/'%s'), using defaults",
                self.config.capture_start_time,
                self.config.capture_end_time,
            )
            start_h, start_m = 9, 15
            end_h, end_m = 9, 45

        capture_start = datetime(
            trade_date.year, trade_date.month, trade_date.day,
            start_h, start_m,
        )
        capture_end = datetime(
            trade_date.year, trade_date.month, trade_date.day,
            end_h, end_m,
        )

        return ORBRangeData(
            symbol=symbol,
            trade_date=trade_date,
            orb_high=orb_high,
            orb_low=orb_low,
            range_pct=range_pct,
            breakout_high_level=orb_high,
            breakout_low_level=orb_low,
            is_valid=is_valid,
            capture_start=capture_start,
            capture_end=capture_end,
        )

    def capture_ranges(
        self,
        candle_groups: dict[str, list[CandleData]],
        trade_date: date,
    ) -> list[ORBRangeData]:
        """Batch capture ORB ranges for multiple symbols.

        Returns list of ORBRangeData for symbols that had candle data.
        Symbols with empty candle lists are skipped.
        """
        results: list[ORBRangeData] = []
        for symbol, candles in candle_groups.items():
            result = self.capture_range(candles, symbol, trade_date)
            if result is not None:
                results.append(result)
        return results
