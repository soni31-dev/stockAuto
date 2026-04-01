"""Account ORM model for multi-account FYERS broker management."""

from decimal import Decimal

from sqlalchemy import Boolean, DateTime, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    account_name: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False
    )
    broker: Mapped[str] = mapped_column(
        String(50), nullable=False, default="fyers", server_default="fyers"
    )
    fyers_app_id: Mapped[str] = mapped_column(Text, nullable=False, default="")
    api_key_encrypted: Mapped[str] = mapped_column(Text, nullable=False, default="")
    api_secret_encrypted: Mapped[str] = mapped_column(
        Text, nullable=False, default=""
    )
    refresh_token_encrypted: Mapped[str] = mapped_column(
        Text, nullable=False, default=""
    )
    fyers_id: Mapped[str] = mapped_column(
        String(20), nullable=False, default=""
    )
    totp_secret_encrypted: Mapped[str] = mapped_column(
        Text, nullable=False, default=""
    )
    pin_encrypted: Mapped[str] = mapped_column(
        Text, nullable=False, default=""
    )
    capital_amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    auth_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="disconnected"
    )
    created_at = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    def __init__(self, **kwargs):
        kwargs.setdefault("broker", "fyers")
        kwargs.setdefault("fyers_app_id", "")
        kwargs.setdefault("api_key_encrypted", "")
        kwargs.setdefault("api_secret_encrypted", "")
        kwargs.setdefault("refresh_token_encrypted", "")
        kwargs.setdefault("fyers_id", "")
        kwargs.setdefault("totp_secret_encrypted", "")
        kwargs.setdefault("pin_encrypted", "")
        kwargs.setdefault("capital_amount", Decimal("0"))
        kwargs.setdefault("is_active", False)
        kwargs.setdefault("auth_status", "disconnected")
        super().__init__(**kwargs)
