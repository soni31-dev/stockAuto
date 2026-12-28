"""The LIVE TEST ORDER: one share, the whole order cycle, against real FYERS.

Buy 1 share at market, confirm the fill, place its stop-loss and confirm it
is working, tighten it by one tick (orders.modify_stop) and confirm FYERS shows
the new trigger, record the position, close it the way every live position is
closed (cancel the stop, confirmed, then sell), and check FYERS shows it flat.
Every order goes through orders.send, so each one is saved, tagged and journaled
before it is sent, exactly as a real trade's are. The admin's test is the one
entry the dashboard's live-trading switch does not stop; the server permission
and the kill switches do.

If a step fails after the share was bought, the share is recorded as a live
position (with its stop-loss if it has one) so that the system manages it and
the dashboard shows it; nothing more is sent automatically.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import asdict, replace
from decimal import Decimal

from sqlalchemy import select

from backend.core.live_executor import (
    LiveTradeRequest, _build_entry_order, _build_sl_order, protect_entry, with_exit_profile,
)
from backend.core.tick_size import tick_for
from backend.database import get_async_session
from backend.models.position import Position
from backend.services import orders
from backend.services.critical_alert import send_critical_alert
from backend.services.order_recovery import (
    broker_positions, log_decision, position_row)

logger = logging.getLogger(__name__)

POLL_SECONDS = 1.0
POLLS = 20
STOP_BELOW = 0.02       # the stop-loss trigger, 2% under the fill


class TestOrderRefused(Exception):
    """Nothing was sent."""


async def _wait_for(client, tag: str, done) -> dict | str:
    """Poll FYERS for this order until ``done(found)``, or give up."""
    found: dict | str = orders.ABSENT
    for _ in range(POLLS):
        found = orders.find(client, tag)
        if isinstance(found, dict) and done(found):
            return found
        await asyncio.sleep(POLL_SECONDS)
    return found


def _filled(found) -> bool:
    return found["filled"] >= 1 or found["status"] in orders.ORDER_DEAD


async def run(client, account_id: str, symbol: str, username: str) -> dict:
    account_id = str(account_id)
    why = await orders.new_orders_blocked(account_id, dashboard_switch=False)
    if why:
        raise TestOrderRefused(why)
    if client is None or getattr(client, "_fyers_model", None) is None:
        raise TestOrderRefused("the account isn't connected to FYERS")
    if await orders.is_blocked(account_id, symbol):
        raise TestOrderRefused(f"{symbol} has an unresolved order")
    async with get_async_session() as s:
        if (await s.execute(select(Position.id).where(
                Position.account_id == account_id, Position.symbol == symbol,
                Position.status == "OPEN"))).first():
            raise TestOrderRefused(f"{symbol} already has an open position")
    held = broker_positions(client)
    if held is None:
        raise TestOrderRefused("FYERS' positions can't be read")
    if held.get(symbol, 0):
        raise TestOrderRefused(f"FYERS already holds {held[symbol]} of {symbol}")
    # Like every new entry: not before today's snapshot of what the account carried in exists.
    if not await orders.ensure_snapshot(client, account_id):
        raise TestOrderRefused("today's snapshot of what the account carried in is not taken "
                               "yet (FYERS' positions or trade book can't be read)")

    steps: list[dict] = []

    def step(name: str, ok: bool, **info) -> bool:
        steps.append({"step": name, "ok": ok, **info})
        logger.warning("LIVE TEST ORDER %s %s: %s %s", symbol, name,
                       "ok" if ok else "FAILED", info)
        return ok

    request = await with_exit_profile(LiveTradeRequest(
        account_id=account_id, symbol=symbol, timeframe="TEST", direction="LONG",
        quantity=1, entry_price=0.0, stop_loss_price=0.0, pattern_name="LIVE TEST ORDER",
        confidence_score=0, partial_exit_1r=False, stop_pct=STOP_BELOW))
    entry_payload = _build_entry_order(request)
    entry_tag = await orders.prepare(account_id, entry_payload, orders.ENTRY,
                                     request=asdict(request))
    bought = price = sl_id = None
    recorded = False        # it has its position row
    with orders.in_progress(entry_tag):
        try:
            bought, price, sl_id, recorded = await _cycle(
                client, account_id, symbol, request, entry_payload, entry_tag, step)
        except Exception as exc:
            step("unexpected error", False, message=str(exc))
        passed = all(s["ok"] for s in steps)
        if bought and not passed:
            # Hand the share to the system to manage, with whatever stop it has.
            if not recorded:
                async with get_async_session() as s:
                    await protect_entry(
                        client, _filled_at(request, price), s, entry_tag, bought,
                        sl_order_id=sl_id, place_stop=False)
            await send_critical_alert(
                f"test-order:{entry_tag}",
                f"LIVE TEST ORDER for {symbol} (account {account_id}) FAILED after buying 1 "
                f"share; it is now an open position "
                f"{'with' if sl_id else 'with NO'} stop-loss. Check FYERS.")
        elif any(s["step"] == "sell filled" and s["ok"] for s in steps):
            await orders.note(entry_tag, orders.FILLED)     # bought, and sold again
    async with get_async_session() as s:
        await log_decision(s, "TEST_ORDER", "passed" if passed else "failed", username,
                           None, account_id=account_id, symbol=symbol,
                           detail={"entry_tag": entry_tag, "steps": steps})
        await s.commit()
    return {"passed": passed, "symbol": symbol, "steps": steps}


def _filled_at(request: LiveTradeRequest, price: float) -> LiveTradeRequest:
    return replace(request, entry_price=price, stop_loss_price=price * (1 - STOP_BELOW))


async def _cycle(client, account_id, symbol, request, entry_payload, entry_tag, step):
    """Returns (entry order id if the share is still ours, fill price, working stop-loss id,
    whether it has its position row)."""
    resp = await orders.send(client, account_id, entry_payload, orders.ENTRY,
                             tag=entry_tag, prepared=True, test_order=True)
    if not step("buy 1 at market", resp.success, tag=entry_tag, order_id=resp.order_id,
                message=resp.message):
        return None, None, None, False
    found = await _wait_for(client, entry_tag, _filled)
    if not step("buy filled", isinstance(found, dict) and found["filled"] >= 1,
                found=found if isinstance(found, dict) else str(found)):
        if isinstance(found, dict) and found["status"] in orders.ORDER_LIVE:
            await orders.cancel(client, account_id, found["id"], "test order: buy didn't fill")
        return None, None, None, False
    bought, price = found["id"], found["price"]

    stop = _filled_at(request, price)
    sl_payload = _build_sl_order(stop)
    sl_tag = await orders.prepare(account_id, sl_payload, orders.STOP_LOSS, parent=entry_tag)
    await orders.wait_until_held(client, account_id, symbol, 1, sl_payload["qty"])
    resp = await orders.send_stop(client, account_id, sl_payload,
                                  tag=sl_tag, prepared=True)
    if not step("stop-loss placed", resp.success, tag=sl_tag, order_id=resp.order_id,
                trigger=sl_payload["stopPrice"], message=resp.message):
        return bought, price, None, False
    found = await _wait_for(client, sl_tag, lambda f: f["status"] in orders.ORDER_LIVE)
    live = isinstance(found, dict) and found["status"] in orders.ORDER_LIVE
    # FYERS may hold our SL-M as a stop-limit with a limit below the trigger. That is
    # a working stop-loss as long as it has the same trigger and quantity and its
    # limit is on the protective side; FYERS' actual type and limit are recorded.
    shown_stop = orders.stop_row(client, found["id"]) if live else None
    protects, how = (orders.stop_protects(shown_stop, sl_payload["stopPrice"], 1,
                                          sl_payload["side"])
                     if isinstance(shown_stop, orders.StopRow)
                     else (False, "FYERS' order book doesn't show it"))
    if not step("stop-loss working", live and protects,
                found=found if isinstance(found, dict) else str(found),
                fyers_shows=(shown_stop.describe() if isinstance(shown_stop, orders.StopRow)
                             else None),
                fyers_type=shown_stop.type if isinstance(shown_stop, orders.StopRow) else None,
                fyers_limit=shown_stop.limit if isinstance(shown_stop, orders.StopRow) else None,
                message=how):
        return bought, price, (found["id"] if live else None), False
    sl_id = found["id"]

    # Tighten it by one tick, through the only code that may (orders.modify_stop),
    # and confirm FYERS shows the new trigger. If that fails the original stop
    # stays, and the failure is reported; the cycle goes on with it.
    trigger = sl_payload["stopPrice"]
    tighter_by_a_tick = float(Decimal(str(trigger)) + tick_for(symbol, price))
    change = await orders.modify_stop(client, account_id, sl_id, tighter_by_a_tick)
    shown = None
    if change.success:
        for _ in range(POLLS):
            shown = orders.shown_trigger(client, sl_id)
            if isinstance(shown, float) and abs(shown - tighter_by_a_tick) < 1e-6:
                break
            await asyncio.sleep(POLL_SECONDS)
    tightened = change.success and isinstance(shown, float) and abs(
        shown - tighter_by_a_tick) < 1e-6
    step("stop-loss tightened by one tick", tightened, order_id=sl_id, was=trigger,
         wanted=tighter_by_a_tick, fyers_shows=shown if isinstance(shown, float) else None,
         message=("FYERS shows the new trigger" if tightened else
                  f"the change failed ({change.message}); the original stop-loss "
                  f"({trigger}) is kept" if not change.success else
                  f"FYERS shows {shown!r}, not {tighter_by_a_tick}"))
    after = orders.stop_row(client, sl_id)       # FYERS recomputes the limit on a move
    if isinstance(after, orders.StopRow):
        logger.warning("LIVE TEST ORDER %s stop-loss after the move: FYERS shows %s, "
                       "trigger %g", symbol, after.describe(), after.trigger)
    if tightened:
        trigger = tighter_by_a_tick
    elif change.unknown and isinstance(shown, float):
        trigger = max(trigger, shown)       # whatever FYERS shows is what it has

    # From here it is an ordinary live position, closed the way every one is.
    async with get_async_session() as session:
        recorded = await protect_entry(
            client, stop, session, entry_tag, bought, sl_order_id=sl_id, place_stop=False)
    if not recorded.success:
        step("position recorded", False, message=recorded.error_message)
        return bought, price, sl_id, False
    from backend.api.routes import paper_trading as pt
    async with pt._position_lock, get_async_session() as session:
        position = await session.get(Position, recorded.position_id)
        position.sl_price = trigger
        await session.commit()
        closed = await pt._close_live_position(client, position, "TEST_ORDER", None, session)
        await session.commit()
        left_stop = position.sl_order_id

    old = orders.order_by_id(client, sl_id)
    old = old if isinstance(old, dict) else None
    if old is not None and old["filled"]:
        step("stop-loss cancelled", False, message="it filled instead: the share is sold",
             found=old)
        return None, price, None, True
    step("stop-loss cancelled", old is not None and old["status"] in orders.ORDER_DEAD,
         found=old or "not shown ended")
    close = await orders.store.last_close(recorded.position_id)
    sold = orders.find(client, close.tag) if close is not None else orders.ABSENT
    sold = sold if isinstance(sold, dict) else None
    step("sell 1 at market", sold is not None, tag=close.tag if close else None,
         order_id=sold["id"] if sold else None,
         message=sold["message"] if sold else "FYERS shows no sell; see the alerts")
    if not closed or sold is None:
        if sold is not None:
            step("sell filled", False, found=sold)
        if closed:      # found already sold (by hand, say): nothing is open or to protect
            return None, price, None, True
        # Only what FYERS shows working is a stop-loss: not an unfilled sell's id.
        row = orders.stop_row(client, left_stop) if left_stop else None
        working = (left_stop if isinstance(row, orders.StopRow) and row.working
                   and row.trigger else None)
        if working and working != sl_id:
            step("stop-loss put back", True, order_id=working)
        return bought, price, working, True
    if not step("sell filled", sold["filled"] >= 1, found=sold):
        return bought, price, None, True

    await _check_flat(client, symbol, step, bought, sold["id"])
    return None, price, None, True      # sold: nothing left to manage


async def _check_flat(client, symbol: str, step, bought_id: str, sold_id: str) -> None:
    """FYERS' positions can trail its order book by a moment: ask again, for up to
    POLLS tries. Flat is positive evidence only: the symbol's row shows net 0, or FYERS
    lists NO row for it and its trade book shows this order's buy and its sell filled
    for the same quantity. A row still showing shares is never flat, and neither is a
    missing row with nothing to show for it; either fails, with the raw data."""
    row, fills = None, None
    for _ in range(POLLS):
        row = position_row(client, symbol)
        if row == {}:       # FYERS lists no position for the symbol
            fills = orders.traded_quantities(client, [bought_id, sold_id])
            if fills and fills[str(bought_id)] > 0 \
                    and fills[str(bought_id)] == fills[str(sold_id)]:
                step("FYERS shows it flat", True, fyers_quantity=None, fyers_row=row,
                     trade_book=fills, message=(
                         f"FYERS lists no position, and its trade book shows "
                         f"{fills[str(bought_id)]} bought and sold"))
                return
        elif row and _row_net(row) == 0:
            step("FYERS shows it flat", True, fyers_quantity=0, fyers_row=row)
            return
        await asyncio.sleep(POLL_SECONDS)
    held = _row_net(row) if row else None
    step("FYERS shows it flat", False, fyers_quantity=held, fyers_row=row, trade_book=fills,
         message=("FYERS' positions can't be read" if row is None else
                  "FYERS lists no position, and its trade book doesn't show the buy and the "
                  "sell filled for the same quantity" if row == {} else
                  "FYERS' position has no quantity" if held is None else
                  f"FYERS still shows {held}"))


def _row_net(row: dict) -> int | None:
    """The signed quantity of a FYERS positions row; None if it has neither field."""
    for field in ("netQty", "qty"):
        if row.get(field) is not None:
            return int(row[field])
    return None
