"""The LIVE TEST ORDER: one share, the whole order cycle, against real FYERS.

Buy 1 share at market, confirm the fill, place its stop-loss and confirm it
is working, cancel it and confirm that, sell the share at market and confirm
the fill, and check FYERS shows the position flat. Every order goes through
orders.send, so each one is saved, tagged and journaled before it is sent,
exactly as a real trade's are.

If a step fails after the share was bought, the share is recorded as a live
position (with its stop-loss if it has one) so that the system manages it and
the dashboard shows it; nothing more is sent automatically.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import asdict

from sqlalchemy import select

from backend.core.live_executor import (
    LiveTradeRequest, _build_entry_order, _build_exit_order, _build_sl_order, protect_entry,
)
from backend.database import get_async_session
from backend.models.position import Position
from backend.services import orders
from backend.services.critical_alert import send_critical_alert
from backend.services.order_recovery import broker_positions, log_decision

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
    why = orders.new_orders_blocked(account_id)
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

    steps: list[dict] = []

    def step(name: str, ok: bool, **info) -> bool:
        steps.append({"step": name, "ok": ok, **info})
        logger.warning("LIVE TEST ORDER %s %s: %s %s", symbol, name,
                       "ok" if ok else "FAILED", info)
        return ok

    request = LiveTradeRequest(
        account_id=account_id, symbol=symbol, timeframe="TEST", direction="LONG",
        quantity=1, entry_price=0.0, stop_loss_price=0.0, pattern_name="LIVE TEST ORDER",
        confidence_score=0)
    entry_payload = _build_entry_order(request)
    entry_tag = await orders.prepare(account_id, entry_payload, orders.ENTRY,
                                     request=asdict(request))
    bought = price = sl_id = None
    with orders.in_progress(entry_tag):
        try:
            bought, price, sl_id = await _cycle(
                client, account_id, symbol, request, entry_payload, entry_tag, step)
        except Exception as exc:
            step("unexpected error", False, message=str(exc))
        passed = all(s["ok"] for s in steps)
        if bought and not passed:
            # Hand the share to the system to manage, with whatever stop it has.
            request = LiveTradeRequest(**{**asdict(request), "entry_price": price,
                                          "stop_loss_price": price * (1 - STOP_BELOW)})
            async with get_async_session() as s:
                await protect_entry(client, request, s, entry_tag, bought,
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


async def _cycle(client, account_id, symbol, request, entry_payload, entry_tag, step):
    """Returns (entry order id if it bought, fill price, working stop-loss id)."""
    resp = await orders.send(client, account_id, entry_payload, orders.ENTRY,
                             tag=entry_tag, prepared=True)
    if not step("buy 1 at market", resp.success, tag=entry_tag, order_id=resp.order_id,
                message=resp.message):
        return None, None, None
    found = await _wait_for(client, entry_tag, _filled)
    if not step("buy filled", isinstance(found, dict) and found["filled"] >= 1,
                found=found if isinstance(found, dict) else str(found)):
        if isinstance(found, dict) and found["status"] in orders.ORDER_LIVE:
            await orders.cancel(client, account_id, found["id"], "test order: buy didn't fill")
        return None, None, None
    bought, price = found["id"], found["price"]

    stop = LiveTradeRequest(**{**asdict(request), "entry_price": price,
                               "stop_loss_price": price * (1 - STOP_BELOW)})
    sl_payload = _build_sl_order(stop)
    sl_tag = await orders.prepare(account_id, sl_payload, orders.STOP_LOSS, parent=entry_tag)
    resp = await orders.send(client, account_id, sl_payload, orders.STOP_LOSS,
                             tag=sl_tag, prepared=True)
    if not step("stop-loss placed", resp.success, tag=sl_tag, order_id=resp.order_id,
                trigger=sl_payload["stopPrice"], message=resp.message):
        return bought, price, None
    found = await _wait_for(client, sl_tag, lambda f: f["status"] in orders.ORDER_LIVE)
    if not step("stop-loss working", isinstance(found, dict)
                and found["status"] in orders.ORDER_LIVE,
                found=found if isinstance(found, dict) else str(found)):
        return bought, price, None
    sl_id = found["id"]

    cancel = await orders.cancel(client, account_id, sl_id, "test order: cancel its stop-loss")
    found = await _wait_for(client, sl_tag, lambda f: f["status"] in orders.ORDER_DEAD
                            or f["filled"])
    gone = isinstance(found, dict) and found["status"] in orders.ORDER_DEAD \
        and not found["filled"]
    if not step("stop-loss cancelled", gone, message=cancel.message,
                found=found if isinstance(found, dict) else str(found)):
        return bought, price, sl_id
    await orders.note(sl_tag, orders.CANCELLED, sl_id)

    exit_payload = _build_exit_order(stop)
    close_tag = await orders.prepare(account_id, exit_payload, orders.CLOSE, parent=entry_tag)
    resp = await orders.send(client, account_id, exit_payload, orders.CLOSE,
                             tag=close_tag, prepared=True)
    if not step("sell 1 at market", resp.success, tag=close_tag, order_id=resp.order_id,
                message=resp.message):
        return bought, price, None
    found = await _wait_for(client, close_tag, _filled)
    if not step("sell filled", isinstance(found, dict) and found["filled"] >= 1,
                found=found if isinstance(found, dict) else str(found)):
        return bought, price, None
    await orders.note(close_tag, orders.FILLED, found["id"])

    net = (broker_positions(client) or {}).get(symbol)
    step("FYERS shows it flat", net == 0, fyers_quantity=net)
    return None, price, None        # sold: nothing left to manage
