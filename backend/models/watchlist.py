"""DailyWatchlist ORM model for daily watchlist storage."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Date, DateTime, Integer, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base

if TYPE_CHECKING:
    from backend.core.stock_selector import WatchlistEntry


class DailyWatchlist(Base):
    __tablename__ = "daily_watchlist"
    __table_args__ = (
        UniqueConstraint("selection_date", "symbol", name="uq_daily_watchlist_date_symbol"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    selection_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    symbol: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    rs_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    liquidity_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    atr_volatility_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    market_cap_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    market_cap_category: Mapped[str | None] = mapped_column(String(20), nullable=True)
    confidence_threshold_adjustment: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    position_size_pct: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    composite_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rank: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


def save_daily_watchlist(
    session, entries: list[WatchlistEntry], selection_date: date
) -> None:
    """Save daily watchlist entries idempotently using PostgreSQL upsert.

    On conflict with an existing (selection_date, symbol) row, all scoring
    and ranking columns are updated to the latest values. Safe to call
    multiple times for the same date without raising IntegrityError.
    """
    for entry in entries:
        values = {
            "selection_date": selection_date,
            "symbol": entry.symbol,
            "rs_score": entry.rs_score,
            "liquidity_score": entry.liquidity_score,
            "atr_volatility_score": entry.atr_volatility_score,
            "market_cap_score": entry.market_cap_score,
            "market_cap_category": entry.market_cap_category,
            "confidence_threshold_adjustment": entry.confidence_threshold_adjustment,
            "position_size_pct": entry.position_size_pct,
            "composite_score": entry.composite_score,
            "rank": entry.rank,
        }
        update_cols = {
            "rs_score": values["rs_score"],
            "liquidity_score": values["liquidity_score"],
            "atr_volatility_score": values["atr_volatility_score"],
            "market_cap_score": values["market_cap_score"],
            "market_cap_category": values["market_cap_category"],
            "confidence_threshold_adjustment": values["confidence_threshold_adjustment"],
            "position_size_pct": values["position_size_pct"],
            "composite_score": values["composite_score"],
            "rank": values["rank"],
            "is_active": True,
        }
        stmt = (
            pg_insert(DailyWatchlist)
            .values(**values)
            .on_conflict_do_update(
                index_elements=["selection_date", "symbol"],
                set_=update_cols,
            )
        )
        session.execute(stmt)
