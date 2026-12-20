"""Orders FYERS never confirmed, the user's decision about them, and the
admin's manual close / stop-loss for a position.

Resolve is the user's decision alone. What FYERS shows is given to them as
information (its books can lag); it never decides, and Resolve sends nothing.
A new order is a separate admin action, confirmed twice.
"""

import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from backend.api.dependencies import get_current_user, require_admin
from backend.core.config import get_settings
from backend.database import get_async_session
from backend.models.position import Position
from backend.services import orders
from backend.services.account_auth_manager import get_account_auth_manager
from backend.services.order_recovery import (
    broker_positions, fyers_snapshot, live_stop_ids, log_decision, no_stop_text,
    resolve_by_user, unprotected_positions, held_symbols, hold_release_snapshot, manual_stops, never_arrived_problems,
    wait_left_seconds,
    LOST_ORDER_WARNING, lost_order_phrase,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/orders", tags=["orders"])

CONFIRM_PHRASE = "I CHECKED FYERS"


class ResolveRequest(BaseModel):
    # "never_arrived" is what earlier dashboards sent for "did not fill".
    outcome: Literal["filled", "not_filled", "never_arrived"]
    confirm: str
    fill_price: float | None = None
    # What the dashboard showed the user from FYERS, for the log.
    shown: dict | None = None


def _client(account_id):
    client = get_account_auth_manager()._managers.get(str(account_id))
    if client is not None and not getattr(client, "_fyers_model", None):
        return None
    return client


def short(symbol: str) -> str:
    return symbol.replace("NSE:", "").replace("-EQ", "")


@router.get("/unresolved")
async def list_unresolved(username: str = Depends(get_current_user)):
    """Orders in doubt. Their symbols take no new trades."""
    window = get_settings().order_reconcile_seconds
    return {"orders": [{
        "tag": i.tag,
        "account_id": i.account_id,
        "symbol": i.symbol,
        "purpose": i.purpose,
        "sent_at": i.created_at.isoformat(),
        "quantity": (i.payload or {}).get("qty"),
        "side": "BUY" if (i.payload or {}).get("side") == 1 else "SELL",
        # Until the window is over, it is still being looked for.
        "needs_you": i.age >= window,
    } for i in await orders.store.unfinished()
        if (i.status != orders.ACCEPTED or orders.in_doubt(i)) and not orders.being_placed(i.tag)
        and not orders.being_placed(i.parent_tag)]}


@router.get("/unprotected")
async def list_unprotected(username: str = Depends(get_current_user)):
    """Open live positions with no stop-loss at the broker: the red banner."""
    return {"positions": [
        {**p, "warning": no_stop_text(p["symbol"], p["unresolved_order"],
                                      p.get("uncovered_quantity"), p.get("stop_too_large", False),
                                      p.get("reversed", False), p.get("not_protecting"))}
        for p in await unprotected_positions()],
        "holds": await held_symbols()}


@router.get("/{tag}/fyers")
async def fyers_for_order(tag: str, username: str = Depends(get_current_user)):
    """What FYERS shows for this order's stock now. Information only."""
    intent = await orders.store.get(tag)
    if intent is None:
        raise HTTPException(status_code=404, detail="No such order")
    return fyers_snapshot(_client(intent.account_id), intent.symbol, tag)


@router.post("/{tag}/resolve")
async def resolve(tag: str, body: ResolveRequest, username: str = Depends(require_admin)):
    """Record the user's decision. Sends no order, and FYERS doesn't overrule it."""
    if body.confirm != CONFIRM_PHRASE:
        raise HTTPException(status_code=400, detail=f"Requires confirm='{CONFIRM_PHRASE}'")
    intent = await orders.store.get(tag)
    if intent is None or not orders.awaiting_resolve(intent):
        raise HTTPException(status_code=404, detail="That order is not waiting to be resolved")
    if intent.age < get_settings().order_reconcile_seconds:
        raise HTTPException(status_code=409, detail="Still looking for it; try again in a minute")
    if orders.being_placed(tag) or orders.being_placed(intent.parent_tag):
        raise HTTPException(status_code=409, detail="It is still being placed")
    filled = body.outcome == "filled"
    shown = {"shown_to_user": body.shown,
             "at_decision": fyers_snapshot(_client(intent.account_id), intent.symbol, tag)}
    try:
        await resolve_by_user(intent, filled, username, shown, body.fill_price)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {"resolved": tag, "outcome": "filled" if filled else "not_filled"}


# --- Manual close / stop-loss: admin only, previewed, confirmed twice ----------


class ManualOrder(BaseModel):
    confirm: str            # "CLOSE SBIN" / "STOP SBIN"
    quantity: int           # what the preview showed; must still be what FYERS has
    # Only for a stop-loss beside an order resolved as "never arrived": the
    # second confirmation, with its warning (see never_arrived_problems).
    lost_order_confirm: str | None = None


async def _live_position(position_id: int) -> Position:
    async with get_async_session() as s:
        position = (await s.execute(select(Position).where(
            Position.id == position_id, Position.status == "OPEN"))).scalars().first()
    if position is None:
        raise HTTPException(status_code=404, detail="No such open position")
    return position


def _plan(position: Position, client, sized_from_fyers: bool = False) -> dict:
    """Re-read FYERS' positions: what a manual order would be for. ``sized_from_fyers``:
    a stop-loss for a position whose oversized stop was cancelled (symbol hold NO_STOP):
    it is sized from what FYERS holds, whatever our records say."""
    held = broker_positions(client) if client is not None else None
    sign = 1 if position.direction == "LONG" else -1
    net = None if held is None else held.get(position.symbol)
    problem = None
    if client is None:
        problem = "the account isn't connected to FYERS"
    elif held is None:
        problem = "FYERS' positions can't be read"
    elif net is None:
        problem = "FYERS doesn't list this position"
    elif net * sign <= 0:
        problem = f"FYERS shows {net}, not a {position.direction} position"
    elif abs(net) != position.quantity and not sized_from_fyers:
        problem = (f"FYERS has {abs(net)}, our records {position.quantity}: "
                   f"fix it in FYERS first")
    return {"fyers_quantity": net, "quantity": abs(net) if net else 0, "problem": problem}


class ReleaseHoldRequest(BaseModel):
    account_id: str
    symbol: str
    confirm: str


async def _hold_for_release(account_id: str, symbol: str) -> dict:
    """The hold (in the database, or only in the order journal) as a dict; 404 if none."""
    for h in await held_symbols():
        if h["account_id"] == account_id and h["symbol"] == symbol:
            return h
    raise HTTPException(status_code=404, detail="That symbol is not on hold")


@router.get("/holds/release")
async def hold_release_preview(account_id: str, symbol: str,
                               username: str = Depends(require_admin)):
    """Step 1 of releasing a symbol hold: the hold, and what FYERS shows for the symbol
    (positions, order book, holdings), read now. Information; step 2 re-reads it."""
    hold = await _hold_for_release(account_id, symbol)
    shown = hold_release_snapshot(_client(account_id), symbol)
    return {"hold": hold, "fyers": shown, "problem": shown["problem"],
            "confirm": f"RELEASE HOLD {short(symbol)}"}


@router.post("/holds/release")
async def hold_release(body: ReleaseHoldRequest, username: str = Depends(require_admin)):
    """Step 2: release the hold. Refused unless FYERS positively shows no position and no
    working order in the symbol. Never sends an order: it lifts the block, nothing more."""
    from backend.api.routes.paper_trading import _position_lock
    if body.confirm != f"RELEASE HOLD {short(body.symbol)}":
        raise HTTPException(status_code=400,
                            detail=f"Requires confirm='RELEASE HOLD {short(body.symbol)}'")
    async with _position_lock:
        hold = await _hold_for_release(body.account_id, body.symbol)
        shown = hold_release_snapshot(_client(body.account_id), body.symbol)      # read again
        if shown["problem"]:
            raise HTTPException(status_code=409, detail=(
                f"Not released: {shown['problem']}. A hold is lifted only when FYERS shows no "
                f"position and no working order in {short(body.symbol)}"))
        try:
            await orders.release_hold_by_user(body.account_id, body.symbol)
        except orders.HoldReleaseFailed as exc:     # the hold stays; an alert went out
            raise HTTPException(status_code=503, detail=(
                f"Not released: the database step failed ({exc}). The hold stays."))
        except OSError as exc:
            raise HTTPException(status_code=503, detail=(
                f"Not released: the order journal can't be written ({exc})"))
        except Exception as exc:
            raise HTTPException(status_code=503, detail=(
                f"Not released: the database step failed ({exc}). The hold stays."))
        async with get_async_session() as session:
            await log_decision(session, "RELEASE_HOLD", f"release {hold['state']} hold",
                               username, shown, account_id=body.account_id,
                               symbol=body.symbol,
                               detail={"state": hold["state"], "why": hold["why"],
                                       "journal_only": hold["journal_only"]})
            await session.commit()
    logger.warning("Hold on %s (account %s) released by %s", body.symbol, body.account_id,
                   username)
    return {"released": True}


@router.get("/positions/{position_id}/manual")
async def manual_preview(position_id: int, username: str = Depends(require_admin)):
    """Step 1: what a manual close or stop-loss would send, from FYERS now."""
    position = await _live_position(position_id)
    client = _client(position.account_id)
    hold = await orders.known_hold(position.account_id, position.symbol)
    plan = _plan(position, client, hold is not None and hold.state == orders.NO_STOP)
    quarantined = await orders.store.quarantined(position.account_id, position.symbol)
    live = (await live_stop_ids([position]))[position.id]
    left = await wait_left_seconds([i for i in quarantined if not i.order_id])
    return {
        "position_id": position.id, "symbol": position.symbol,
        "direction": position.direction, "has_stop_loss": live is not None,
        **plan,
        "close_confirm": f"CLOSE {short(position.symbol)}",
        "stop_confirm": f"STOP {short(position.symbol)}",
        "released_if_confirmed": [i.tag for i in quarantined],
        # An order resolved as never arrived, with no FYERS id and not in its book:
        # a stop-loss (never a close) may go beside it, on five conditions.
        "lost_orders": [{"tag": i.tag, "purpose": i.purpose, "sent_at": i.created_at.isoformat(),
                         "wait_minutes_left": round(left[i.tag] / 60, 1)}
                        for i in quarantined if not i.order_id],
        "lost_order_warning": LOST_ORDER_WARNING,
        "lost_order_confirm": lost_order_phrase(position.symbol),
        "manual_stops": await manual_stops(client, position.account_id, position.symbol,
                                           position.direction) if client is not None else None,
        "fyers": fyers_snapshot(client, position.symbol),
    }


async def _manual(position_id: int, body: ManualOrder, username: str, action: str):
    from backend.api.routes.paper_trading import (
        _close_live_position, _position_lock, _replace_protective_sl)
    word = "CLOSE" if action == "MANUAL_CLOSE" else "STOP"
    async with _position_lock, get_async_session() as session:
        position = (await session.execute(select(Position).where(
            Position.id == position_id, Position.status == "OPEN"))).scalars().first()
        if position is None:
            raise HTTPException(status_code=404, detail="No such open position")
        if body.confirm != f"{word} {short(position.symbol)}":
            raise HTTPException(status_code=400,
                                detail=f"Requires confirm='{word} {short(position.symbol)}'")
        client = _client(position.account_id)
        hold = await orders.known_hold(position.account_id, position.symbol)
        plan = _plan(position, client,        # read again, now
                     word == "STOP" and hold is not None and hold.state == orders.NO_STOP)
        if plan["problem"]:
            raise HTTPException(status_code=409, detail=plan["problem"])
        if plan["quantity"] != body.quantity:
            raise HTTPException(status_code=409, detail=(
                f"FYERS now has {plan['quantity']}, not the {body.quantity} you confirmed"))
        account_id, symbol = position.account_id, position.symbol
        busy = [i for i in await orders.store.unfinished(account_id, symbol)
                if i.purpose != orders.ENTRY and not (
                    i.status == orders.ACCEPTED and i.order_id == position.sl_order_id
                    and not orders.in_doubt(i))]
        if busy:
            raise HTTPException(status_code=409, detail=(
                f"{len(busy)} exit order(s) for {short(symbol)} aren't finished: resolve them"))
        if word == "STOP" and position.sl_order_id:
            raise HTTPException(status_code=409, detail="It has a stop-loss already")
        if word == "STOP":
            mine = await manual_stops(client, account_id, symbol, position.direction)
            if mine:
                raise HTTPException(status_code=409, detail=(
                    f"FYERS shows a stop-loss for {short(symbol)} that you placed yourself "
                    f"({mine[0]['id']}): this app doesn't touch it, and won't place another"))
        shown = fyers_snapshot(client, symbol)
        quarantined = await orders.store.quarantined(account_id, symbol)
        lost = []       # resolved as never arrived: FYERS never listed them
        for q in quarantined:
            # A held close is replaced only once FYERS POSITIVELY shows it
            # cancelled or rejected: cancelled first if need be, and confirmed.
            # Not being listed proves nothing; neither does a cancel's "ok".
            found = orders.find(client, q.tag)
            if isinstance(found, dict) and (found["status"] in orders.ORDER_LIVE
                                            or found["filled"]):
                raise HTTPException(status_code=409, detail=(
                    f"FYERS now shows order {q.tag}, resolved as not filled, as "
                    f"{'working' if found['status'] in orders.ORDER_LIVE else 'filled'}"))
            order_id = found["id"] if isinstance(found, dict) else q.order_id
            if orders.has_ended(found):
                ended = found
            elif order_id:
                ended = await orders.cancel_and_confirm(
                    client, account_id, order_id,
                    f"manual {word.lower()} by {username}: its held close {q.tag} goes first")
            elif found == orders.ABSENT and word == "STOP":
                lost.append(q)      # a stop-loss only, and only on five conditions
                continue
            elif found == orders.UNREADABLE:
                raise HTTPException(status_code=409, detail=(
                    f"FYERS' order book can't be read, so order {q.tag}, resolved as not "
                    f"filled, can't be ruled out: nothing is sent"))
            else:
                raise HTTPException(status_code=409, detail=(
                    f"Order {q.tag}, resolved as not filled, isn't in FYERS' order book and "
                    f"its FYERS order id isn't known, so it can't be cancelled or confirmed "
                    f"gone; it may still be working, and nothing is sent in its place. "
                    f"Check it in FYERS"))
            if ended is None:
                raise HTTPException(status_code=409, detail=(
                    f"FYERS doesn't show order {q.tag} ({order_id}) cancelled or rejected, "
                    f"even after a cancel; it may still be working, and nothing is sent in "
                    f"its place. Check it in FYERS"))
            if ended["filled"]:
                raise HTTPException(status_code=409, detail=(
                    f"FYERS shows order {q.tag}, resolved as not filled, filled "
                    f"{ended['filled']}: check the position in FYERS first"))
        if lost:
            problem = await never_arrived_problems(client, position, lost, body.lost_order_confirm)
            if problem:
                raise HTTPException(status_code=409, detail=problem)
        for q in quarantined:
            if q in lost:
                continue
            # FYERS has shown each of them ended.
            await orders.store.release(q.tag, f"FYERS shows it ended; released by {username} "
                                              f"for a manual {word.lower()}", session)
        for q in lost:
            # No close slot held any more (or a stop-loss couldn't be placed), but
            # the order is watched for good: see order_recovery._watch_lost.
            await orders.store.accept_lost(q.tag, session)
        await log_decision(session, action, f"{word.lower()} {plan['quantity']}", username,
                           shown, account_id=account_id, symbol=symbol,
                           detail={"position_id": position.id, "quantity": plan["quantity"],
                                   "released": [q.tag for q in quarantined if q not in lost],
                                   "never_arrived": [q.tag for q in lost],
                                   "never_arrived_confirmed": bool(lost) and (
                                       body.lost_order_confirm), "warning": (
                                       LOST_ORDER_WARNING if lost else None)})
        await session.commit()

        if word == "CLOSE":
            closed = await _close_live_position(client, position, "MANUAL_CLOSE", None,
                                                session)
            await session.commit()
            return {"closed": closed, "status": position.status}
        await _replace_protective_sl(client, position, quantity=plan["quantity"])
        if lost and not position.sl_order_id:
            for q in lost:      # no stop-loss went out: back to holding its slot
                await orders.store.reinstate_lost(q.tag, session)
        await session.commit()
        return {"stop_loss_order_id": position.sl_order_id}


@router.post("/positions/{position_id}/close")
async def manual_close(position_id: int, body: ManualOrder,
                       username: str = Depends(require_admin)):
    """Step 2: send one close for what FYERS holds. Still one close at a time."""
    try:
        return await _manual(position_id, body, username, "MANUAL_CLOSE")
    except orders.ActiveCloseExists as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/positions/{position_id}/stop")
async def manual_stop(position_id: int, body: ManualOrder,
                      username: str = Depends(require_admin)):
    """Step 2: place a stop-loss for a position that has none."""
    return await _manual(position_id, body, username, "MANUAL_STOP")


# --- LIVE TEST ORDER: 1 share, the whole cycle, real FYERS -----------------------


class LiveTestRequest(BaseModel):
    account_id: str
    symbol: str             # e.g. NSE:SBIN-EQ
    confirm: str            # "BUY 1 SBIN"


@router.post("/live-test")
async def live_test_order(body: LiveTestRequest, username: str = Depends(require_admin)):
    """Buy 1 share, confirm the fill, place and confirm its stop-loss, cancel
    it, sell the share and confirm. Needs ALLOW_LIVE_TRADING on the server."""
    from backend.services import live_test_order as test_order
    if body.confirm != f"BUY 1 {short(body.symbol)}":
        raise HTTPException(status_code=400,
                            detail=f"Requires confirm='BUY 1 {short(body.symbol)}'")
    try:
        return await test_order.run(_client(body.account_id), body.account_id, body.symbol,
                                    username)
    except test_order.TestOrderRefused as exc:
        raise HTTPException(status_code=409, detail=f"Nothing was sent: {exc}")
