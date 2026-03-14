"""ORB Range persistence and retrieval service — Story 11.1.

Wraps ORBSetupDetector (Story 2.6) with database persistence via UPSERT
and provides retrieval methods for downstream consumers (breakout detection,
dashboard API).
"""

import logging
from datetime import date
from decimal import Decimal

from sqlalchemy import text

from backend.core.orb_detector import ORBConfig, ORBRangeData, ORBSetupDetector
from backend.core.pattern_detector import CandleData

logger = logging.getLogger(__name__)


class ORBRangeService:
    """Service layer for ORB range capture, storage, and retrieval."""

    def __init__(self, config: ORBConfig | None = None) -> None:
        self.config = config if config is not None else ORBConfig.defaults()
        self.detector = ORBSetupDetector(config=self.config)

    # ------------------------------------------------------------------
    # Store
    # ------------------------------------------------------------------

    async def store_range(
        self,
        session,
        range_data: ORBRangeData,
        account_id: str | None = None,
    ) -> bool:
        """UPSERT single ORB range to database. Returns True on success."""
        try:
            await session.execute(
                text("""
                    INSERT INTO orb_ranges (symbol, trade_date, orb_high, orb_low, range_pct,
                        breakout_high_level, breakout_low_level, is_valid,
                        capture_start, capture_end, account_id, updated_at)
                    VALUES (:symbol, :trade_date, :orb_high, :orb_low, :range_pct,
                        :breakout_high, :breakout_low, :is_valid,
                        :capture_start, :capture_end, :account_id, NOW())
                    ON CONFLICT (symbol, trade_date) DO UPDATE SET
                        orb_high = EXCLUDED.orb_high,
                        orb_low = EXCLUDED.orb_low,
                        range_pct = EXCLUDED.range_pct,
                        breakout_high_level = EXCLUDED.breakout_high_level,
                        breakout_low_level = EXCLUDED.breakout_low_level,
                        is_valid = EXCLUDED.is_valid,
                        capture_start = EXCLUDED.capture_start,
                        capture_end = EXCLUDED.capture_end,
                        account_id = EXCLUDED.account_id,
                        updated_at = NOW()
                """),
                {
                    "symbol": range_data.symbol,
                    "trade_date": range_data.trade_date,
                    "orb_high": float(range_data.orb_high),
                    "orb_low": float(range_data.orb_low),
                    "range_pct": float(range_data.range_pct),
                    "breakout_high": float(range_data.breakout_high_level),
                    "breakout_low": float(range_data.breakout_low_level),
                    "is_valid": range_data.is_valid,
                    "capture_start": range_data.capture_start,
                    "capture_end": range_data.capture_end,
                    "account_id": account_id,
                },
            )
            return True
        except Exception as exc:
            logger.warning(
                "Failed to store ORB range for %s on %s: %s",
                range_data.symbol,
                range_data.trade_date,
                exc,
            )
            return False

    async def store_ranges(
        self,
        session,
        ranges: list[ORBRangeData],
        account_id: str | None = None,
    ) -> int:
        """Batch UPSERT multiple ORB ranges. Returns count of successfully stored."""
        stored = 0
        for rd in ranges:
            if await self.store_range(session, rd, account_id):
                stored += 1
        return stored

    # ------------------------------------------------------------------
    # Capture + Store pipeline
    # ------------------------------------------------------------------

    async def capture_and_store(
        self,
        session,
        candle_groups: dict[str, list[CandleData]] | None,
        trade_date: date,
        account_id: str | None = None,
    ) -> list[ORBRangeData]:
        """Full pipeline: detect ranges -> store to DB -> return results."""
        if not candle_groups:
            logger.warning("Empty candle_groups for ORB capture on %s", trade_date)
            return []

        ranges = self.detector.capture_ranges(candle_groups, trade_date)
        stored = await self.store_ranges(session, ranges, account_id)
        logger.info(
            "ORB capture complete: %d detected, %d stored for %s",
            len(ranges),
            stored,
            trade_date,
        )
        return ranges

    # ------------------------------------------------------------------
    # Retrieval
    # ------------------------------------------------------------------

    async def get_valid_ranges(
        self, session, trade_date: date
    ) -> list[ORBRangeData]:
        """Get valid ORB ranges (is_valid=TRUE) for a date."""
        result = await session.execute(
            text(
                "SELECT * FROM orb_ranges "
                "WHERE trade_date = :td AND is_valid = TRUE"
            ),
            {"td": trade_date},
        )
        rows = result.fetchall()
        return [self._row_to_range_data(row) for row in rows]

    async def get_all_ranges(
        self, session, trade_date: date
    ) -> list[ORBRangeData]:
        """Get all ORB ranges for a date (valid and invalid)."""
        result = await session.execute(
            text("SELECT * FROM orb_ranges WHERE trade_date = :td"),
            {"td": trade_date},
        )
        rows = result.fetchall()
        return [self._row_to_range_data(row) for row in rows]

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _row_to_range_data(self, row) -> ORBRangeData:
        """Convert DB row to ORBRangeData frozen dataclass."""
        return ORBRangeData(
            symbol=row.symbol,
            trade_date=row.trade_date,
            orb_high=Decimal(str(row.orb_high)),
            orb_low=Decimal(str(row.orb_low)),
            range_pct=Decimal(str(row.range_pct)),
            breakout_high_level=Decimal(str(row.breakout_high_level)),
            breakout_low_level=Decimal(str(row.breakout_low_level)),
            is_valid=row.is_valid,
            capture_start=row.capture_start,
            capture_end=row.capture_end,
        )
