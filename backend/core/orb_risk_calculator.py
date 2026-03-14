"""ORB Risk Calculator — Story 11.3.

Calculates stop-loss (opposite end of ORB range), target (range projected),
and time validity for ORB breakout trades.
Pure engine: receives all data via parameters, no DB/WS access.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, time
from decimal import Decimal

from backend.core.orb_detector import ORBRangeData

logger = logging.getLogger(__name__)

# Module-level defaults
_DEFAULT_ORB_ENTRY_CUTOFF_TIME = "11:00"

_ORB_RISK_DB_PARAM_MAP: dict[str, str] = {
    "orb_entry_cutoff_time": "entry_cutoff_time",
}


@dataclass(frozen=True)
class ORBRiskConfig:
    """Configuration for ORB risk calculation."""

    entry_cutoff_time: str = _DEFAULT_ORB_ENTRY_CUTOFF_TIME

    @classmethod
    def defaults(cls) -> "ORBRiskConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "ORBRiskConfig":
        from sqlalchemy import text

        try:
            rows = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM system_config WHERE category = 'orb_risk'"
                )
            ).fetchall()
            params = {r.parameter_name: r.parameter_value for r in rows}
        except Exception:
            logger.warning("Failed to load ORB risk config, using defaults")
            return cls()

        if not params:
            return cls()

        kwargs: dict[str, object] = {}
        for db_name, field_name in _ORB_RISK_DB_PARAM_MAP.items():
            raw = params.get(db_name)
            if raw is not None:
                kwargs[field_name] = raw

        return cls(**kwargs)


@dataclass(frozen=True)
class ORBRiskResult:
    """Result of ORB risk calculation for a breakout trade."""

    symbol: str = ""
    breakout_type: str = ""
    entry_price: Decimal = Decimal("0")
    sl_price: Decimal = Decimal("0")
    target_price: Decimal = Decimal("0")
    sl_distance: Decimal = Decimal("0")
    target_distance: Decimal = Decimal("0")
    range_value: Decimal = Decimal("0")
    risk_reward_ratio: float = 0.0
    time_valid: bool = False
    is_valid: bool = False
    reason: str = ""


class ORBRiskCalculator:
    """Calculates SL, target, and time validity for ORB breakout trades."""

    def __init__(self, config: ORBRiskConfig | None = None) -> None:
        self.config = config if config is not None else ORBRiskConfig.defaults()

    def _parse_cutoff_time(self) -> time:
        parts = self.config.entry_cutoff_time.split(":")
        return time(int(parts[0]), int(parts[1]))

    def calculate_orb_risk(
        self,
        orb_range: ORBRangeData,
        breakout_type: str,
        breakout_price: Decimal,
        current_time: datetime,
    ) -> ORBRiskResult:
        """Calculate ORB-specific SL, target, and time validity.

        Args:
            orb_range: ORB range data from Story 2.6/11.1
            breakout_type: "LONG" or "SHORT" from Story 11.2
            breakout_price: Price at which breakout occurred
            current_time: Current datetime for time cutoff check

        Returns:
            ORBRiskResult with SL, target, distances, R:R, and validity
        """
        symbol = orb_range.symbol
        base = dict(symbol=symbol, breakout_type=breakout_type, entry_price=breakout_price)

        # Guard: invalid breakout type
        bt = breakout_type.upper()
        if bt not in ("LONG", "SHORT"):
            return ORBRiskResult(**base, is_valid=False, reason="invalid_breakout_type")

        # Normalize breakout_type for all subsequent paths
        base["breakout_type"] = bt

        # Guard: time cutoff
        cutoff = self._parse_cutoff_time()
        current_t = current_time.time()
        time_valid = current_t < cutoff
        if not time_valid:
            return ORBRiskResult(
                **base, time_valid=False, is_valid=False, reason="past_entry_cutoff"
            )

        # Calculate range
        range_value = orb_range.orb_high - orb_range.orb_low

        # SL and target
        if bt == "LONG":
            sl_price = orb_range.orb_low
            target_price = breakout_price + range_value
        else:
            sl_price = orb_range.orb_high
            target_price = breakout_price - range_value

        sl_distance = abs(breakout_price - sl_price)
        target_distance = abs(target_price - breakout_price)

        # Risk/reward ratio
        rr_ratio = float(target_distance / sl_distance) if sl_distance > 0 else 0.0

        return ORBRiskResult(
            symbol=symbol,
            breakout_type=bt,
            entry_price=breakout_price,
            sl_price=sl_price,
            target_price=target_price,
            sl_distance=sl_distance,
            target_distance=target_distance,
            range_value=range_value,
            risk_reward_ratio=rr_ratio,
            time_valid=True,
            is_valid=True,
            reason="valid",
        )
