"""Emergency Kill Switch state management.

Story 4.8: Per-account and global kill switches for halting new trades.
Kill switch does NOT close positions — open positions remain with active stop-losses.
"""

import logging
import threading
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class KillSwitchResult:
    """Immutable result of a kill switch operation."""

    account_id: str = ""
    action: str = ""
    scope: str = ""
    success: bool = True
    message: str = ""
    stopped_accounts: tuple[str, ...] = ()


class KillSwitchManager:
    """Thread-safe in-memory kill switch state manager.

    Manages a set of individually stopped account IDs and a global stop flag.
    State is intentionally volatile — a restart clears the kill switch.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._stopped_accounts: set[str] = set()
        self._global_stop: bool = False

    def stop_account(self, account_id: str) -> KillSwitchResult:
        """Stop trading for a specific account."""
        with self._lock:
            self._stopped_accounts.add(account_id)
            stopped = tuple(sorted(self._stopped_accounts))
        return KillSwitchResult(
            account_id=account_id,
            action="stop",
            scope="account",
            success=True,
            message=f"Account {account_id} stopped",
            stopped_accounts=stopped,
        )

    def stop_all(self) -> KillSwitchResult:
        """Stop trading for ALL accounts (global kill switch)."""
        with self._lock:
            self._global_stop = True
            stopped = tuple(sorted(self._stopped_accounts))
        return KillSwitchResult(
            account_id="ALL",
            action="stop",
            scope="global",
            success=True,
            message="All accounts stopped",
            stopped_accounts=stopped,
        )

    def resume_account(self, account_id: str) -> KillSwitchResult:
        """Resume trading for a specific account."""
        with self._lock:
            self._stopped_accounts.discard(account_id)
            stopped = tuple(sorted(self._stopped_accounts))
        return KillSwitchResult(
            account_id=account_id,
            action="resume",
            scope="account",
            success=True,
            message=f"Account {account_id} resumed",
            stopped_accounts=stopped,
        )

    def resume_all(self) -> KillSwitchResult:
        """Resume trading for ALL accounts (clear global stop and individual stops)."""
        with self._lock:
            self._global_stop = False
            self._stopped_accounts.clear()
        return KillSwitchResult(
            account_id="ALL",
            action="resume",
            scope="global",
            success=True,
            message="All accounts resumed",
        )

    def is_account_stopped(self, account_id: str) -> bool:
        """Check if an account is stopped (individually or via global stop)."""
        with self._lock:
            return self._global_stop or account_id in self._stopped_accounts

    def get_status(self) -> dict:
        """Return current kill switch state for status endpoint."""
        with self._lock:
            return {
                "global_stop": self._global_stop,
                "stopped_accounts": sorted(self._stopped_accounts),
            }


# Singleton instance
_kill_switch_instance: KillSwitchManager | None = None


def get_kill_switch_manager() -> KillSwitchManager:
    """Get or create the singleton KillSwitchManager instance."""
    global _kill_switch_instance
    if _kill_switch_instance is None:
        _kill_switch_instance = KillSwitchManager()
    return _kill_switch_instance


async def audit_kill_switch_event(result: KillSwitchResult) -> None:
    """Log a kill switch event to the audit trail.

    Never crashes — audit failure is logged as a warning.
    """
    try:
        from backend.utils.audit import audit_trade_decision

        event_type = (
            "KILL_SWITCH_ACTIVATED" if result.action == "stop"
            else "KILL_SWITCH_RESUMED"
        )
        description = (
            f"Kill switch {result.action} for "
            f"{'ALL accounts' if result.scope == 'global' else f'account {result.account_id}'}"
        )
        await audit_trade_decision(
            event_type=event_type,
            event_description=description,
            decision_reasoning=f"scope={result.scope}, stopped_accounts={result.stopped_accounts}",
            account_id=result.account_id,
        )
    except Exception as e:
        logger.warning("Failed to audit kill switch event: %s", e)


def _get_notification_manager():
    """Lazy import and create notification manager to avoid circular imports."""
    from backend.core.config import get_settings
    from backend.services.notification import NotificationManager, TelegramAlerter

    settings = get_settings()
    telegram = TelegramAlerter(
        bot_token=settings.telegram_bot_token,
        chat_id=settings.telegram_chat_id,
    )
    return NotificationManager(telegram=telegram)


async def notify_kill_switch_event(result: KillSwitchResult) -> None:
    """Send kill switch notification via Telegram/Discord.

    Never crashes — notification failure is logged as a warning.
    """
    try:
        nm = _get_notification_manager()
        target = "ALL accounts" if result.scope == "global" else result.account_id
        if result.action == "stop":
            message = (
                f"KILL SWITCH ACTIVATED for {target}. "
                f"Open positions remain with active stop-losses."
            )
        else:
            message = f"Trading RESUMED for {target}."
        await nm.send_alert(message)
    except Exception as e:
        logger.warning("Failed to send kill switch notification: %s", e)
