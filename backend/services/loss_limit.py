"""Enforce each account's daily loss limit, and react to missing prices.

Runs every 20 seconds in market hours.

Loss limit: when today's net P&L (realized + unrealized, after charges)
reaches it, the account is stopped for the day and all its positions in that
mode are closed. The stop is stored per date, so the next day starts clean.

Missing prices: from the first moment, no new trades and an unknown P&L.
Stop-loss orders at the broker stay. After QUOTE_OUTAGE_SQUAREOFF_SECONDS
(default 120):

* only some stocks without a price: those positions are closed, and those
  stocks aren't traded again that day;
* the feed is down, i.e. at least QUOTE_OUTAGE_FEED_FRACTION (default half) of
  the watchlist has no price: everything is closed and the account stops for
  the day.

The start times are in the database, so a restart doesn't reset the clock.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from backend.core.config import get_settings
from backend.core.trade_gate import over_loss_limit
from backend.core.trading_settings import LIVE, MODES
from backend.database import get_async_session
from backend.services.fyers_rate_limiter import priority_calls
from backend.services.critical_alert import send_critical_alert
from backend.services.trading_account import (
    FEED, SettingsUnavailable, accounts_to_monitor, end_outages, halt_symbol,
    load_settings, load_state, open_positions, outages, record_halt, start_outage,
)

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))

REASON = "DAILY_LOSS_LIMIT"
QUOTE_OUTAGE = "QUOTE_OUTAGE"
NO_PRICE = "NO_PRICE"
# A close that fails cancels and replaces the stop-loss, so don't keep at it.
MAX_CLOSE_ATTEMPTS = 3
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
    """Prices good enough to trade or report on; none at all while the feed is down."""
    missing = (await outages(session, mode)).get(account_id, set())
    if FEED in missing:
        return {}
    marks = recent_marks()
    if any(s not in marks for s in symbols):
        marks = {**marks, **await fetch_prices(manager, sorted(set(symbols)))}
    return {s: p for s, p in marks.items() if s not in missing}


async def watchlist(session) -> list[str]:
    """Today's selection, or the whole universe before there is one."""
    from backend.services.stock_universe import EXPANDED_UNIVERSE
    rows = await session.execute(
        text("SELECT symbol FROM daily_watchlist WHERE selection_date = :d"),
        {"d": _now().astimezone(IST).date()})
    return [r[0] for r in rows] or list(EXPANDED_UNIVERSE)


# Reporting what isn't ours reads positions and the order book, which count against
# FYERS' per-minute budget that the scan's prices need: not on every 20 s cycle.
OUTSIDE_SECONDS = 60.0
_outside_read: dict[str, float] = {}


async def check_loss_limits() -> None:
    from backend.api.routes.paper_trading import _get_all_fyers_clients
    from backend.services.order_recovery import resolve_orders
    clients = _get_all_fyers_clients()
    try:
        from backend.services.stop_watchdog import take_snapshots
        await take_snapshots(clients)       # before anything judges what is held
    except Exception as exc:
        logger.error("Carried-in snapshots not taken: %s", exc)
    try:
        await resolve_orders(clients, "Order check")
        todo = []
        for mode in MODES:
            async with get_async_session() as session:
                todo += [(a, mode) for a in await accounts_to_monitor(session, mode)]
    except Exception as exc:
        await send_critical_alert(
            "monitor", f"The safety monitor can't run ({exc}). No orders are being sent; live "
                       f"positions rely on their stop-losses at the broker.")
        return
    for account_id, mode in todo:
        try:
            await _check(account_id, mode, clients.get(account_id))
        except Exception as exc:
            await send_critical_alert(
                f"loss-limit:{account_id}:{mode}",
                f"Loss limit check failed for account {account_id} ({mode}): {exc}")
    # A symbol hold outlives its day: accounts with no position today are looked after too.
    from backend.services.stop_watchdog import sweep_holds
    await sweep_holds(clients, {a for a, mode in todo if mode == LIVE})
    # Last, so that a slow alert never delays a limit or a stop.
    # Every connected account, whether or not we hold anything in it.
    from backend.services.order_recovery import report_outside
    for account_id, client in clients.items():
        if time.monotonic() - _outside_read.get(account_id, -OUTSIDE_SECONDS) >= OUTSIDE_SECONDS:
            _outside_read[account_id] = time.monotonic()
            await report_outside(client, account_id)


