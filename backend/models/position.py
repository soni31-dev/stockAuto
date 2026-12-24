"""Position ORM model for tracking open positions with SL orders."""

from sqlalchemy import (
    Boolean, DateTime, ForeignKey, Integer, Numeric, SmallInteger, String, event, func)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.core.charges import record_closed_trade_costs
from backend.models.base import Base


class Position(Base):
    __tablename__ = "positions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    symbol: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    timeframe: Mapped[str] = mapped_column(String(10), nullable=False)
    direction: Mapped[str] = mapped_column(String(10), nullable=False)
    entry_price: Mapped[float] = mapped_column(Numeric(12, 4), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    sl_price: Mapped[float] = mapped_column(Numeric(12, 4), nullable=False)
    sl_order_id: Mapped[str | None] = mapped_column(String(100), default=None)
    # The stop-loss as FYERS last showed it (migration 060): 3 = SL-M, 4 = stop-limit.
    sl_order_type: Mapped[int | None] = mapped_column(SmallInteger, default=None)
    sl_limit_price: Mapped[float | None] = mapped_column(Numeric(12, 4), default=None)
    status: Mapped[str] = mapped_column(String(20), default="OPEN")
    opened_at = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    closed_at = mapped_column(DateTime(timezone=True), nullable=True)
    trailing_sl_active: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    peak_profit: Mapped[float] = mapped_column(
        Numeric(12, 4), default=0, server_default="0"
    )
    initial_sl_distance: Mapped[float | None] = mapped_column(
        Numeric(12, 4), nullable=True
    )
    exit_price: Mapped[float | None] = mapped_column(
        Numeric(12, 4), nullable=True
    )
    exit_reason: Mapped[str | None] = mapped_column(
        String(50), nullable=True
    )
    exit_time = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    pnl: Mapped[float | None] = mapped_column(
        Numeric(12, 4), nullable=True
    )
    # Set when the trade closes (see record_closed_trade_costs). pnl is gross.
    charges: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    net_pnl: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    # The exit settings when this was opened (core/exit_decision.py).
    target_r: Mapped[float] = mapped_column(Numeric(6, 2), default=2, server_default="2")
    trailing_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # The "partial exit at 1R" setting when this was opened.
    partial_exit_1r: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    # Every exit order as [[price, quantity], ...], for exact charges.
    exit_fills: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    partial_exit_qty: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    partial_exit_price: Mapped[float | None] = mapped_column(
        Numeric(12, 4), nullable=True
    )
    partial_exit_time = mapped_column(
        DateTime(timezone=True), nullable=True
    )


@event.listens_for(Position, "before_insert")
@event.listens_for(Position, "before_update")
def _record_costs(_mapper, _connection, position):
    record_closed_trade_costs(position)
