"""Event calendar CRUD endpoints for market event management.

Story 5.1: Event Calendar Database and Management API
"""

import logging
from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.dependencies import get_current_user, get_db
from backend.models.event_calendar import EventCalendar
from backend.schemas.event_calendar import (
    EventCreate,
    EventListResponse,
    EventResponse,
    EventUpdate,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/events", tags=["events"])


def _event_to_response(event: EventCalendar) -> EventResponse:
    """Convert EventCalendar ORM instance to response schema."""
    return EventResponse(
        id=str(event.id),
        event_type=event.event_type,
        event_date=str(event.event_date) if event.event_date else "",
        event_time=str(event.event_time) if event.event_time else None,
        symbol=event.symbol,
        risk_level=event.risk_level,
        confidence_adjustment=event.confidence_adjustment,
        position_size_multiplier=event.position_size_multiplier,
        trading_enabled=event.trading_enabled,
        notes=event.notes,
        is_recurring=event.is_recurring,
        recurrence_pattern=event.recurrence_pattern,
        created_at=event.created_at.isoformat() if event.created_at else "",
        updated_at=event.updated_at.isoformat() if event.updated_at else "",
    )


@router.post("", response_model=EventResponse, status_code=201)
async def create_event(
    payload: EventCreate,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new market event."""
    event = EventCalendar(
        event_type=payload.event_type,
        event_date=payload.event_date,
        event_time=payload.event_time,
        symbol=payload.symbol,
        risk_level=payload.risk_level,
        confidence_adjustment=payload.confidence_adjustment,
        position_size_multiplier=payload.position_size_multiplier,
        trading_enabled=payload.trading_enabled,
        notes=payload.notes,
        is_recurring=payload.is_recurring,
        recurrence_pattern=payload.recurrence_pattern,
    )
    db.add(event)
    await db.commit()
    await db.refresh(event)

    logger.info("Event created: %s on %s (id=%s)", event.event_type, event.event_date, event.id)
    return _event_to_response(event)


@router.get("", response_model=EventListResponse)
async def list_events(
    event_type: Optional[str] = None,
    symbol: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all non-deleted events with optional filters."""
    query = select(EventCalendar).where(EventCalendar.is_deleted == False)  # noqa: E712

    if event_type is not None:
        query = query.where(EventCalendar.event_type == event_type)
    if symbol is not None:
        query = query.where(EventCalendar.symbol == symbol)
    if start_date is not None:
        query = query.where(EventCalendar.event_date >= start_date)
    if end_date is not None:
        query = query.where(EventCalendar.event_date <= end_date)

    query = query.order_by(EventCalendar.event_date.asc())

    result = await db.execute(query)
    events = result.scalars().all()

    return EventListResponse(
        events=[_event_to_response(e) for e in events],
        count=len(events),
    )


@router.get("/upcoming", response_model=EventListResponse)
async def list_upcoming_events(
    days: int = Query(default=30, ge=1),
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List non-deleted events within the next N days."""
    today = date.today()
    end = today + timedelta(days=days)

    query = (
        select(EventCalendar)
        .where(EventCalendar.is_deleted == False)  # noqa: E712
        .where(EventCalendar.event_date >= today)
        .where(EventCalendar.event_date <= end)
        .order_by(EventCalendar.event_date.asc())
    )

    result = await db.execute(query)
    events = result.scalars().all()

    return EventListResponse(
        events=[_event_to_response(e) for e in events],
        count=len(events),
    )


@router.get("/{event_id}", response_model=EventResponse)
async def get_event(
    event_id: str,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a single event by ID."""
    result = await db.execute(
        select(EventCalendar).where(
            EventCalendar.id == event_id,
            EventCalendar.is_deleted == False,  # noqa: E712
        )
    )
    event = result.scalar_one_or_none()
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")

    return _event_to_response(event)


@router.patch("/{event_id}", response_model=EventResponse)
async def update_event(
    event_id: str,
    payload: EventUpdate,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update event fields."""
    result = await db.execute(
        select(EventCalendar).where(
            EventCalendar.id == event_id,
            EventCalendar.is_deleted == False,  # noqa: E712
        )
    )
    event = result.scalar_one_or_none()
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")

    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(event, field, value)

    await db.commit()
    await db.refresh(event)

    logger.info("Event updated: %s (id=%s)", event.event_type, event.id)
    return _event_to_response(event)


@router.delete("/{event_id}", status_code=200)
async def delete_event(
    event_id: str,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Soft-delete an event by setting is_deleted=TRUE."""
    result = await db.execute(
        select(EventCalendar).where(
            EventCalendar.id == event_id,
            EventCalendar.is_deleted == False,  # noqa: E712
        )
    )
    event = result.scalar_one_or_none()
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")

    event.is_deleted = True
    await db.commit()

    logger.info("Event soft-deleted: %s (id=%s)", event.event_type, event.id)
    return {"detail": f"Event '{event.event_type}' on {event.event_date} deleted"}
