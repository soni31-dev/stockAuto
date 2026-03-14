"""BacktestTrade ORM model for simulated trade storage.

Story 15.2: Frozen Logic Engine with Zero Lookahead Bias
"""

from sqlalchemy import BigInteger, DateTime, Double, Integer, String, func
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base


class BacktestTrade(Base):
    __tablename__ = "backtest_trades"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False, index=True)
    symbol: Mapped[str] = mapped_column(String(50), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(5), nullable=False)
    direction: Mapped[str] = mapped_column(String(5), nullable=False, default="LONG")
    pattern_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    entry_price: Mapped[float] = mapped_column(Double, nullable=False)
    exit_price: Mapped[float | None] = mapped_column(Double, nullable=True)
    stop_loss: Mapped[float | None] = mapped_column(Double, nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    confidence_score: Mapped[float | None] = mapped_column(Double, nullable=True)
    entry_time = mapped_column(DateTime(timezone=True), nullable=False)
    exit_time = mapped_column(DateTime(timezone=True), nullable=True)
    exit_reason: Mapped[str | None] = mapped_column(String(50), nullable=True)
    pnl: Mapped[float | None] = mapped_column(Double, nullable=True)
    pnl_percent: Mapped[float | None] = mapped_column(Double, nullable=True)
    metadata_ = mapped_column("metadata", JSON, nullable=True)
    created_at = mapped_column(DateTime(timezone=True), server_default=func.now())
