"""MarketRegimeLog ORM model for regime classification storage."""

from decimal import Decimal

from sqlalchemy import DateTime, Integer, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base


class MarketRegimeLog(Base):
    __tablename__ = "market_regime_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    regime: Mapped[str] = mapped_column(String(20), nullable=False)
    adx_value: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    vwap_consistency_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    atr_value: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    atr_avg: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    logged_at = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
