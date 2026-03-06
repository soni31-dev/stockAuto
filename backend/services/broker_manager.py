"""
Broker failover orchestration manager.
Manages primary (FYERS) and failover (Zerodha) broker authentication
with automatic failover and alert generation.
"""

import logging
from datetime import datetime, timezone
from typing import Optional

from backend.services.broker_api import (
    AuthenticationError,
    AuthResult,
    BrokerAPI,
    BrokerName,
    BrowserAuthRequired,
)

logger = logging.getLogger(__name__)


class BrokerManager:
    """
    Orchestrates broker authentication with automatic failover.

    Tries primary broker first, then fails over to secondary on failure.
    Tracks which broker is active and generates alert payloads for failover events.
    """

    def __init__(self, primary: BrokerAPI, failover: BrokerAPI):
        self._primary = primary
        self._failover = failover
        self._active_broker: Optional[BrokerAPI] = None
        self._pending_alerts: list[dict] = []

    async def authenticate(self) -> AuthResult:
        """
        Authenticate with primary broker, failover to secondary on failure.

        Returns:
            AuthResult from whichever broker succeeds

        Raises:
            AuthenticationError: When both brokers fail
        """
        # Try primary broker
        try:
            result = await self._primary.authenticate()
            self._active_broker = self._primary
            logger.info(
                "Primary broker %s authenticated successfully",
                self._primary.broker_name.value,
            )
            return result
        except (AuthenticationError, BrowserAuthRequired) as primary_error:
            logger.warning(
                "Primary broker %s failed: %s. Attempting failover to %s...",
                self._primary.broker_name.value,
                str(primary_error),
                self._failover.broker_name.value,
            )

            # Try failover broker
            try:
                result = await self._failover.authenticate()
                self._active_broker = self._failover

                # Generate failover alert payload
                alert = {
                    "event": "broker_failover",
                    "from_broker": self._primary.broker_name.value,
                    "to_broker": self._failover.broker_name.value,
                    "primary_error": str(primary_error),
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
                self._pending_alerts.append(alert)

                logger.warning(
                    "Failover to %s successful. Primary error was: %s",
                    self._failover.broker_name.value,
                    str(primary_error),
                )
                return result
            except (AuthenticationError, BrowserAuthRequired) as failover_error:
                logger.error(
                    "All brokers failed. Primary: %s, Failover: %s",
                    str(primary_error),
                    str(failover_error),
                )
                raise AuthenticationError(
                    self._failover.broker_name,
                    f"All brokers failed. Primary ({self._primary.broker_name.value}): "
                    f"{primary_error}, Failover ({self._failover.broker_name.value}): "
                    f"{failover_error}",
                    attempts=6,
                )

    def get_active_broker(self) -> Optional[BrokerName]:
        """Return which broker is currently active (for Dashboard display)."""
        if self._active_broker:
            return self._active_broker.broker_name
        return None

    def get_access_token(self) -> Optional[str]:
        """Delegate to active broker's get_access_token."""
        if self._active_broker:
            return self._active_broker.get_access_token()
        return None

    def is_authenticated(self) -> bool:
        """Delegate to active broker's is_authenticated."""
        if self._active_broker:
            return self._active_broker.is_authenticated()
        return False

    async def validate_token(self) -> bool:
        """Delegate to active broker's validate_token."""
        if self._active_broker:
            return await self._active_broker.validate_token()
        return False

    def get_pending_alerts(self) -> list[dict]:
        """Return pending alert payloads (for Story 1.8 Telegram integration)."""
        return list(self._pending_alerts)

    def clear_pending_alerts(self) -> None:
        """Clear pending alerts after they've been sent."""
        self._pending_alerts.clear()
