"""
Application configuration using Pydantic Settings.
Loads from config/.env file with type-safe validation.
"""

import logging
import os
import secrets
from decimal import Decimal
from functools import lru_cache
from typing import Optional
from urllib.parse import quote_plus

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    """Type-safe application settings with environment validation."""

    # FYERS API
    fyers_app_id: str = ""
    fyers_secret_key: str = ""
    fyers_redirect_url: str = "http://localhost:8000/api/auth/fyers/callback"

    # Zerodha (Failover) - Story 1.3
    zerodha_api_key: str = ""
    zerodha_api_secret: str = ""
    zerodha_redirect_url: str = "http://localhost:8000/api/auth/zerodha/callback"

    # Database
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "stock_automation"
    db_user: str = "trading_user"
    db_password: str = ""

    # Encryption
    fernet_key: str = ""

    # Environment
    environment: str = "development"

    # Telegram (Story 1.8)
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    # Discord (Optional, Story 1.8)
    discord_webhook_url: Optional[str] = None

    # JWT (Story 1.10)
    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    jwt_expiration_hours: int = 24

    # Admin Credentials (Story 1.10)
    admin_username: str = "admin"
    admin_password_hash: str = ""

    # Trading costs: FYERS equity intraday. Fractions, not percentages
    # (0.0003 = 0.03%). Used for net P&L.
    charge_brokerage_flat: Decimal = Field(default=Decimal("20"), ge=0)   # Rs/order, or
    charge_brokerage_pct: Decimal = Field(default=Decimal("0.0003"), ge=0)  # if lower
    charge_stt_sell_pct: Decimal = Field(default=Decimal("0.00025"), ge=0)
    charge_exchange_txn_pct: Decimal = Field(default=Decimal("0.0000297"), ge=0)
    charge_sebi_pct: Decimal = Field(default=Decimal("0.000001"), ge=0)   # Rs 10/crore
    charge_stamp_buy_pct: Decimal = Field(default=Decimal("0.00003"), ge=0)
    charge_gst_pct: Decimal = Field(default=Decimal("0.18"), ge=0)  # on brokerage + txn
    # Assumed paper-fill slippage per side; not a broker charge.
    paper_slippage_pct: Decimal = Field(default=Decimal("0.0005"), ge=0)

    # No live prices for this long with positions open: close them all.
    quote_outage_squareoff_seconds: int = Field(default=120, ge=20)
    # ...if at least this share of the watchlist has no price. Otherwise only
    # the stocks without a price are closed.
    quote_outage_feed_fraction: float = Field(default=0.5, gt=0, le=1)
    # An order FYERS never confirmed: how long to look for it before asking.
    order_reconcile_seconds: int = Field(default=60, ge=15)
    # After cancelling an order that something is to replace (a stop-loss
    # before a close): how long to wait for FYERS to show it ended.
    order_cancel_confirm_seconds: float = Field(default=10.0, ge=0, le=60)
    # An order the user resolved as "never arrived" may be replaced by a stop-loss
    # only this long after it was sent (FYERS' books lag by seconds, not minutes).
    never_arrived_wait_minutes: float = Field(default=5.0, ge=0, le=240)
    # Every order is noted here before it is sent (see services/orders.py).
    order_journal_file: str = "var/order_journal.txt"
    # The server's master switch for live trading. Off, no new live position
    # can be opened whatever the database or the dashboard says.
    allow_live_trading: bool = False

    # System
    max_workers: int = 6
    ops_limit: int = 8  # SEBI <10 OPS, use 8 for safety

    model_config = {
        # APP_ENV_FILE lets the test suite point this at config/.env.test.
        "env_file": os.getenv("APP_ENV_FILE", "config/.env"),
        "env_file_encoding": "utf-8",
        "case_sensitive": False,
    }

    @model_validator(mode="after")
    def validate_production_settings(self) -> "Settings":
        """Validate critical fields are set in production environment."""
        if self.environment == "production":
            missing = []
            if not self.db_password:
                missing.append("DB_PASSWORD")
            if not self.fernet_key:
                missing.append("FERNET_KEY")
            if not self.jwt_secret_key:
                missing.append("JWT_SECRET_KEY")
            if not self.admin_password_hash:
                missing.append("ADMIN_PASSWORD_HASH")
            if missing:
                raise ValueError(
                    f"Required settings missing for production: {', '.join(missing)}"
                )
        # Auto-generate JWT secret in non-production if empty
        if not self.jwt_secret_key:
            self.jwt_secret_key = secrets.token_hex(32)
            logger.warning(
                "JWT_SECRET_KEY was empty; auto-generated a random dev secret. "
                "Set JWT_SECRET_KEY explicitly in production."
            )
        return self

    @property
    def database_url(self) -> str:
        return f"postgresql+asyncpg://{self.db_user}:{quote_plus(self.db_password)}@{self.db_host}:{self.db_port}/{self.db_name}"

    @property
    def database_url_sync(self) -> str:
        return f"postgresql://{self.db_user}:{quote_plus(self.db_password)}@{self.db_host}:{self.db_port}/{self.db_name}"


@lru_cache
def get_settings() -> Settings:
    """Factory function for settings. Cached after first call."""
    return Settings()
