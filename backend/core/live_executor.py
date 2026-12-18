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
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.tick_size import round_stop
from backend.models.position import Position
from backend.services import orders
from backend.services.broker_api import OrderResponse
from backend.services.critical_alert import send_critical_alert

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
    partial_exit_1r: bool = False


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
            sl_resp = await orders.send(
                fyers_client, request.account_id, sl_payload, orders.STOP_LOSS,
                tag=sl_tag, prepared=True)

            if orders.is_unknown(sl_resp):
                # It may be there. Exiting now could leave it behind to open the
                # opposite side, so record the position; recovery attaches the
                # stop-loss when it shows up.
                logger.critical("SL for %s in an unknown state", request.symbol)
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
