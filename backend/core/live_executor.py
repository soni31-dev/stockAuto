"""Live trading executor — places real broker orders via FYERS.

Single responsibility: convert a validated trade decision into:
  1. An entry order (market) at the broker
  2. A protective stop-loss order (SL-MKT) at the broker
  3. A Position row in the database

ALL pre-flight safety checks must have passed before this is called.
This module assumes the candidate trade is already approved and only
handles the broker-interaction mechanics + persistence.

Failure modes handled:
  - Entry order rejected → no Position row created, exit_reason='ENTRY_REJECTED'
  - Entry succeeds, SL fails → emergency-close the entry, log critical
  - No clear answer from FYERS → nothing is sent again; order_recovery.py
    finds out from the order book (see services/orders.py)
  - Both succeed → Position row written with both order_ids
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.tick_size import round_stop
from backend.core.trading_settings import TradingSettings
from backend.database import get_async_session
from backend.models.position import Position
from backend.services import orders
from backend.services.broker_api import OrderResponse
from backend.services.critical_alert import send_critical_alert
from backend.services.trading_account import SettingsUnavailable, load_settings

logger = logging.getLogger(__name__)


# FYERS order constants
FYERS_TYPE_MARKET = 2
FYERS_TYPE_SL_MARKET = 3
FYERS_SIDE_BUY = 1
FYERS_SIDE_SELL = -1
FYERS_PRODUCT_INTRADAY = "INTRADAY"
FYERS_VALIDITY_DAY = "DAY"


@dataclass(frozen=True)
class LiveTradeRequest:
    """Approved trade ready for live execution."""

    account_id: str
    symbol: str
    timeframe: str
    direction: str            # "LONG" | "SHORT"
    quantity: int
    entry_price: float        # reference price (for logging; market order fills at LTP)
    stop_loss_price: float
    pattern_name: str
    confidence_score: int
    # The exit profile, fixed before the order goes (see with_exit_profile).
    partial_exit_1r: bool | None = None
    target_r: float | None = None
    trailing_enabled: bool | None = None
    stop_pct: float | None = None   # the stop this far from the FILL, not at stop_loss_price


@dataclass(frozen=True)
class LiveExecutionResult:
    """Outcome of a live execution attempt."""

    success: bool
    position_id: int | None
    entry_order_id: str | None
    sl_order_id: str | None
    error_code: str | None
    error_message: str | None


def _build_entry_order(req: LiveTradeRequest) -> dict:
    """Build the FYERS entry-order payload (market order)."""
    side = FYERS_SIDE_BUY if req.direction.upper() == "LONG" else FYERS_SIDE_SELL
    return {
        "symbol": req.symbol,
        "qty": int(req.quantity),
        "type": FYERS_TYPE_MARKET,
        "side": side,
        "productType": FYERS_PRODUCT_INTRADAY,
        "limitPrice": 0,
        "stopPrice": 0,
        "validity": FYERS_VALIDITY_DAY,
        "disclosedQty": 0,
        "offlineOrder": False,
    }


def _build_sl_order(req: LiveTradeRequest) -> dict:
    """Build the FYERS protective SL order (opposite side, SL-MKT)."""
    # SL closes the position, so side is opposite of entry
    side = FYERS_SIDE_SELL if req.direction.upper() == "LONG" else FYERS_SIDE_BUY
    return {
        "symbol": req.symbol,
        "qty": int(req.quantity),
        "type": FYERS_TYPE_SL_MARKET,
        "side": side,
        "productType": FYERS_PRODUCT_INTRADAY,
        "limitPrice": 0,
        "stopPrice": float(round_stop(req.symbol, req.stop_loss_price, req.direction)),
        "validity": FYERS_VALIDITY_DAY,
        "disclosedQty": 0,
        "offlineOrder": False,
    }


def _build_exit_order(req: LiveTradeRequest) -> dict:
    """Market order that undoes the entry."""
    side = FYERS_SIDE_SELL if req.direction.upper() == "LONG" else FYERS_SIDE_BUY
    return {**_build_entry_order(req), "side": side}


async def _emergency_exit(
    fyers_client: Any,
    req: LiveTradeRequest,
    reason: str,
    tag: str,
) -> None:
    """Close an entry whose stop-loss was refused, under an already saved tag.

    Never more than the broker holds. If it doesn't go through, the entry's
    intent stays unfinished and order_recovery tries again.
    """
    from backend.services.order_recovery import broker_positions
    logger.critical(
        "EMERGENCY EXIT for %s (%s) qty=%d — SL placement failed: %s",
        req.symbol, req.direction, req.quantity, reason,
    )
    sign = 1 if req.direction.upper() == "LONG" else -1
    held = (broker_positions(fyers_client) or {}).get(req.symbol, 0) * sign
    if held > 0:
        payload = {**_build_exit_order(req), "qty": min(int(req.quantity), held)}
        resp = await orders.send(
            fyers_client, req.account_id, payload, orders.CLOSE, tag=tag, prepared=True)
        if resp.success:
            return
        why = resp.message
    else:
        await orders.withdraw(tag)
        why = "FYERS doesn't show the position yet"
    await send_critical_alert(
        f"emergency-exit:{req.account_id}:{req.symbol}",
        f"{req.symbol} (account {req.account_id}) has NO STOP-LOSS and its emergency exit "
        f"did not go through ({why}). Will keep trying; check FYERS now.")


def _other_stops(fyers_client, symbol: str, side: int) -> bool:
    """Does FYERS show a stop-loss working on the exit side?"""
    return any(r.side == side for r in orders.working_stops_in(fyers_client, symbol) or [])


def _still_filling(fyers_client, entry_tag: str) -> bool:
    """Does FYERS show the entry order itself still working (not yet completely filled)?"""
    found = orders.find(fyers_client, entry_tag)
    return isinstance(found, dict) and found["status"] in orders.ORDER_LIVE


async def _cancel_the_rest(fyers_client, request: LiveTradeRequest, entry_tag: str,
                           entry_order_id: str):
    """The entry is only partly filled, so a stop for all of it is refused. Cancel the
    unfilled remainder, and place ONE stop for what FYERS shows filled.

    Returns ``(request for the filled quantity, the stop's response)``, or a failed
    LiveExecutionResult when no stop is placed: nothing filled (nothing is held), or FYERS
    did not positively show the entry ended (held, CRITICAL alert, recovery and the user
    settle it)."""
    where = f"{request.symbol} (account {request.account_id})"
    ended = await orders.cancel_and_confirm(
        fyers_client, request.account_id, entry_order_id,
        "entry only partly filled; no stop-loss fits yet", quantity=request.quantity)
    if ended is None:
        try:
            await orders.store.cancel_unconfirmed(request.account_id, entry_order_id, True)
        except Exception as exc:
            logger.error("Could not mark %s's cancel unconfirmed: %s", entry_order_id, exc)
        held = await orders.held_from_fyers(fyers_client, request.account_id, request.symbol)
        await orders.set_hold(
            request.account_id, request.symbol, orders.OVERSIZED,
            f"its entry {entry_order_id} is only partly filled and FYERS does not show the "
            f"rest cancelled", stop_order_id=entry_order_id, held_quantity=abs(held or 0))
        await send_critical_alert(
            f"entry-partial:{request.account_id}:{request.symbol}",
            f"{where}: the entry is only partly filled and FYERS does not show the rest "
            f"cancelled, so it has NO STOP-LOSS and may still fill. It is held; nothing more "
            f"is sent. Check FYERS now.")
        return _failed("ENTRY_CANCEL_UNCLEAR", "its cancel is not confirmed", entry_order_id)
    filled = int(ended["filled"] or 0)
    if filled <= 0:
        logger.warning("Entry for %s cancelled with nothing filled: no stop-loss needed",
                       request.symbol)
        return _failed("ENTRY_CANCELLED", "cancelled before any fill", entry_order_id)
    side = FYERS_SIDE_BUY if request.direction.upper() == "LONG" else FYERS_SIDE_SELL
    entry = replace(request, quantity=filled)
    payload = _build_sl_order(entry)
    await orders.wait_until_held(fyers_client, request.account_id, request.symbol, side,
                                 filled)
    await send_critical_alert(
        f"entry-partial-cancelled:{request.account_id}:{request.symbol}",
        f"{where}: the entry filled {filled} of {request.quantity}. The rest is cancelled "
        f"(confirmed by FYERS) and one stop-loss for {filled} is being placed.")
    return entry, await orders.send_stop(
        fyers_client, request.account_id, payload, parent=entry_tag)


async def execute_live_trade(
    fyers_client: Any,
    request: LiveTradeRequest,
    db: AsyncSession,
) -> LiveExecutionResult:
    """Execute a trade with real broker orders + persist Position row.

    Args:
        fyers_client: Authenticated FyersClient (from account_auth_manager).
        request: Validated trade details (caller owns sizing/filtering).
        db: Async DB session.

    Returns:
        LiveExecutionResult with outcome and order_ids.
    """
    request = await with_exit_profile(request)
    tag = orders.new_tag()
    sl_tag = exit_tag = None
    with orders.in_progress(tag):
        try:
            # Saved now, so they can be sent even if the database fails later.
            sl_tag = await orders.prepare(
                request.account_id, _build_sl_order(request), orders.STOP_LOSS, parent=tag)
            exit_tag = await orders.prepare(
                request.account_id, _build_exit_order(request), orders.CLOSE, parent=tag)
        except Exception as exc:
            await orders.withdraw(sl_tag)
            await send_critical_alert(
                f"order-not-sent:{request.account_id}:{request.symbol}:ENTRY",
                f"No new trade in {request.symbol}: the database could not save its orders "
                f"first ({exc}).")
            return _failed("NOT_SAVED", str(exc))

        try:
            # 1. Place entry order
            entry_resp = await orders.send(
                fyers_client, request.account_id, _build_entry_order(request), orders.ENTRY,
                tag=tag, request=asdict(request))

            if orders.is_unknown(entry_resp):
                return _failed("ENTRY_UNKNOWN", entry_resp.message)
            if not entry_resp.success or not entry_resp.order_id:
                logger.warning(
                    "Live entry order REJECTED for %s: %s",
                    request.symbol, entry_resp.message,
                )
                return _failed("ENTRY_REJECTED", entry_resp.message)

            logger.info(
                "LIVE entry placed: %s %s qty=%d order_id=%s",
                request.symbol, request.direction, request.quantity, entry_resp.order_id,
            )
            return await protect_entry(
                fyers_client, request, db, tag, entry_resp.order_id,
                sl_tag=sl_tag, exit_tag=exit_tag)
        finally:
            await orders.withdraw(sl_tag, exit_tag)      # whichever wasn't sent


def _failed(code: str, message: str | None, entry_order_id=None) -> LiveExecutionResult:
    return LiveExecutionResult(
        success=False, position_id=None, entry_order_id=entry_order_id,
        sl_order_id=None, error_code=code, error_message=message)


async def with_exit_profile(request: LiveTradeRequest) -> LiveTradeRequest:
    """The request with its exit profile filled in from the account's LIVE settings.

    Done before the order is sent and saved with it, so nothing that happens after the fill
    can change what was authorised. A position that exists must be recorded, so unusable
    settings fall back to the defaults.
    """
    if None not in (request.partial_exit_1r, request.target_r, request.trailing_enabled):
        return request
    try:
        async with get_async_session() as session:
            settings = await load_settings(session, request.account_id, "LIVE")
    except SettingsUnavailable as exc:
        logger.error("Default exit settings used: %s", exc)
        settings = TradingSettings
    return replace(
        request,
        partial_exit_1r=bool(settings.partial_exit_1r if request.partial_exit_1r is None
                             else request.partial_exit_1r),
        target_r=float(settings.target_r if request.target_r is None else request.target_r),
        trailing_enabled=bool(settings.trailing_enabled if request.trailing_enabled is None
                              else request.trailing_enabled))


def _at_fill(client, entry_tag: str, request: LiveTradeRequest) -> LiveTradeRequest:
    """At what it really cost, not the price the signal was judged at."""
    price = orders.fill_price_by_tag(client, entry_tag)
    if price:
        request = replace(request, entry_price=price)
    if request.stop_pct and request.entry_price > 0:
        side = 1 if request.direction.upper() == "LONG" else -1
        request = replace(
            request, stop_loss_price=request.entry_price * (1 - side * request.stop_pct))
    return request


async def protect_entry(
    fyers_client: Any,
    request: LiveTradeRequest,
    db: AsyncSession,
    entry_tag: str,
    entry_order_id: str,
    sl_order_id: str | None = None,
    *,
    place_stop: bool = True,
    sl_tag: str | None = None,
    exit_tag: str | None = None,
) -> LiveExecutionResult:
    """Give a filled entry its stop-loss and its Position row.

    ``sl_order_id``: it has one already. ``place_stop=False``: it may have
    one, so don't place another.
    """
    request = await with_exit_profile(request)      # (already done, unless an old intent)
    # Nothing is claimed for an order that shows as filled with no fill in the trade book:
    # the entry stays ACCEPTED and recovery comes back to it.
    if (sl_order_id is None and place_stop
            and not await orders.wait_for_fills(fyers_client, entry_tag)
            and not _still_filling(fyers_client, entry_tag)):
        await send_critical_alert(
            f"fill-unconfirmed:{request.account_id}:{request.symbol}",
            f"{request.symbol} (account {request.account_id}): the entry is not yet shown in "
            f"FYERS' trade book, so it has NO STOP-LOSS. It will be protected once it is.")
        return _failed("FILL_UNCONFIRMED", "no fill in the trade book yet", entry_order_id)

    # Read after the wait: a fill can take a moment to show.
    request = _at_fill(fyers_client, entry_tag, request)
    if request.entry_price <= 0:       # no price to stop from: recovery comes back to it
        await send_critical_alert(
            f"fill-unconfirmed:{request.account_id}:{request.symbol}",
            f"{request.symbol} (account {request.account_id}): the entry's fill price can't "
            f"be read, so it has NO STOP-LOSS. It will be protected once it can.")
        return _failed("FILL_UNCONFIRMED", "no fill price in the trade book", entry_order_id)

    # 2. Place protective SL order
    if sl_order_id is None and place_stop:
        sl_payload = _build_sl_order(request)
        if sl_tag is None:
            try:
                sl_tag = await orders.prepare(
                    request.account_id, sl_payload, orders.STOP_LOSS, parent=entry_tag)
                exit_tag = await orders.prepare(
                    request.account_id, _build_exit_order(request), orders.CLOSE,
                    parent=entry_tag)
            except Exception as exc:
                return _failed("NOT_SAVED", str(exc), entry_order_id)
        try:
            await orders.wait_until_held(
                fyers_client, request.account_id, request.symbol, -sl_payload["side"],
                sl_payload["qty"])
            sl_resp = await orders.send_stop(
                fyers_client, request.account_id, sl_payload,
                tag=sl_tag, prepared=True)

            if sl_resp.status == orders.NO_ROOM and _still_filling(fyers_client, entry_tag):
                # Not all of it is filled: cancel the rest, protect what is held.
                outcome = await _cancel_the_rest(
                    fyers_client, request, entry_tag, entry_order_id)
                if isinstance(outcome, LiveExecutionResult):
                    return outcome
                request, sl_resp = outcome
                request = _at_fill(fyers_client, entry_tag, request)

            if orders.is_unknown(sl_resp):
                # It may be there. Exiting now could leave it behind to open the
                # opposite side, so record the position; recovery attaches the
                # stop-loss when it shows up.
                logger.critical("SL for %s in an unknown state", request.symbol)
            elif sl_resp.status == orders.NO_ROOM and _other_stops(
                    fyers_client, request.symbol, sl_payload["side"]):
                # A stop is already working: an exit beside it could sell twice. The
                # position is recorded and the user is told.
                await send_critical_alert(
                    f"unprotected:{request.account_id}:{request.symbol}",
                    f"{request.symbol} (account {request.account_id}): the entry's stop-loss "
                    f"was not placed ({sl_resp.message}) and nothing was closed. Check FYERS "
                    f"now.")
            elif not sl_resp.success or not sl_resp.order_id:
                logger.critical(
                    "Live SL order REJECTED for %s after entry placed: %s — emergency-exiting",
                    request.symbol, sl_resp.message,
                )
                # The entry stays ACCEPTED: recovery checks that the exit worked.
                await _emergency_exit(
                    fyers_client, request, f"SL rejected: {sl_resp.message}", exit_tag)
                return _failed("SL_REJECTED", sl_resp.message, entry_order_id)
            else:
                sl_order_id = sl_resp.order_id
                logger.info(
                    "LIVE SL placed: %s sl=%.2f order_id=%s",
                    request.symbol, request.stop_loss_price, sl_order_id,
                )
        finally:
            await orders.withdraw(exit_tag)

    # 3. Persist Position row
    try:
        sl_distance = abs(float(request.entry_price) - float(request.stop_loss_price))
        position = Position(
            account_id=request.account_id,
            symbol=request.symbol,
            timeframe=request.timeframe,
            direction=request.direction.upper(),
            entry_price=Decimal(str(request.entry_price)),
            quantity=int(request.quantity),
            sl_price=round_stop(request.symbol, request.stop_loss_price, request.direction),
            sl_order_id=sl_order_id,
            status="OPEN",
            initial_sl_distance=Decimal(str(sl_distance)),
            opened_at=datetime.now(timezone.utc),
            partial_exit_1r=request.partial_exit_1r,
            target_r=Decimal(str(request.target_r)),
            trailing_enabled=request.trailing_enabled,
        )
        db.add(position)
        await db.commit()
        await db.refresh(position)
        logger.info(
            "LIVE position persisted: id=%d %s %s entry=%.2f sl=%.2f qty=%d",
            position.id, request.symbol, request.direction,
            request.entry_price, request.stop_loss_price, request.quantity,
        )
        await orders.note(entry_tag, orders.FILLED)
        return LiveExecutionResult(
            success=True, position_id=position.id,
            entry_order_id=entry_order_id, sl_order_id=sl_order_id,
            error_code=None, error_message=None,
        )
    except Exception as exc:
        logger.critical(
            "Position DB persist failed for %s — orders are LIVE at broker: %s",
            request.symbol, exc,
        )
        # Don't unwind broker orders here — they're real money working.
        # The entry is still marked ACCEPTED, so order_recovery will record it.
        return LiveExecutionResult(
            success=False, position_id=None,
            entry_order_id=entry_order_id, sl_order_id=sl_order_id,
            error_code="DB_PERSIST_FAILED", error_message=str(exc),
        )
