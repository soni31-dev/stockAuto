"""Event-aware trading gate.

Checks the event_calendar table for HIGH/MEDIUM-impact scheduled events
near the current time. Returns a decision:
  - block:  trade is fully blocked (high-impact event within ±block_window)
  - resize: trade allowed at reduced size (medium-impact within window)
  - allow:  no relevant events nearby

The hard list of NSE/global high-impact events for 2026 is seeded into
event_calendar by the migration; operators can add more via the
existing /events API endpoints.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, time as dt_time, timedelta, timezone

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))


@dataclass(frozen=True)
class EventGateConfig:
    """Configuration for event gate."""

    enabled: bool = True
    high_impact_block_minutes: int = 30      # block ±30 min around HIGH events
    medium_impact_resize_minutes: int = 15   # resize ±15 min around MEDIUM events
    medium_impact_size_multiplier: float = 0.5  # halve size on MEDIUM

    @classmethod
    def defaults(cls) -> "EventGateConfig":
        return cls()


@dataclass(frozen=True)
class EventDecision:
    """Decision for a candidate trade given upcoming events."""

    action: str                 # "ALLOW" | "BLOCK" | "RESIZE"
    size_multiplier: float
    reason: str
    matching_event: str | None = None


async def evaluate_events(
    session,
    now: datetime,
    symbol: str | None = None,
    config: EventGateConfig | None = None,
) -> EventDecision:
    """Decide whether to allow, resize, or block a trade entry now.

    Args:
        session: SQLAlchemy async session.
        now: Current datetime (any tz; converted to IST).
        symbol: Optional symbol — matches symbol-specific events too.
        config: Gate config; uses defaults if None.
    """
    cfg = config if config is not None else EventGateConfig.defaults()
    if not cfg.enabled:
        return EventDecision("ALLOW", 1.0, "EVENT_GATE_DISABLED")

    now_ist = now.astimezone(IST)
    today_ist = now_ist.date()
    now_t = now_ist.time()

    from sqlalchemy import text

    try:
        result = await session.execute(
            text("""
                SELECT event_type, event_date, event_time, symbol, risk_level,
                       confidence_adjustment, position_size_multiplier,
                       trading_enabled, notes
                FROM event_calendar
                WHERE event_date = :today
                  AND is_deleted = FALSE
                  AND (symbol IS NULL OR symbol = :sym)
                ORDER BY event_time NULLS FIRST
            """),
            {"today": today_ist, "sym": symbol or ""},
        )
        events = list(result.fetchall())
    except Exception as exc:
        logger.warning("Event-gate query failed: %s; allowing trade", exc)
        return EventDecision("ALLOW", 1.0, "EVENT_LOOKUP_FAILED")

    if not events:
        return EventDecision("ALLOW", 1.0, "NO_EVENTS_TODAY")

    # All-day events with NULL event_time → blocking applies all day
    for ev in events:
        if ev.event_time is None and ev.risk_level == "HIGH":
            if ev.trading_enabled is False:
                return EventDecision(
                    "BLOCK", 0.0,
                    f"HIGH-impact all-day event: {ev.event_type}",
                    matching_event=ev.event_type,
                )

    # Time-windowed events
    for ev in events:
        if ev.event_time is None:
            continue
        ev_dt = datetime.combine(ev.event_date, ev.event_time).replace(tzinfo=IST)
        delta = (ev_dt - now_ist).total_seconds() / 60  # minutes

        if ev.risk_level == "HIGH" and abs(delta) <= cfg.high_impact_block_minutes:
            return EventDecision(
                "BLOCK", 0.0,
                f"HIGH-impact event {ev.event_type} {'in' if delta>=0 else 'just'} "
                f"{abs(int(delta))} min",
                matching_event=ev.event_type,
            )
        if ev.risk_level == "MEDIUM" and abs(delta) <= cfg.medium_impact_resize_minutes:
            mult = float(ev.position_size_multiplier or cfg.medium_impact_size_multiplier)
            return EventDecision(
                "RESIZE", mult,
                f"MEDIUM-impact event {ev.event_type} {'in' if delta>=0 else 'just'} "
                f"{abs(int(delta))} min — sizing × {mult}",
                matching_event=ev.event_type,
            )

    return EventDecision("ALLOW", 1.0, "NO_NEAR_EVENTS")