async def _check(account_id: str, mode: str, manager) -> None:
    from backend.api.routes.paper_trading import close_live_positions, close_paper_positions
    close = close_live_positions if mode == LIVE else close_paper_positions

    async with get_async_session() as session:
        is_open = await open_positions(session, account_id, mode)
        symbols = sorted({p["symbol"] for p in is_open})
        with priority_calls():
            marks = await fetch_prices(manager, symbols)
        missing = [s for s in symbols if s not in marks]
        feed_down = bool(missing) and await _feed_is_down(session, manager, marks, missing)
        since = await _track_outages(session, account_id, mode, missing, feed_down)

        state = await load_state(session, account_id, mode, marks)
        reason = state.halt_reason
        if reason is None and feed_down:
            reason = await _stop_if_too_long(session, account_id, mode, since[FEED], missing)
        if reason is None:
            reason = await _stop_if_over_the_limit(session, account_id, mode, state, bool(is_open))

    # Newly or already stopped: keep closing until nothing is left.
    if reason and is_open:
        closed, total = await close(reason, account_id)
        logger.warning("%s (%s, %s): closed %d/%d positions",
                       reason, mode, account_id, closed, total)
    elif not reason and not feed_down:
        for symbol in missing:
            if _too_long(since[symbol]):
                await _drop_symbol(account_id, mode, symbol, close)

    # Live stop-losses as FYERS shows them, on the prices fetched just now.
    if mode == LIVE:
        from backend.services.stop_watchdog import check_stops
        # Stopped for the day or flat: only the symbol holds are looked after.
        await check_stops(account_id, manager, marks, act=bool(not reason and is_open))


def _too_long(since: datetime) -> bool:
    return (_now() - since).total_seconds() >= get_settings().quote_outage_squareoff_seconds


async def _feed_is_down(session, manager, marks, missing) -> bool:
    """Is it most stocks, or just ours?"""
    everything = set(await watchlist(session)) | set(marks) | set(missing)
    with priority_calls():
        prices = {**marks, **await fetch_prices(manager, sorted(everything - set(marks)))}
    unpriced = len(everything - set(prices)) / len(everything)
    return unpriced >= get_settings().quote_outage_feed_fraction


async def _track_outages(session, account_id, mode, missing, feed_down) -> dict[str, datetime]:
    """Start, continue or end each outage. Returns since when, by symbol or FEED."""
    current = {*missing, *([FEED] if feed_down else [])}
    ended = await end_outages(session, account_id, mode, except_for=current)
    if ended:
        logger.warning("Live prices are back for account %s (%s): %s",
                       account_id, mode, ", ".join(sorted(ended)))
    since = {s: await start_outage(session, account_id, mode, s, _now()) for s in current}
    if missing:
        what = "Everything" if feed_down else "Those positions"
        await send_critical_alert(
            f"quotes-down:{account_id}:{mode}:{'feed' if feed_down else ','.join(missing)}",
            f"No live prices for account {account_id} ({mode}): {', '.join(missing)}"
            f"{' — the whole feed seems to be down' if feed_down else ''}. No new trades; "
            f"broker stop-losses stay in place. {what} will be closed if this lasts "
            f"{get_settings().quote_outage_squareoff_seconds} seconds.")
    return since


async def _stop_if_too_long(session, account_id, mode, since, missing) -> str | None:
    if not _too_long(since):
        return None
    await record_halt(session, account_id, mode, None, None, reason=QUOTE_OUTAGE)
    await send_critical_alert(
        f"quotes-down-squareoff:{account_id}:{mode}",
        f"TRADING STOPPED FOR TODAY ({mode}, account {account_id}): the price feed has been "
        f"down for {(_now() - since).total_seconds():.0f} seconds. Closing all positions.")
    return QUOTE_OUTAGE


async def _drop_symbol(account_id, mode, symbol, close) -> None:
    """Close one stock that has had no price for too long, and stop trading it."""
    async with get_async_session() as session:
        attempt = await halt_symbol(session, account_id, mode, symbol, NO_PRICE)
    if attempt > MAX_CLOSE_ATTEMPTS:
        return
    closed, total = await close(NO_PRICE, account_id, symbol)
    if closed == total:
        outcome = "Its position is closed."
    elif attempt < MAX_CLOSE_ATTEMPTS:
        outcome = "Its position could NOT be closed yet; trying again."
    else:
        outcome = ("Its position could NOT be closed (is it suspended?). It keeps its "
                   "stop-loss at the broker; check FYERS.")
    await send_critical_alert(
        f"no-price:{account_id}:{mode}:{symbol}:{closed == total}:{attempt}",
        f"{symbol} has had no live price for too long ({mode}, account {account_id}). "
        f"No more trades in it today. {outcome}")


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
    if not over_loss_limit(state, settings):
        return None
    await record_halt(session, account_id, mode,
                      state.net_pnl if state.pnl_known else None, settings.daily_loss_limit)
    await send_critical_alert(
        f"loss-limit-hit:{account_id}:{mode}",
        f"TRADING STOPPED FOR TODAY ({mode}, account {account_id}): net P&L "
        f"₹{state.net_pnl:,.2f} hit the ₹{settings.daily_loss_limit:,.2f} daily loss "
        f"limit. Closing all positions.")
    return REASON
