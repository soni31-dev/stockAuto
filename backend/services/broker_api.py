"""
Abstract broker API interface.
Provides a common interface for FYERS (primary) and Zerodha (failover) brokers.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Optional


class BrokerName(str, Enum):
    FYERS = "FYERS"
    ZERODHA = "ZERODHA"


@dataclass
class AuthResult:
    """Result of a broker authentication attempt."""
    success: bool
    access_token: Optional[str] = None
    broker: Optional[BrokerName] = None
    error_message: Optional[str] = None
    auth_url: Optional[str] = None
    attempts: int = 0


class BrokerAPI(ABC):
    """Abstract base class for broker API implementations."""

    @property
    @abstractmethod
    def broker_name(self) -> BrokerName:
        """Return the broker identifier."""
        ...

    @abstractmethod
    async def authenticate(self) -> AuthResult:
        """
        Authenticate with the broker API.

        Returns:
            AuthResult with success status and access token

        Raises:
            AuthenticationError: After all retry attempts exhausted
        """
        ...

    @abstractmethod
    def get_access_token(self) -> Optional[str]:
        """Return current valid access token, or None if not authenticated."""
        ...

    @abstractmethod
    def is_authenticated(self) -> bool:
        """Check if broker session is currently authenticated and token is valid."""
        ...

    @abstractmethod
    async def validate_token(self) -> bool:
        """Validate the current access token with the broker API."""
        ...


class AuthenticationError(Exception):
    """Raised when broker authentication fails after all retries."""

    def __init__(self, broker: BrokerName, message: str, attempts: int = 0):
        self.broker = broker
        self.attempts = attempts
        super().__init__(f"[{broker.value}] Authentication failed after {attempts} attempts: {message}")


@dataclass(frozen=True)
class OrderResponse:
    """Result of a broker order placement."""

    order_id: str = ""
    status: str = ""
    message: str = ""
    success: bool = False
    # The broker may or may not have the order (timeout, dropped connection).
    # Never treat this as a rejection, and never just send it again.
    unknown: bool = False


class BrowserAuthRequired(Exception):
    """Raised when broker requires browser-based OAuth (not a transient error, should NOT be retried)."""

    def __init__(self, broker: BrokerName, auth_url: str):
        self.broker = broker
        self.auth_url = auth_url
        super().__init__(f"[{broker.value}] Browser authentication required. Visit: {auth_url}")
