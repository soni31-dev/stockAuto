"""Enforce each account's daily loss limit, and stop when prices go missing.

Runs every 20 seconds in market hours.

Loss limit: when today's net P&L (realized + unrealized, after charges)
reaches it, the account is stopped for the day and all its positions in that
mode are closed. The stop is stored per date, so the next day starts clean.

Quote outage: the moment an open position has no live price, the account
takes no new trades and its P&L is unknown. Stop-loss orders at the broker
stay where they are. If it lasts QUOTE_OUTAGE_SQUAREOFF_SECONDS (default 120),
everything is closed and trading stops for the day. The outage's start is in
the database, so a restart doesn't reset the clock.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

from backend.core.config import get_settings
from backend.core.trading_settings import LIVE, MODES
from backend.database import get_async_session
from backend.services.critical_alert import send_critical_alert
from backend.services.trading_account import (
    SettingsUnavailable, accounts_to_monitor, accounts_without_quotes, end_outage,
    load_settings, load_state, open_positions, record_halt, start_outage,
)

logger = logging.getLogger(__name__)

REASON = "DAILY_LOSS_LIMIT"
QUOTE_OUTAGE = "QUOTE_OUTAGE"
MARK_MAX_AGE_SECONDS = 30

_marks: dict[str, tuple[float, float]] = {}   # symbol -> (time, price)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def recent_marks() -> dict[str, float]:
    """Prices fetched in the last 30 seconds."""
    now = time.monotonic()
    return {s: p for s, (t, p) in _marks.items() if now - t <= MARK_MAX_AGE_SECONDS}


async def fetch_prices(manager, symbols: list[str]) -> dict[str, float]:
    """Live prices through an account's client. Missing ones are left out."""
    from backend.api.routes.paper_trading import _batch_ltps
    model = getattr(manager, "_fyers_model", None)
    if model is None or not symbols:
        return {}
    prices = {s: float(p) for s, p in _batch_ltps(model, symbols).items() if p and float(p) > 0}
    now = time.monotonic()
    _marks.update({s: (now, p) for s, p in prices.items()})
    return prices


async def live_prices(session, account_id, mode, manager, symbols) -> dict[str, float]:
    """Prices good enough to trade or report on; none at all during an outage."""
    if account_id in await accounts_without_quotes(session, mode):
        return {}
    marks = recent_marks()
    if any(s not in marks for s in symbols):
        marks = {**marks, **await fetch_prices(manager, sorted(set(symbols)))}
    return marks


async def check_loss_limits() -> None:
    from backend.api.routes.paper_trading import _get_all_fyers_clients
    from backend.services.order_recovery import resolve_orders
    clients = _get_all_fyers_clients()
    try:
        await resolve_orders(clients, "Order check")
    except Exception as exc:
        await send_critical_alert("order-recovery", f"Checking unresolved orders failed: {exc}")
    for mode in MODES:
        async with get_async_session() as session:
            accounts = await accounts_to_monitor(session, mode)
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
        symbols = sorted({p["symbol"] for p in is_open})
        marks = await fetch_prices(manager, symbols)
        missing = [s for s in symbols if s not in marks]
        since = await _track_outage(session, account_id, mode, missing)

        state = await load_state(session, account_id, mode, marks)
        reason = state.halt_reason
        if reason is None and since is not None:
            reason = await _stop_if_too_long(session, account_id, mode, since, missing)
        if reason is None:
            reason = await _stop_if_over_the_limit(session, account_id, mode, state, bool(is_open))

    # Newly or already stopped: keep closing until nothing is left.
    if reason and is_open:
        from backend.api.routes.paper_trading import close_live_positions, close_paper_positions
        close = close_live_positions if mode == LIVE else close_paper_positions
        closed, total = await close(reason, account_id)
        logger.warning("%s (%s, %s): closed %d/%d positions",
                       reason, mode, account_id, closed, total)


async def _track_outage(session, account_id, mode, missing) -> datetime | None:
    """Start, continue or end this account's outage. Returns since when."""
    if not missing:
        if await end_outage(session, account_id, mode):
            logger.warning("Live prices are back for account %s (%s)", account_id, mode)
        return None
    since = await start_outage(session, account_id, mode, _now())
    await send_critical_alert(
        f"quotes-down:{account_id}:{mode}",
        f"No live prices for account {account_id} ({mode}): {', '.join(missing)}. No new "
        f"trades; broker stop-losses stay in place. Everything will be closed if this lasts "
        f"{get_settings().quote_outage_squareoff_seconds} seconds.")
    return since


async def _stop_if_too_long(session, account_id, mode, since, missing) -> str | None:
    down_for = (_now() - since).total_seconds()
    if down_for < get_settings().quote_outage_squareoff_seconds:
        return None
    await record_halt(session, account_id, mode, None, None, reason=QUOTE_OUTAGE)
    await send_critical_alert(
        f"quotes-down-squareoff:{account_id}:{mode}",
        f"TRADING STOPPED FOR TODAY ({mode}, account {account_id}): no live prices for "
        f"{down_for:.0f} seconds ({', '.join(missing)}). Closing all positions.")
    return QUOTE_OUTAGE


async def _stop_if_over_the_limit(session, account_id, mode, state, has_open) -> str | None:
    try:
        settings = await load_settings(session, account_id, mode)
    except SettingsUnavailable as exc:
        if has_open:
            await send_critical_alert(
                f"loss-limit-settings:{account_id}:{mode}",
                f"Daily loss limit is NOT being enforced on open positions — {exc}")
        return None
    # With prices missing this is only the part that is known; if even that
    # is over the limit, stop.
    if state.net_pnl > -settings.daily_loss_limit:
        return None
    await record_halt(session, account_id, mode,
                      state.net_pnl if state.pnl_known else None, settings.daily_loss_limit)
    await send_critical_alert(
        f"loss-limit-hit:{account_id}:{mode}",
        f"TRADING STOPPED FOR TODAY ({mode}, account {account_id}): net P&L "
        f"₹{state.net_pnl:,.2f} hit the ₹{settings.daily_loss_limit:,.2f} daily loss "
        f"limit. Closing all positions.")
    return REASON
