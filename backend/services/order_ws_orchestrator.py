"""Per-account order WebSocket orchestrator.

Manages N instances of OrderWebSocketManager (one per authenticated account).
Market data and depth WebSockets remain shared; only order WS is per-account.
"""

import asyncio
import logging
from typing import Optional

from backend.services.order_websocket_manager import OrderWebSocketManager

logger = logging.getLogger(__name__)


class OrderWebSocketOrchestrator:
    """Manages per-account order WebSocket connections.

    Each authenticated account gets its own OrderWebSocketManager instance.
    One account's failure never affects other accounts' connections.
    """

    def __init__(self):
        self._managers: dict[str, OrderWebSocketManager] = {}

    @property
    def active_account_ids(self) -> list[str]:
        """Return list of account IDs with active managers."""
        return list(self._managers.keys())

    async def start_account(
        self, account_id: str, access_token: str, symbols: list[str]
    ) -> None:
        """Start order WebSocket for a single account.

        If account already has a running manager, the old manager is stopped
        only after the new one starts successfully (prevents leaving account
        with no manager on start failure).
        """
        manager = OrderWebSocketManager(
            access_token=access_token, symbols=symbols
        )
        await manager.start()

        # New manager started successfully — now stop old one if it exists
        old_manager = self._managers.get(account_id)
        if old_manager:
            logger.info(
                "Stopping previous order WS for account %s",
                account_id,
            )
            await old_manager.stop()

        self._managers[account_id] = manager
        logger.info("Order WS started for account %s", account_id)

    async def stop_account(self, account_id: str) -> None:
        """Stop order WebSocket for a single account."""
        manager = self._managers.pop(account_id, None)
        if manager:
            await manager.stop()
            logger.info("Order WS stopped for account %s", account_id)

    async def start_all_authenticated(
        self,
        account_auth_manager,
        symbols: list[str],
    ) -> list[str]:
        """Start order WS for all authenticated accounts.

        Iterates accounts from AccountAuthManager, gets tokens, starts WS.
        Skips accounts without valid access tokens.
        One account's start failure does NOT block others.

        Returns list of account IDs that were successfully started.
        """
        started: list[str] = []
        account_ids = account_auth_manager.authenticated_account_ids
        for account_id in account_ids:
            access_token = account_auth_manager.get_access_token(account_id)
            if not access_token:
                logger.warning(
                    "Skipping order WS for account %s — no access token",
                    account_id,
                )
                continue
            try:
                await self.start_account(account_id, access_token, symbols)
                started.append(account_id)
            except Exception as e:
                logger.error(
                    "Failed to start order WS for account %s: %s",
                    account_id,
                    e,
                )
        logger.info(
            "Started order WS for %d/%d accounts",
            len(started),
            len(account_ids),
        )
        return started

    def get_health(self, account_id: str) -> Optional[dict]:
        """Get health status for a specific account's order WS."""
        manager = self._managers.get(account_id)
        if manager is None:
            return None
        return manager.get_health()

    def get_all_health(self) -> dict[str, dict]:
        """Get health status for all active account order WS connections."""
        return {
            account_id: manager.get_health()
            for account_id, manager in self._managers.items()
        }

    def get_order_queue(
        self, account_id: str
    ) -> Optional[asyncio.Queue]:
        """Get order queue for a specific account. Returns None if not active."""
        manager = self._managers.get(account_id)
        if manager is None:
            return None
        return manager.order_queue

    async def stop_all(self) -> None:
        """Stop all active order WebSocket connections.

        Error isolation: one account's stop failure does not prevent
        stopping remaining accounts.
        """
        account_ids = list(self._managers.keys())
        for account_id in account_ids:
            try:
                await self.stop_account(account_id)
            except Exception as e:
                logger.error(
                    "Error stopping order WS for account %s: %s",
                    account_id,
                    e,
                )
                # Remove from managers even if stop() failed
                self._managers.pop(account_id, None)
        logger.info("All order WebSocket connections stopped")


# Singleton instance
_order_ws_orchestrator: Optional[OrderWebSocketOrchestrator] = None


def get_order_ws_orchestrator() -> OrderWebSocketOrchestrator:
    """Get or create the singleton OrderWebSocketOrchestrator instance."""
    global _order_ws_orchestrator
    if _order_ws_orchestrator is None:
        _order_ws_orchestrator = OrderWebSocketOrchestrator()
    return _order_ws_orchestrator
