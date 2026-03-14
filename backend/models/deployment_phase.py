"""DeploymentPhase ORM model for gradual capital deployment tracking.

Story 17.3: Gradual Capital Deployment (20%->40%->70%->100%)
"""

from sqlalchemy import Boolean, Date, DateTime, Double, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base


class DeploymentPhase(Base):
    __tablename__ = "deployment_phases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    current_phase: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    capital_pct: Mapped[float] = mapped_column(Double, nullable=False, default=20.0)
    max_positions: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    phase_start_date = mapped_column(Date, nullable=False, server_default=func.current_date())
    phase_pnl: Mapped[float] = mapped_column(Double, nullable=False, default=0.0)
    is_profitable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    approved_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    approved_at = mapped_column(DateTime(timezone=True), nullable=True)
    auto_revert: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
