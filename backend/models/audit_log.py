"""AuditLog ORM model for trading decision audit trail."""

from sqlalchemy import Boolean, DateTime, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    event_description: Mapped[str] = mapped_column(Text, nullable=False)
    decision_reasoning: Mapped[str | None] = mapped_column(Text, default=None)
    pattern_detected: Mapped[str | None] = mapped_column(String(100), default=None)
    confidence_score: Mapped[int | None] = mapped_column(Integer, default=None)
    all_dimension_scores: Mapped[dict | None] = mapped_column(JSONB, default=None)
    trade_executed: Mapped[bool] = mapped_column(Boolean, default=False)
    symbol: Mapped[str | None] = mapped_column(String(50), index=True, default=None)
    timeframe: Mapped[str | None] = mapped_column(String(10), default=None)
    logged_at = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    def __init__(self, **kwargs):
        kwargs.setdefault("trade_executed", False)
        super().__init__(**kwargs)
