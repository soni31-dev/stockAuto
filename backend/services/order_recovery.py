"""Finish what a lost connection or a crash left half done.

Runs at startup and every 20 seconds. For each order in an unresolved state
(see orders.py) it asks FYERS' order book what happened, and then:

* an entry that did fill gets its stop-loss and its Position row;
* a close or stop-loss that was accepted becomes the position's standing exit
  order, which the next close cancels and accounts for first;
* an order FYERS never had is written off, and an unprotected position gets
  its stop-loss back.

While the order book can't be read, nothing is sent.
"""

from __future__ import annotations

import logging
from dataclasses import fields

from sqlalchemy import select

from backend.core.live_executor import LiveTradeRequest, protect_entry
from backend.database import get_async_session
from backend.models.position import Position
from backend.services import orders
from backend.services.critical_alert import send_critical_alert

logger = logging.getLogger(__name__)

# An order this young may simply not be in the book yet.
MIN_AGE_TO_WRITE_OFF = 15.0


async def resolve_orders(clients: dict, context: str) -> None:
    intents = await orders.store.unresolved()
    # Exits first: whether an entry still needs protecting depends on them.
    for intent in sorted(intents, key=lambda i: i.purpose == orders.ENTRY):
        if orders.being_placed(intent.tag) or orders.being_placed(intent.parent_tag):
            continue
        client = clients.get(intent.account_id)
        try:
            if client is None:
                await _alert(intent, context, "its account isn't connected to FYERS")
            elif intent.purpose == orders.ENTRY:
                await _resolve_entry(intent, client, context)
            else:
                await _resolve_exit(intent, client, context)
        except Exception as exc:
            await _alert(intent, context, f"checking it failed: {exc}")


async def _alert(intent, context: str, why: str) -> None:
    await send_critical_alert(
        f"order-unresolved:{intent.tag}",
        f"{context}: {intent.purpose} order for {intent.symbol} (account {intent.account_id}) "
        f"is unresolved — {why}. No new trades in {intent.symbol}. Check it in FYERS.")


async def _open_position(session, intent) -> Position | None:
    return (await session.execute(select(Position).where(
        Position.account_id == intent.account_id, Position.symbol == intent.symbol,
        Position.status == "OPEN",
    ).limit(1))).scalars().first()


async def _still_unresolved(intent) -> bool:
    return any(i.tag == intent.tag
               for i in await orders.store.unresolved(intent.account_id, intent.symbol))


async def _resolve_exit(intent, client, context: str) -> None:
    from backend.api.routes.paper_trading import (
        _broker_net_qty, _position_lock, _replace_protective_sl)
    async with _position_lock, get_async_session() as session:
        if not await _still_unresolved(intent):
            return      # settled while this waited for the lock
        position = await _open_position(session, intent)
        if position is None:
            # Nothing of ours to attach it to; if it belongs to an entry,
            # resolving that entry picks it up by its parent tag.
            await settle_exit(client, intent)
            return
        if not await settle_exit(client, intent, position):
            await _alert(intent, context, "the order book can't confirm it")
        elif position.sl_order_id is None:
            net = _broker_net_qty(client, intent.symbol)
            if net and (net > 0) == (position.direction == "LONG"):
                await _replace_protective_sl(client, position)
        await session.commit()


async def settle_exit(client, intent, position=None) -> bool:
    """Find out what became of a close or stop-loss order. False if unclear.

    The caller holds _position_lock and commits ``position``.
    """
    found = orders.find(client, intent.tag)
    if found == orders.UNREADABLE:
        return False
    if found == orders.ABSENT:
        if intent.age < MIN_AGE_TO_WRITE_OFF:
            return False
        logger.warning("Order %s for %s never reached FYERS", intent.tag, intent.symbol)
        await orders.store.mark(intent.tag, orders.NOT_PLACED)
        return True

    if found["status"] in orders.ORDER_DEAD and not found["filled"]:
        await orders.store.mark(intent.tag, orders.REJECTED, found["id"], found["message"])
        return True
    if position is not None:
        if position.sl_order_id and position.sl_order_id != found["id"]:
            return False    # two exit orders at once: a person has to look
        if found["status"] in orders.ORDER_LIVE or found["filled"] >= position.quantity:
            # Standing exit order: the next close accounts for it.
            position.sl_order_id = found["id"]
        else:
            from backend.api.routes.paper_trading import _book_partial_exit
            _book_partial_exit(position, found["filled"], found["price"])
    await orders.store.mark(intent.tag, orders.PLACED, found["id"])
    return True


