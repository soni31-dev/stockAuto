"""Audit logging service for SEBI compliance.

Story 16.1: 5-Year Audit Trail with Immutable Logs
Provides functions to log trading decisions and query audit history.
"""

import csv
import io
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.audit_trail import AuditTrail

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))

# Standard event types
EVENT_PATTERN_DETECTED = "pattern_detected"
EVENT_TRADE_ENTRY = "trade_entry"
EVENT_TRADE_EXIT = "trade_exit"
EVENT_RISK_TRIGGERED = "risk_rule_triggered"
EVENT_KILL_SWITCH = "kill_switch_activated"
EVENT_CONFIG_CHANGED = "config_changed"
EVENT_SYSTEM_START = "system_start"
EVENT_SYSTEM_STOP = "system_stop"
EVENT_ORDER_PLACED = "order_placed"
EVENT_ORDER_FILLED = "order_filled"
EVENT_ERROR = "error"


async def log_audit_event(
    db: AsyncSession,
    event_type: str,
    decision_data: dict[str, Any],
    symbol: str | None = None,
    account_id: int | None = None,
    actor: str = "system",
    metadata: dict[str, Any] | None = None,
) -> AuditTrail:
    """Log an immutable audit trail event.

    Args:
        db: Async database session.
        event_type: Type of event (use EVENT_* constants).
        decision_data: JSONB data with decision details.
        symbol: Optional trading symbol.
        account_id: Optional account ID for multi-account tracking.
        actor: Who/what triggered the event.
        metadata: Optional additional metadata.

    Returns:
        The created AuditTrail record.
    """
    record = AuditTrail(
        event_type=event_type,
        symbol=symbol,
        account_id=account_id,
        actor=actor,
        decision_data=decision_data,
        metadata_=metadata,
    )
    db.add(record)
    await db.flush()

    logger.debug(
        "Audit event logged: %s symbol=%s actor=%s",
        event_type, symbol, actor,
    )
    return record


async def query_audit_trail(
    db: AsyncSession,
    start_date: date | None = None,
    end_date: date | None = None,
    event_type: str | None = None,
    symbol: str | None = None,
    account_id: int | None = None,
    limit: int = 1000,
    offset: int = 0,
) -> tuple[list[AuditTrail], int]:
    """Query audit trail with filters.

    Returns:
        Tuple of (records, total_count).
    """
    conditions = []

    if start_date:
        start_dt = datetime(start_date.year, start_date.month, start_date.day, tzinfo=IST)
        conditions.append(AuditTrail.timestamp >= start_dt)

    if end_date:
        end_dt = datetime(end_date.year, end_date.month, end_date.day, 23, 59, 59, tzinfo=IST)
        conditions.append(AuditTrail.timestamp <= end_dt)

    if event_type:
        conditions.append(AuditTrail.event_type == event_type)

    if symbol:
        conditions.append(AuditTrail.symbol == symbol)

    if account_id is not None:
        conditions.append(AuditTrail.account_id == account_id)

    where_clause = and_(*conditions) if conditions else True

    # Count query
    from sqlalchemy import func
    count_result = await db.execute(
        select(func.count(AuditTrail.id)).where(where_clause)
    )
    total = count_result.scalar() or 0

    # Data query
    result = await db.execute(
        select(AuditTrail)
        .where(where_clause)
        .order_by(AuditTrail.timestamp.desc())
        .limit(limit)
        .offset(offset)
    )
    records = list(result.scalars().all())

    return records, total


async def export_audit_csv(
    db: AsyncSession,
    start_date: date,
    end_date: date,
    event_type: str | None = None,
    symbol: str | None = None,
) -> str:
    """Export audit trail to CSV string for compliance reporting.

    Args:
        db: Async database session.
        start_date: Start of export range.
        end_date: End of export range.
        event_type: Optional filter.
        symbol: Optional filter.

    Returns:
        CSV-formatted string.
    """
    records, _ = await query_audit_trail(
        db,
        start_date=start_date,
        end_date=end_date,
        event_type=event_type,
        symbol=symbol,
        limit=100000,  # Large limit for export
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "ID", "Timestamp", "Event Type", "Symbol", "Account ID",
        "Actor", "Decision Data", "Metadata",
    ])

    for r in records:
        writer.writerow([
            r.id,
            r.timestamp.isoformat() if r.timestamp else "",
            r.event_type,
            r.symbol or "",
            r.account_id or "",
            r.actor,
            str(r.decision_data),
            str(r.metadata_) if r.metadata_ else "",
        ])

    return output.getvalue()
