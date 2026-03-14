"""Event-based confidence and position size adjustment service.

Story 5.2: Confidence threshold adjustments based on event_calendar.
Story 5.3: Position size reduction via event position_size_multiplier.
Story 5.4: US Fed decision trading block (first 30 minutes).
"""

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.event_calendar import EventCalendar
from backend.utils.audit import audit_trade_decision

logger = logging.getLogger(__name__)

# Story 5.4: US Fed decision block configuration
FED_BLOCK_START_TIME = "09:15"
FED_BLOCK_DURATION_MINUTES = 30


@dataclass(frozen=True)
class FedBlockResult:
    """Immutable result of US Fed decision block check."""

    is_blocked: bool = False
    block_reason: str = ""
    block_end_time: str = ""
    fed_event_found: bool = False
    event_details: str = ""


@dataclass(frozen=True)
class EventAdjustment:
    """Immutable result of querying today's event adjustments."""

    total_confidence_adjustment: int
    trading_enabled: bool
    active_events: tuple[str, ...]
    details: tuple[tuple[str, int], ...]
    position_size_multiplier: float = 1.0


class EventAdjustmentService:
    """Queries event_calendar and calculates today's confidence adjustments."""

    async def get_today_adjustments(
        self,
        db: AsyncSession,
        symbol: str | None = None,
        today: date | None = None,
    ) -> EventAdjustment:
        """Query today's active events and calculate cumulative adjustments.

        Includes global events (symbol IS NULL) plus symbol-specific events
        if a symbol is provided.
        """
        if today is None:
            today = datetime.now(ZoneInfo("Asia/Kolkata")).date()

        query = (
            select(EventCalendar)
            .where(EventCalendar.is_deleted == False)  # noqa: E712
            .where(EventCalendar.event_date == today)
        )

        if symbol is not None:
            from sqlalchemy import or_

            query = query.where(
                or_(
                    EventCalendar.symbol.is_(None),
                    EventCalendar.symbol == symbol,
                )
            )
        else:
            query = query.where(EventCalendar.symbol.is_(None))

        result = await db.execute(query)
        events = result.scalars().all()

        if not events:
            logger.debug("No events today (%s)", today)
            return EventAdjustment(
                total_confidence_adjustment=0,
                trading_enabled=True,
                active_events=(),
                details=(),
            )

        total_adjustment = sum(e.confidence_adjustment for e in events)
        trading_enabled = all(e.trading_enabled for e in events)
        active_events = tuple(e.event_type for e in events)
        details = tuple((e.event_type, e.confidence_adjustment) for e in events)
        position_size_multiplier = float(min(e.position_size_multiplier for e in events))

        logger.info(
            "Event adjustments for %s: total=%+d, trading_enabled=%s, "
            "pos_size_mult=%.2f, events=%s",
            today,
            total_adjustment,
            trading_enabled,
            position_size_multiplier,
            active_events,
        )

        return EventAdjustment(
            total_confidence_adjustment=total_adjustment,
            trading_enabled=trading_enabled,
            active_events=active_events,
            details=details,
            position_size_multiplier=position_size_multiplier,
        )

    def calculate_adjusted_threshold(
        self, base_threshold: int, adjustment: EventAdjustment,
    ) -> int:
        """Apply event adjustment to base threshold. Clamps to [0, 100]."""
        if not adjustment.trading_enabled:
            return 100
        adjusted = base_threshold + adjustment.total_confidence_adjustment
        if adjusted > 100:
            logger.warning(
                "Confidence threshold clamped to 100 (was %d)", adjusted,
            )
            return 100
        return max(0, adjusted)

    def is_trading_enabled(self, adjustment: EventAdjustment) -> bool:
        """Check if trading is enabled based on event adjustments."""
        return adjustment.trading_enabled

    async def log_adjustment_to_audit(
        self,
        adjustment: EventAdjustment,
        base_threshold: int,
        adjusted_threshold: int,
        symbol: str | None = None,
    ) -> None:
        """Log event-based threshold adjustment to audit trail (AC #6).

        Uses existing audit_trade_decision which silently catches exceptions.
        Only logs when there is an actual adjustment (adjustment > 0 or trading disabled).
        """
        if not adjustment.active_events:
            return

        event_list = ", ".join(
            f"{et}({adj:+d})" for et, adj in adjustment.details
        )

        if not adjustment.trading_enabled:
            await audit_trade_decision(
                event_type="EVENT_TRADING_DISABLED",
                event_description=f"Trading disabled due to events: {event_list}",
                decision_reasoning=f"Active events: {event_list}",
                symbol=symbol,
            )
        elif adjustment.total_confidence_adjustment != 0:
            # Log both positive (threshold raised) and negative (threshold lowered) adjustments
            await audit_trade_decision(
                event_type="EVENT_THRESHOLD_ADJUSTMENT",
                event_description=(
                    f"Confidence threshold raised from {base_threshold} "
                    f"to {adjusted_threshold} due to {event_list}"
                ),
                decision_reasoning=f"Active events: {event_list}",
                confidence_score=adjusted_threshold,
                symbol=symbol,
            )

    async def log_position_size_reduction(
        self,
        adjustment: EventAdjustment,
        original_quantity: int,
        reduced_quantity: int,
        symbol: str | None = None,
    ) -> None:
        """Log event-based position size reduction to audit trail (Story 5.3 AC #5).

        Only logs when multiplier < 1.0 (actual reduction applied).
        """
        if adjustment.position_size_multiplier >= 1.0 or adjustment.position_size_multiplier == 0.0:
            return

        event_list = ", ".join(adjustment.active_events)
        await audit_trade_decision(
            event_type="EVENT_SIZE_REDUCTION",
            event_description=(
                f"Position size reduced from {original_quantity} to {reduced_quantity} "
                f"(multiplier={adjustment.position_size_multiplier}) due to {event_list}"
            ),
            decision_reasoning=f"Active events: {event_list}",
            symbol=symbol,
        )

    async def check_fed_block(
        self,
        db: AsyncSession,
        current_time_ist: datetime | None = None,
        today: date | None = None,
    ) -> FedBlockResult:
        """Check if US Fed decision trading block is active (Story 5.4).

        Queries event_calendar for US_FED_DECISION events today.
        If found AND current IST time is within block window, returns blocked.
        Block window: [FED_BLOCK_START_TIME, FED_BLOCK_START_TIME + FED_BLOCK_DURATION_MINUTES).

        Note: current_time_ist should be IST (Asia/Kolkata). The default
        datetime.now() assumes the server timezone matches IST.
        """
        if today is None:
            today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
        if current_time_ist is None:
            current_time_ist = datetime.now(ZoneInfo("Asia/Kolkata"))

        query = (
            select(EventCalendar)
            .where(EventCalendar.is_deleted == False)  # noqa: E712
            .where(EventCalendar.event_date == today)
            .where(EventCalendar.event_type == "US_FED_DECISION")
        )
        result = await db.execute(query)
        event = result.scalars().first()

        if not event:
            logger.debug("No US_FED_DECISION events today (%s)", today)
            return FedBlockResult()

        # Parse block window
        block_start = datetime.strptime(FED_BLOCK_START_TIME, "%H:%M").time()
        block_end_dt = datetime.combine(today, block_start) + timedelta(minutes=FED_BLOCK_DURATION_MINUTES)
        block_end = block_end_dt.time()
        block_end_str = block_end.strftime("%H:%M")

        current_time = current_time_ist.time() if isinstance(current_time_ist, datetime) else current_time_ist

        if block_start <= current_time < block_end:
            logger.info(
                "Fed decision block ACTIVE for %s: %s\u2013%s IST",
                today, FED_BLOCK_START_TIME, block_end_str,
            )
            return FedBlockResult(
                is_blocked=True,
                block_reason="FED_DECISION_BLOCK",
                block_end_time=block_end_str,
                fed_event_found=True,
                event_details=f"US_FED_DECISION on {today}",
            )

        logger.debug(
            "US_FED_DECISION event on %s but outside block window (%s–%s)",
            today, FED_BLOCK_START_TIME, block_end_str,
        )
        return FedBlockResult(
            fed_event_found=True,
            event_details=f"US_FED_DECISION on {today} (outside block window)",
        )

    async def log_fed_block(self, result: FedBlockResult) -> None:
        """Log Fed block decision to audit trail (Story 5.4 AC #6).

        Only logs when block is active.
        """
        if not result.is_blocked:
            return

        await audit_trade_decision(
            event_type="FED_DECISION_BLOCK_ACTIVE",
            event_description=(
                f"Trading blocked {FED_BLOCK_START_TIME}\u2013{result.block_end_time} IST "
                f"due to {result.event_details}"
            ),
            decision_reasoning=f"Fed block: {result.block_reason}",
        )

    async def notify_fed_block_start(self, result: FedBlockResult) -> None:
        """Send Fed block start Telegram alert and audit log (Story 5.4 AC #3).

        Only notifies when block is active.
        """
        if not result.is_blocked:
            return

        msg = f"Fed decision block: trading paused until {result.block_end_time} IST"
        await audit_trade_decision(
            event_type="FED_BLOCK_STARTED",
            event_description=msg,
            decision_reasoning=f"Fed block started: {result.event_details}",
        )
        await self._send_telegram_alert(msg)

    async def notify_fed_block_end(self) -> None:
        """Send Fed block end Telegram alert and audit log (Story 5.4 AC #4)."""
        msg = "Fed decision block ended: trading resumed"
        await audit_trade_decision(
            event_type="FED_BLOCK_ENDED",
            event_description=msg,
            decision_reasoning="Fed block window expired",
        )
        await self._send_telegram_alert(msg)

    @staticmethod
    async def _send_telegram_alert(message: str) -> None:
        """Send Telegram alert using NotificationManager. Never crashes."""
        try:
            from backend.core.config import get_settings
            from backend.services.notification import NotificationManager, TelegramAlerter

            settings = get_settings()
            telegram = TelegramAlerter(
                bot_token=settings.telegram_bot_token,
                chat_id=settings.telegram_chat_id,
            )
            nm = NotificationManager(telegram=telegram)
            await nm.send_alert(message)
        except Exception as e:
            logger.warning("Failed to send Fed block Telegram alert: %s", e)
