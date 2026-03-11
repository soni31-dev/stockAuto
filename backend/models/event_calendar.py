"""EventCalendar ORM model for market event storage and management."""

from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, Integer, Numeric, String, Text, Time, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base


class EventCalendar(Base):
    __tablename__ = "event_calendar"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    event_type: Mapped[str] = mapped_column(String(30), nullable=False)
    event_date = mapped_column(Date, nullable=False)
    event_time = mapped_column(Time(timezone=False), nullable=True)
    symbol: Mapped[str | None] = mapped_column(String(20), nullable=True)
    risk_level: Mapped[str] = mapped_column(
        String(10), nullable=False, default="MEDIUM", server_default="MEDIUM"
    )
    confidence_adjustment: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    position_size_multiplier = mapped_column(
        Numeric(3, 2), nullable=False, default=Decimal("1.0"), server_default="1.0"
    )
    trading_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_recurring: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    recurrence_pattern: Mapped[str | None] = mapped_column(
        String(50), nullable=True
    )
    is_deleted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    created_at = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    def __init__(self, **kwargs):
        kwargs.setdefault("risk_level", "MEDIUM")
        kwargs.setdefault("confidence_adjustment", 0)
        kwargs.setdefault("position_size_multiplier", Decimal("1.0"))
        kwargs.setdefault("trading_enabled", True)
        kwargs.setdefault("is_recurring", False)
        kwargs.setdefault("is_deleted", False)
        super().__init__(**kwargs)