async def settle_position_exits(client, position) -> bool:
    """Before closing a position: settle any exit order still in doubt."""
    for intent in await orders.store.unresolved(position.account_id, position.symbol):
        if intent.purpose != orders.ENTRY and not await settle_exit(client, intent, position):
            return False
    return True


async def _resolve_entry(intent, client, context: str) -> None:
    from backend.api.routes.paper_trading import _broker_net_qty, _position_lock

    async with _position_lock, get_async_session() as session:
        if not await _still_unresolved(intent):
            return
        if await _open_position(session, intent) is not None:
            await orders.store.mark(intent.tag, orders.DONE)
            return

        found = orders.find(client, intent.tag)
        if found == orders.UNREADABLE:
            await _alert(intent, context, "the order book can't be read")
            return
        if found == orders.ABSENT:
            if intent.status == orders.PLACED:
                await _alert(intent, context, "FYERS accepted it but doesn't list it")
            elif intent.age >= MIN_AGE_TO_WRITE_OFF:
                logger.warning("%s: entry %s for %s never reached FYERS",
                               context, intent.tag, intent.symbol)
                await orders.store.mark(intent.tag, orders.NOT_PLACED)
            return
        if found["status"] in orders.ORDER_LIVE:
            return      # not filled yet: look again in 20 seconds
        if not found["filled"]:
            await orders.store.mark(intent.tag, orders.REJECTED, found["id"], found["message"])
            return

        # It filled. Is the position still there?
        known = {f.name for f in fields(LiveTradeRequest)}
        request = {k: v for k, v in (intent.request or {}).items() if k in known}
        sign = 1 if request["direction"].upper() == "LONG" else -1
        net = _broker_net_qty(client, intent.symbol)
        if net is None:
            await _alert(intent, context, "the broker's positions can't be read")
            return
        if net * sign <= 0:
            await orders.store.mark(intent.tag, orders.DONE)
            await send_critical_alert(
                f"order-unresolved:{intent.tag}:flat",
                f"{context}: entry in {intent.symbol} (account {intent.account_id}) did fill, "
                f"and is closed again at the broker. It has no row in our records.")
            return

        # An emergency exit already on its way is left to finish.
        leaving = await orders.store.last_child(intent.tag, orders.CLOSE)
        if leaving is not None and leaving.status not in (orders.REJECTED, orders.NOT_PLACED):
            state = orders.find(client, leaving.tag)
            if not isinstance(state, dict) or state["status"] not in orders.ORDER_DEAD:
                await _alert(intent, context, "its emergency exit hasn't completed")
                return

        request["quantity"] = min(found["filled"], abs(net))
        sl_order_id = None
        stop = await orders.store.last_child(intent.tag, orders.STOP_LOSS)
        if stop is not None and stop.status not in (orders.REJECTED, orders.NOT_PLACED):
            state = orders.find(client, stop.tag)
            if state == orders.UNREADABLE:
                await _alert(intent, context, "its stop-loss order can't be checked")
                return
            if isinstance(state, dict) and state["status"] in orders.ORDER_LIVE:
                sl_order_id = state["id"]
        result = await protect_entry(client, LiveTradeRequest(**request), session,
                                     intent.tag, found["id"], sl_order_id)
        await send_critical_alert(
            f"order-recovered:{intent.tag}",
            f"{context}: found an unrecorded live {request['direction']} position in "
            f"{intent.symbol} (account {intent.account_id}), qty {request['quantity']}; "
            + ("it now has a stop-loss and is being managed." if result.success
               else f"protecting it FAILED ({result.error_code}). Check FYERS now."))
