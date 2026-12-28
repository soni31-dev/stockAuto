"""Emergency Kill Switch state management.

Story 4.8: Per-account and global kill switches for halting new trades.
The kill switch stops NEW orders (entries) at once, for every account. It
never closes positions: what is open keeps its stop-loss, and closing it is
the user's decision. The stopped state is saved in system_config.
"""

import json
import logging
import threading
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import text

from backend.database import get_async_session
from backend.services.critical_alert import send_critical_alert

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
    """Thread-safe kill switch state: stopped accounts and a global stop.

    A kill switch blocks new entries only; open positions are still managed.
    system_config is the truth, shared by every worker process: ``save_switch``
    writes each change and every entry gate reads it back (``entries_stopped``).
    ``_unsaved`` holds stops made here that are not written yet, so reading the
    database can never lift one.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._stopped_accounts: set[str] = set()
        self._global_stop: bool = False
        self._unsaved: set[str] = set()     # account ids, or "ALL"

    def stop_account(self, account_id: str) -> KillSwitchResult:
        """Stop trading for a specific account."""
        with self._lock:
            self._stopped_accounts.add(account_id)
            self._unsaved.add(account_id)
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
        """Stop new entries for ALL accounts (global kill switch)."""
        with self._lock:
            self._global_stop = True
            self._unsaved.add("ALL")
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
            self._unsaved.discard(account_id)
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
            self._unsaved.clear()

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

    def saved(self, key: str) -> None:
        """This stop (an account id, or "ALL") is now in the database."""
        with self._lock:
            self._unsaved.discard(key)

    def restore_from_db(self, global_stop: bool, stopped_accounts: set) -> None:
        """Take the saved state, keeping any stop made here and not saved yet."""
        with self._lock:
            self._global_stop = global_stop or "ALL" in self._unsaved
            self._stopped_accounts = set(stopped_accounts) | (self._unsaved - {"ALL"})


# Singleton instance
_kill_switch_instance: KillSwitchManager | None = None


def get_kill_switch_manager() -> KillSwitchManager:
    """Get or create the singleton KillSwitchManager instance."""
    global _kill_switch_instance
    if _kill_switch_instance is None:
        _kill_switch_instance = KillSwitchManager()
    return _kill_switch_instance


GLOBAL_KEY = "kill_switch_global_stop"
ACCOUNTS_KEY = "kill_switch_stopped_accounts"
_READ = text("SELECT parameter_value FROM system_config WHERE parameter_name = :k FOR UPDATE")
_WRITE = text(
    "INSERT INTO system_config (parameter_name, parameter_value, data_type, category, "
    "default_value, is_editable) VALUES (:k, :v, :t, 'risk_management', :v, false) "
    "ON CONFLICT (parameter_name) DO UPDATE SET parameter_value = EXCLUDED.parameter_value")


async def save_switch(result: KillSwitchResult) -> bool:
    """Write ONE change to system_config: a worker never writes back its whole memory.

    False if it was not saved: it alerts, leaves the switch as set here, and the
    caller must report a failure.
    """
    stop = result.action == "stop"
    try:
        async with get_async_session() as session:
            if result.scope == "global":
                await session.execute(
                    _WRITE, {"k": GLOBAL_KEY, "v": "true" if stop else "false", "t": "bool"})
            if result.scope == "account" or not stop:   # resume-all clears every account
                ids = set()
                if result.scope == "account":
                    saved = (await session.execute(_READ, {"k": ACCOUNTS_KEY})).scalar()
                    ids = set(json.loads(saved or "[]"))
                    ids = ids | {result.account_id} if stop else ids - {result.account_id}
                await session.execute(
                    _WRITE, {"k": ACCOUNTS_KEY, "v": json.dumps(sorted(ids)), "t": "json"})
            await session.commit()
        get_kill_switch_manager().saved(result.account_id)
        return True
    except Exception as exc:
        await send_critical_alert(
            "kill-switch-not-saved",
            f"KILL SWITCH {result.action} ({result.account_id}) could NOT be saved: {exc}. "
            f"It does not reach other workers or survive a restart. Press it again.")
        return False


def require_saved(saved: bool) -> None:
    """A switch that wasn't saved is never acknowledged to whoever pressed it."""
    if not saved:
        raise HTTPException(
            status_code=503,
            detail="The switch could not be saved, so other processes and a restart "
                   "won't see it. Press it again.")


async def refresh_switches(session) -> None:
    """Bring this process up to date with the saved switches. Raises if unreadable."""
    rows = dict((await session.execute(text(
        "SELECT parameter_name, parameter_value FROM system_config "
        "WHERE parameter_name IN (:g, :a)"),
        {"g": GLOBAL_KEY, "a": ACCOUNTS_KEY})).all())
    get_kill_switch_manager().restore_from_db(
        global_stop=rows.get(GLOBAL_KEY, "false").lower() == "true",
        stopped_accounts=set(json.loads(rows.get(ACCOUNTS_KEY, "[]"))))


async def entries_stopped(account_id: str) -> bool:
    """May this account open nothing right now? Unreadable switches count as stopped."""
    try:
        async with get_async_session() as session:
            await refresh_switches(session)
    except Exception as exc:
        await send_critical_alert(
            "kill-switch-unreadable",
            f"The saved kill switches can't be read ({exc}), so no new entries are opened. "
            f"Open positions are still managed.")
        return True
    return get_kill_switch_manager().is_account_stopped(account_id)


async def load_switches() -> None:
    """At startup, so the dashboard shows them; every entry gate reads them again."""
    try:
        async with get_async_session() as session:
            await refresh_switches(session)
    except Exception as exc:
        logger.error("Saved kill switches not loaded: %s", exc)


async def audit_kill_switch_event(result: KillSwitchResult) -> bool:
    """Log a kill switch event to the audit trail. True if it was written.

    Never crashes, and never undoes the switch: it is already set in memory
    and in system_config before this runs. If the record can't be written, a
    critical alert says so.
    """
    is_global = result.scope == "global"
    description = (
        f"Kill switch {result.action} for "
        f"{'ALL accounts' if is_global else f'account {result.account_id}'}"
    )
    try:
        from backend.utils.audit import audit_trade_decision

        written = await audit_trade_decision(
            event_type=("KILL_SWITCH_ACTIVATED" if result.action == "stop"
                        else "KILL_SWITCH_RESUMED"),
            event_description=description,
            decision_reasoning=f"scope={result.scope}, stopped_accounts={result.stopped_accounts}",
            account_id=None if is_global else result.account_id,
            scope="ALL" if is_global else "ACCOUNT",
        )
    except Exception as e:
        logger.warning("Failed to audit kill switch event: %s", e)
        written = False
    if not written:
        try:
            from backend.services.critical_alert import send_critical_alert

            await send_critical_alert(
                "kill-switch-audit",
                f"{description}: the switch IS set, but its audit record could not be "
                f"written. Check the database.")
        except Exception as e:
            logger.error("Kill switch audit failed and the alert failed too: %s", e)
    return bool(written)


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
