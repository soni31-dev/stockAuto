"""PaperPosition ORM model for simulated trading positions.

Story 17.1: Paper Trading Mode with Realistic Fills and Slippage
"""

from sqlalchemy import Numeric, BigInteger, Boolean, DateTime, Double, Integer, String, event, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.core.charges import record_closed_trade_costs
from backend.models.base import Base


class PaperPosition(Base):
    __tablename__ = "paper_positions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(Integer, nullable=False, default=1, index=True)
    # The account whose FYERS session produced the signal (accounts.id). The
    # integer account_id above is legacy and always 1.
    owner_account_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), nullable=True, index=True
    )
    symbol: Mapped[str] = mapped_column(String(50), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(5), nullable=False)
    direction: Mapped[str] = mapped_column(String(5), nullable=False, default="LONG")
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    entry_price: Mapped[float] = mapped_column(Double, nullable=False)
    current_price: Mapped[float | None] = mapped_column(Double, nullable=True)
    stop_loss: Mapped[float | None] = mapped_column(Double, nullable=True)
    target_price: Mapped[float | None] = mapped_column(Double, nullable=True)
    confidence_score: Mapped[float | None] = mapped_column(Double, nullable=True)
    pattern_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="OPEN")
    entry_time = mapped_column(DateTime(timezone=True), server_default=func.now())
    exit_time = mapped_column(DateTime(timezone=True), nullable=True)
    exit_price: Mapped[float | None] = mapped_column(Double, nullable=True)
    exit_reason: Mapped[str | None] = mapped_column(String(50), nullable=True)
    pnl: Mapped[float | None] = mapped_column(Double, nullable=True)
    pnl_percent: Mapped[float | None] = mapped_column(Double, nullable=True)
    # Set when the trade closes (see record_closed_trade_costs). pnl is gross.
    charges: Mapped[float | None] = mapped_column(Double, nullable=True)
    net_pnl: Mapped[float | None] = mapped_column(Double, nullable=True)
    # The exit settings when this was opened (core/exit_decision.py).
    target_r: Mapped[float] = mapped_column(Numeric(6, 2), default=2, server_default="2")
    trailing_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # 1R per share, fixed at entry (older rows: from the target).
    initial_sl_distance: Mapped[float | None] = mapped_column(Numeric(12, 4), nullable=True)
    # The "partial exit at 1R" setting when this was opened.
    partial_exit_1r: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    # The half sold at 1R (a row of its own) as [[price, quantity]].
    earlier_exits: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    slippage_applied: Mapped[float] = mapped_column(Double, default=0)
    fill_latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    metadata_ = mapped_column("metadata", JSONB, nullable=True)
    created_at = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


@event.listens_for(PaperPosition, "before_insert")
@event.listens_for(PaperPosition, "before_update")
def _record_costs(_mapper, _connection, position):
    record_closed_trade_costs(position)
