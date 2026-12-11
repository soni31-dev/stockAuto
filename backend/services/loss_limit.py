"""Enforce each account's daily loss limit.

Runs every 20 seconds in market hours. When today's net P&L (realized +
unrealized, after charges) reaches the limit, the account is stopped for the
day and all its positions in that mode are closed. The stop is stored per
date, so the next trading day starts clean.
"""

from __future__ import annotations

import logging
import time

from backend.core.trading_settings import LIVE, MODES
from backend.database import get_async_session
from backend.services.critical_alert import send_critical_alert
from backend.services.trading_account import (
    SettingsUnavailable, accounts_trading_today, load_settings, load_state,
    open_positions, record_halt,
)

logger = logging.getLogger(__name__)

REASON = "DAILY_LOSS_LIMIT"
MARK_MAX_AGE_SECONDS = 60

_marks: dict[str, tuple[float, float]] = {}   # symbol -> (time, price)


def recent_marks() -> dict[str, float]:
    """Prices seen in the last minute."""
    now = time.monotonic()
    return {s: p for s, (t, p) in _marks.items() if now - t <= MARK_MAX_AGE_SECONDS}


def refresh_marks(manager, symbols: list[str]) -> dict[str, float]:
    """Fetch live prices through an account's client; returns recent marks."""
    from backend.api.routes.paper_trading import _batch_ltps
    if manager is not None and symbols:
        now = time.monotonic()
        for symbol, price in _batch_ltps(manager._fyers_model, symbols).items():
            _marks[symbol] = (now, float(price))
    return recent_marks()


async def check_loss_limits() -> None:
    from backend.api.routes.paper_trading import _get_all_fyers_clients
    clients = _get_all_fyers_clients()
    for mode in MODES:
        async with get_async_session() as session:
            accounts = await accounts_trading_today(session, mode)
        for account_id in accounts:
            try:
                await _check(account_id, mode, clients.get(account_id))
            except Exception as exc:
                await send_critical_alert(
                    f"loss-limit:{account_id}:{mode}",
                    f"Loss limit check failed for account {account_id} ({mode}): {exc}")


async def _check(account_id: str, mode: str, manager) -> None:
    async with get_async_session() as session:
        is_open = await open_positions(session, account_id, mode)
        marks = refresh_marks(manager, sorted({p["symbol"] for p in is_open}))
        state = await load_state(session, account_id, mode, marks)

        if not state.halted:
            try:
                settings = await load_settings(session, account_id, mode)
            except SettingsUnavailable as exc:
                if is_open:
                    await send_critical_alert(
                        f"loss-limit-settings:{account_id}:{mode}",
                        f"Daily loss limit is NOT being enforced on open positions — {exc}")
                return
            if not state.pnl_known:
                await send_critical_alert(
                    f"loss-limit-prices:{account_id}:{mode}",
                    f"No live prices for account {account_id} ({mode}): the daily loss "
                    f"limit can only see part of today's P&L.")
            if state.net_pnl > -settings.daily_loss_limit:
                return
            await record_halt(session, account_id, mode, state.net_pnl, settings.daily_loss_limit)
            await send_critical_alert(
                f"loss-limit-hit:{account_id}:{mode}",
                f"TRADING STOPPED FOR TODAY ({mode}, account {account_id}): net P&L "
                f"₹{state.net_pnl:,.2f} hit the ₹{settings.daily_loss_limit:,.2f} daily loss "
                f"limit. Closing all positions.")

    # Newly or already stopped: keep closing until nothing is left.
    if is_open:
        from backend.api.routes.paper_trading import close_live_positions, close_paper_positions
        close = close_live_positions if mode == LIVE else close_paper_positions
        closed, total = await close(REASON, account_id)
        logger.warning("Loss limit (%s, %s): closed %d/%d positions",
                       mode, account_id, closed, total)
