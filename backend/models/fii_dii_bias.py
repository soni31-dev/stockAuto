"""FIIDIIBiasLog ORM model for FII/DII bias classification storage.

Story 8.2: FII/DII Bias Classification (Consecutive Days Analysis).
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Date, DateTime, Integer, Numeric, String, func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base

if TYPE_CHECKING:
    from backend.core.fii_dii_bias import FIIDIIBiasResult


class FIIDIIBiasLog(Base):
    __tablename__ = "fii_dii_bias_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bias_date: Mapped[date] = mapped_column(Date, nullable=False, unique=True, index=True)
    fii_bias: Mapped[str] = mapped_column(String(20), nullable=False)
    dii_bias: Mapped[str] = mapped_column(String(20), nullable=False)
    combined_bias: Mapped[str] = mapped_column(String(20), nullable=False)
    effective_bias: Mapped[str] = mapped_column(String(20), nullable=False)
    fii_consecutive_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fii_cumulative_net_cr = mapped_column(Numeric(14, 2), nullable=True)
    dii_consecutive_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    dii_cumulative_net_cr = mapped_column(Numeric(14, 2), nullable=True)
    is_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    error_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)
    logged_at = mapped_column(DateTime(timezone=True), server_default=func.now())


def save_bias_result(session, result: FIIDIIBiasResult) -> None:
    """Save FII/DII bias result idempotently using PostgreSQL upsert.

    On conflict with an existing bias_date row, all columns are updated.
    """
    values = {
        "bias_date": result.bias_date,
        "fii_bias": str(result.fii_bias.value),
        "dii_bias": str(result.dii_bias.value),
        "combined_bias": str(result.combined_bias.value),
        "effective_bias": str(result.effective_bias.value),
        "fii_consecutive_days": result.fii_consecutive_days,
        "fii_cumulative_net_cr": result.fii_cumulative_net_cr,
        "dii_consecutive_days": result.dii_consecutive_days,
        "dii_cumulative_net_cr": result.dii_cumulative_net_cr,
        "is_confirmed": result.is_confirmed,
        "error_reason": result.error_reason,
    }
    update_cols = {
        "fii_bias": values["fii_bias"],
        "dii_bias": values["dii_bias"],
        "combined_bias": values["combined_bias"],
        "effective_bias": values["effective_bias"],
        "fii_consecutive_days": values["fii_consecutive_days"],
        "fii_cumulative_net_cr": values["fii_cumulative_net_cr"],
        "dii_consecutive_days": values["dii_consecutive_days"],
        "dii_cumulative_net_cr": values["dii_cumulative_net_cr"],
        "is_confirmed": values["is_confirmed"],
        "error_reason": values["error_reason"],
        "logged_at": func.now(),
    }
    stmt = (
        pg_insert(FIIDIIBiasLog)
        .values(**values)
        .on_conflict_do_update(
            index_elements=["bias_date"],
            set_=update_cols,
        )
    )
    session.execute(stmt)
