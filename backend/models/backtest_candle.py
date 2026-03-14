"""BacktestCandle ORM model for cached historical OHLCV data.

Story 15.1: Historical Data Loader with Candle Reconstruction
"""

from sqlalchemy import BigInteger, DateTime, Double, String, func
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base


class BacktestCandle(Base):
    __tablename__ = "backtest_candles"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    timeframe: Mapped[str] = mapped_column(String(5), nullable=False, default="5M")
    timestamp = mapped_column(DateTime(timezone=True), nullable=False)
    open: Mapped[float] = mapped_column(Double, nullable=False)
    high: Mapped[float] = mapped_column(Double, nullable=False)
    low: Mapped[float] = mapped_column(Double, nullable=False)
    close: Mapped[float] = mapped_column(Double, nullable=False)
    volume: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    fetched_at = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
