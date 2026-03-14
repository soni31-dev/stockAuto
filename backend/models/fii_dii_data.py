"""FIIDIIData ORM model for FII/DII institutional flow storage.

Story 8.1: NSE FII/DII Data Scraper.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import Date, DateTime, Integer, Numeric, String, func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base

if TYPE_CHECKING:
    from backend.services.fii_dii_scraper import FIIDIIResult


class FIIDIIData(Base):
    __tablename__ = "fii_dii_data"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    data_date: Mapped[date] = mapped_column(Date, nullable=False, unique=True, index=True)
    fii_buy_cr = mapped_column(Numeric(14, 2), nullable=True)
    fii_sell_cr = mapped_column(Numeric(14, 2), nullable=True)
    fii_net_cr = mapped_column(Numeric(14, 2), nullable=True)
    dii_buy_cr = mapped_column(Numeric(14, 2), nullable=True)
    dii_sell_cr = mapped_column(Numeric(14, 2), nullable=True)
    dii_net_cr = mapped_column(Numeric(14, 2), nullable=True)
    data_source: Mapped[str] = mapped_column(String(100), default="nse_api")
    fetched_at = mapped_column(DateTime(timezone=True), server_default=func.now())


def save_fii_dii_result(session, result: FIIDIIResult) -> None:
    """Save FII/DII result idempotently using PostgreSQL upsert.

    On conflict with an existing data_date row, all value columns
    are updated. Failed results (success=False) are NOT stored.
    """
    if not result.success:
        return

    values = {
        "data_date": result.data_date,
        "fii_buy_cr": result.fii_buy_cr,
        "fii_sell_cr": result.fii_sell_cr,
        "fii_net_cr": result.fii_net_cr,
        "dii_buy_cr": result.dii_buy_cr,
        "dii_sell_cr": result.dii_sell_cr,
        "dii_net_cr": result.dii_net_cr,
        "data_source": result.data_source,
    }
    update_cols = {
        "fii_buy_cr": result.fii_buy_cr,
        "fii_sell_cr": result.fii_sell_cr,
        "fii_net_cr": result.fii_net_cr,
        "dii_buy_cr": result.dii_buy_cr,
        "dii_sell_cr": result.dii_sell_cr,
        "dii_net_cr": result.dii_net_cr,
        "data_source": result.data_source,
        "fetched_at": func.now(),
    }
    stmt = (
        pg_insert(FIIDIIData)
        .values(**values)
        .on_conflict_do_update(
            index_elements=["data_date"],
            set_=update_cols,
        )
    )
    session.execute(stmt)
