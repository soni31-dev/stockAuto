"""StockSelectionLog ORM model for stock selection result storage."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Date, DateTime, Integer, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base

if TYPE_CHECKING:
    from backend.core.stock_selector import ATRVolatilityResult, LiquidityResult, MarketCapResult, RSResult


class StockSelectionLog(Base):
    __tablename__ = "stock_selection_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    selection_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    rs_value: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    rs_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rs_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    liquidity_turnover_cr: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    liquidity_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    atr_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    atr_volatility_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    market_cap_cr: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    market_cap_category: Mapped[str | None] = mapped_column(String(20), nullable=True)
    market_cap_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_excluded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    exclusion_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)
    calculated_at = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


def log_rs_results(session, results: list[RSResult], selection_date: date) -> None:
    """Batch-insert StockSelectionLog records for RS results."""
    for result in results:
        record = StockSelectionLog(
            symbol=result.symbol,
            selection_date=selection_date,
            rs_value=result.rs_value,
            rs_score=result.rs_score,
            rs_rank=result.rs_rank,
            is_excluded=result.is_excluded,
            exclusion_reason=result.exclusion_reason,
        )
        session.add(record)


def log_liquidity_results(
    session, results: list[LiquidityResult], selection_date: date
) -> None:
    """Log liquidity results, updating existing rows or inserting new ones.

    Updates existing stock_selection_log rows (matched by symbol + selection_date)
    with liquidity data if RS data was already logged. Inserts new rows otherwise.
    """
    # Batch-fetch existing rows for this selection_date to avoid N+1 queries
    symbols = [r.symbol for r in results]
    existing_rows = (
        session.query(StockSelectionLog)
        .filter(
            StockSelectionLog.selection_date == selection_date,
            StockSelectionLog.symbol.in_(symbols),
        )
        .all()
    ) if symbols else []
    existing_map: dict[str, StockSelectionLog] = {
        row.symbol: row for row in existing_rows
    }

    for result in results:
        existing = existing_map.get(result.symbol)
        if existing:
            existing.liquidity_turnover_cr = result.avg_daily_turnover_cr
            existing.liquidity_score = result.liquidity_score
            existing.is_excluded = existing.is_excluded or result.is_excluded
            if result.exclusion_reason:
                existing.exclusion_reason = (existing.exclusion_reason + ", " + result.exclusion_reason) if existing.exclusion_reason else result.exclusion_reason
        else:
            record = StockSelectionLog(
                symbol=result.symbol,
                selection_date=selection_date,
                liquidity_turnover_cr=result.avg_daily_turnover_cr,
                liquidity_score=result.liquidity_score,
                is_excluded=result.is_excluded,
                exclusion_reason=result.exclusion_reason,
            )
            session.add(record)


def log_atr_volatility_results(
    session, results: list[ATRVolatilityResult], selection_date: date
) -> None:
    """Log ATR volatility results, updating existing rows or inserting new ones.

    Updates existing stock_selection_log rows (matched by symbol + selection_date)
    with ATR volatility data if RS/liquidity data was already logged. Inserts new rows otherwise.
    """
    symbols = [r.symbol for r in results]
    existing_rows = (
        session.query(StockSelectionLog)
        .filter(
            StockSelectionLog.selection_date == selection_date,
            StockSelectionLog.symbol.in_(symbols),
        )
        .all()
    ) if symbols else []
    existing_map: dict[str, StockSelectionLog] = {
        row.symbol: row for row in existing_rows
    }

    for result in results:
        existing = existing_map.get(result.symbol)
        if existing:
            existing.atr_pct = result.atr_pct
            existing.atr_volatility_score = result.atr_volatility_score
            existing.is_excluded = existing.is_excluded or result.is_excluded
            if result.exclusion_reason:
                existing.exclusion_reason = (existing.exclusion_reason + ", " + result.exclusion_reason) if existing.exclusion_reason else result.exclusion_reason
        else:
            record = StockSelectionLog(
                symbol=result.symbol,
                selection_date=selection_date,
                atr_pct=result.atr_pct,
                atr_volatility_score=result.atr_volatility_score,
                is_excluded=result.is_excluded,
                exclusion_reason=result.exclusion_reason,
            )
            session.add(record)


def log_market_cap_results(
    session, results: list[MarketCapResult], selection_date: date
) -> None:
    """Log market cap results, updating existing rows or inserting new ones.

    Updates existing stock_selection_log rows (matched by symbol + selection_date)
    with market cap data if RS/liquidity/ATR data was already logged. Inserts new rows otherwise.
    """
    symbols = [r.symbol for r in results]
    existing_rows = (
        session.query(StockSelectionLog)
        .filter(
            StockSelectionLog.selection_date == selection_date,
            StockSelectionLog.symbol.in_(symbols),
        )
        .all()
    ) if symbols else []
    existing_map: dict[str, StockSelectionLog] = {
        row.symbol: row for row in existing_rows
    }

    for result in results:
        existing = existing_map.get(result.symbol)
        if existing:
            existing.market_cap_cr = result.market_cap_cr
            existing.market_cap_category = result.market_cap_category
            existing.market_cap_score = result.market_cap_score
            existing.is_excluded = existing.is_excluded or result.is_excluded
            if result.exclusion_reason:
                existing.exclusion_reason = (existing.exclusion_reason + ", " + result.exclusion_reason) if existing.exclusion_reason else result.exclusion_reason
        else:
            record = StockSelectionLog(
                symbol=result.symbol,
                selection_date=selection_date,
                market_cap_cr=result.market_cap_cr,
                market_cap_category=result.market_cap_category,
                market_cap_score=result.market_cap_score,
                is_excluded=result.is_excluded,
                exclusion_reason=result.exclusion_reason,
            )
            session.add(record)
