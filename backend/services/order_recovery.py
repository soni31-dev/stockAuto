"""Finish what a lost connection or a crash left half done.

Runs at startup and every 20 seconds. The broker is the source of truth: for
each unfinished order (see orders.py) this looks in FYERS' order book, trade
book and positions, and then

* an entry that did fill gets its stop-loss and its Position row;
* a close or stop-loss that FYERS has becomes the position's standing exit
  order, which the next close cancels and accounts for first;
* a position the broker no longer holds is closed in our records.

It never sends an order again, and never takes "not listed" for an answer: an
order that FYERS doesn't show is UNKNOWN, and a position that FYERS doesn't
list (it lists closed ones with a quantity of 0) is not known to be closed.
What can't be found for ORDER_RECONCILE_SECONDS is left for the user.
"""

from __future__ import annotations

import logging
from dataclasses import fields

from sqlalchemy import select

from backend.core.config import get_settings
from backend.core.live_executor import LiveTradeRequest, protect_entry
from backend.database import get_async_session
from backend.models.position import Position
from backend.services import orders
from backend.services.critical_alert import send_critical_alert

logger = logging.getLogger(__name__)

# --- At startup ----------------------------------------------------------------


async def reconcile_account(client, account_id: str) -> bool:
    """Compare our open positions with the broker's. Sends nothing.

    Until this has succeeded once, the account sends no orders at all.
    """
    account_id = str(account_id)
    held = broker_positions(client)
    if held is None or orders.find(client, "-") == orders.UNREADABLE:
        return False
    try:
        async with get_async_session() as session:
            rows = (await session.execute(select(Position).where(
                Position.account_id == account_id, Position.status == "OPEN",
            ))).scalars().all()
    except Exception as exc:
        logger.error("Can't compare positions with the broker: %s", exc)
        return False
    for p in rows:
        ours = p.quantity if p.direction == "LONG" else -p.quantity
        theirs = held.get(p.symbol, 0)
        if ours != theirs:
            await send_critical_alert(
                f"reconcile:{account_id}:{p.symbol}",
                f"Account {account_id}: we have {ours} of {p.symbol}, FYERS has {theirs}. "
                f"Going by FYERS.")
    orders._ready.add(account_id)
    return True


def broker_positions(client) -> dict[str, int] | None:
    """Net quantity by symbol; None if it can't be read."""
    try:
        resp = client._fyers_model.positions()
        if not isinstance(resp, dict) or resp.get("s") != "ok":
            return None
        return {p["symbol"]: int(p.get("netQty", p.get("qty", 0)))
                for p in resp.get("netPositions") or [] if p.get("symbol")}
    except Exception as exc:
        logger.warning("Broker positions unreadable: %s", exc)
        return None


# --- Every 20 seconds --------------------------------------------------------


async def resolve_orders(clients: dict, context: str) -> None:
    await orders.replay_journal()
    for intent in await orders.store.expired():
        # A day order can't outlive its day.
        await orders.learn(intent, orders.RESOLVED, message="expired with its trading day")
    intents = await orders.store.unfinished()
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
    """Once the reconciliation window is over, it's up to the user."""
    if intent.age < get_settings().order_reconcile_seconds:
        logger.warning("%s: %s order %s for %s: %s",
                       context, intent.purpose, intent.tag, intent.symbol, why)
        return
    await send_critical_alert(
        f"order-unresolved:{intent.tag}",
        f"{context}: {intent.purpose} order for {intent.symbol} (account {intent.account_id}) "
        f"is unresolved — {why}. It is NOT sent again and {intent.symbol} takes no new trades. "
        f"Check FYERS, then press Resolve on the dashboard.")


async def _open_position(session, intent) -> Position | None:
    return (await session.execute(select(Position).where(
        Position.account_id == intent.account_id, Position.symbol == intent.symbol,
        Position.status == "OPEN",
    ).limit(1))).scalars().first()


async def _still_unfinished(intent) -> bool:
    return any(i.tag == intent.tag
               for i in await orders.store.unfinished(intent.account_id, intent.symbol))


def _is_linked(intent, position) -> bool:
    """A working stop-loss its position knows about: all is well."""
    return (intent.purpose == orders.STOP_LOSS and intent.status == orders.ACCEPTED
            and position is not None and position.sl_order_id == intent.order_id)


async def _resolve_exit(intent, client, context: str) -> None:
    from backend.api.routes.paper_trading import (
        _broker_net_qty, _close_live_position, _position_lock)
    async with _position_lock, get_async_session() as session:
        if not await _still_unfinished(intent):
            return      # settled while this waited for the lock
        position = await _open_position(session, intent)
        if _is_linked(intent, position):
            return
        settled = await settle_exit(client, intent, position, session)
        await session.commit()
        net = _broker_net_qty(client, intent.symbol)

        if position is None:
            if settled:
                await _cancel_leftover_stop(client, intent, net)
            else:
                await _alert(intent, context, "FYERS doesn't show it")
            return

        if net == 0:
            # Closed at the broker, whoever did it. Records it; sends nothing.
            found = orders.find(client, intent.tag)
            price = found["price"] if isinstance(found, dict) and found["filled"] else None
            await _close_live_position(client, position, "RECOVERED", price, session)
            if not settled:
                # It may still be on its way, with nothing left to close.
                await _alert(intent, context, "FYERS doesn't show it, though its position "
                                              "is closed")
            return
        if not settled:
            await _alert(intent, context, "FYERS doesn't show it")
        await _restore_stop(client, position, net)
        await session.commit()


async def _cancel_leftover_stop(client, intent, net) -> None:
    """A working stop-loss with nothing to protect could open a position.

    ``net`` is 0 only if FYERS says so; None if it doesn't list the symbol.
    """
    if intent.purpose != orders.STOP_LOSS or net != 0:
        return
    entry = await orders.store.get(intent.parent_tag) if intent.parent_tag else None
    if entry is not None and entry.status in orders.ACTIVE:
        return
    found = orders.find(client, intent.tag)
    if isinstance(found, dict) and found["status"] in orders.ORDER_LIVE:
        logger.warning("Cancelling leftover stop-loss %s for %s", found["id"], intent.symbol)
        await client.cancel_order(found["id"])


async def _restore_stop(client, position, net) -> None:
    """Give a position without a stop-loss a new one, if it surely has none."""
    from backend.api.routes.paper_trading import _replace_protective_sl
    if position.sl_order_id or not net or (net > 0) != (position.direction == "LONG"):
        return
    for other in await orders.store.unfinished(position.account_id, position.symbol):
        if other.purpose != orders.ENTRY:
            return      # there may be one already, or a close that would sell twice
    await _replace_protective_sl(client, position)


async def settle_exit(client, intent, position, session) -> bool:
    """Find out what became of a close or stop-loss order. False if unclear.

    The caller holds _position_lock and commits ``session``, which the changes
    to ``position`` and the order's status are both part of.
    """
    if _is_linked(intent, position):
        return True
    found = orders.find(client, intent.tag)
    if not isinstance(found, dict):
        if orders.never_sent(intent):
            await orders.learn(intent, orders.CANCELLED, message="never sent", session=session)
            return True
        # Not in the books, or they can't be read: either way, not known.
        if intent.status in (orders.CREATED, orders.SENDING):
            await orders.learn(intent, orders.UNKNOWN, session=session)
        return False

    async def mark(status):
        await orders.learn(intent, status, found["id"], found["message"], session)

    if found["status"] in orders.ORDER_DEAD and not found["filled"]:
        if position is not None and position.sl_order_id == found["id"]:
            position.sl_order_id = None
        await mark(orders.REJECTED)     # (or cancelled, if it had been accepted)
        return True

    if found["status"] in orders.ORDER_LIVE:
        if position is not None and position.sl_order_id not in (None, found["id"]):
            # Two exit orders could sell twice. Cancelling one can't hurt.
            logger.error("%s has two exit orders; cancelling %s", intent.symbol, found["id"])
            await mark(orders.ACCEPTED)
            await client.cancel_order(found["id"])
            return False
        if position is not None:
            position.sl_order_id = found["id"]
        await mark(orders.ACCEPTED)
        return True

    # It filled.
    if position is None:
        await mark(orders.FILLED)
    elif found["filled"] >= position.quantity:
        if position.sl_order_id in (None, found["id"]):
            position.sl_order_id = found["id"]      # the close books it from here
            await mark(orders.ACCEPTED)
        else:
            await mark(orders.FILLED)
    else:
        from backend.api.routes.paper_trading import _book_partial_exit
        _book_partial_exit(position, found["filled"], found["price"])
        if position.sl_order_id == found["id"]:
            position.sl_order_id = None
        await mark(orders.FILLED)
    return True


async def settle_position_exits(client, position, session) -> bool:
    """Before closing a position: account for every exit order it has had."""
    settled = True
    for intent in await orders.store.unfinished(position.account_id, position.symbol):
        # (The standing exit order is accounted for by the close itself.)
        if intent.purpose != orders.ENTRY and not (
                intent.status == orders.ACCEPTED and intent.order_id == position.sl_order_id):
            settled = await settle_exit(client, intent, position, session) and settled
    return settled


async def _resolve_entry(intent, client, context: str) -> None:
    from backend.api.routes.paper_trading import _broker_net_qty, _position_lock

    async with _position_lock, get_async_session() as session:
        if not await _still_unfinished(intent):
            return
        if await _open_position(session, intent) is not None:
            await orders.learn(intent, orders.FILLED)
            return

        known = {f.name for f in fields(LiveTradeRequest)}
        request = {k: v for k, v in (intent.request or {}).items() if k in known}
        sign = 1 if str(request.get("direction", "")).upper() == "LONG" else -1
        net = _broker_net_qty(client, intent.symbol)
        found = orders.find(client, intent.tag)

        if found == orders.ABSENT and net is not None and net * sign > 0 and request:
            # The books don't list it (yet), but the position is there.
            found = {"id": intent.order_id or "", "status": 2, "message": "",
                     "filled": min(abs(net), request["quantity"]), "price": 0.0}
        if not isinstance(found, dict):
            if orders.never_sent(intent):
                await orders.learn(intent, orders.CANCELLED, message="never sent")
                return
            if intent.status in (orders.CREATED, orders.SENDING):
                await orders.learn(intent, orders.UNKNOWN)
            await _alert(intent, context, "FYERS doesn't show it" if found == orders.ABSENT
                         else "the order book can't be read")
            return
        if found["status"] in orders.ORDER_LIVE:
            await orders.learn(intent, orders.ACCEPTED, found["id"])
            return      # not filled yet: look again in 20 seconds
        if not found["filled"]:
            await orders.learn(intent, orders.REJECTED, found["id"], found["message"])
            return
        await orders.learn(intent, orders.ACCEPTED, found["id"])

        # It filled. Is the position still there?
        if net is None:
            await _alert(intent, context, "it filled, but FYERS doesn't list the position")
            return
        if net * sign <= 0:
            await orders.note(intent.tag, orders.FILLED)
            await send_critical_alert(
                f"order-unresolved:{intent.tag}:flat",
                f"{context}: entry in {intent.symbol} (account {intent.account_id}) did fill, "
                f"and is closed again at the broker. It has no row in our records.")
            return

        # An emergency exit already on its way is left to finish.
        leaving = await orders.store.last_child(intent.tag, orders.CLOSE)
        if leaving is not None and leaving.may_exist:
            state = orders.find(client, leaving.tag)
            if not isinstance(state, dict) or state["status"] not in orders.ORDER_DEAD:
                await _alert(intent, context, "its emergency exit hasn't completed")
                return

        # A stop-loss that may exist is never placed a second time.
        request["quantity"] = min(found["filled"], abs(net))
        sl_order_id, place_stop = None, True
        stop = await orders.store.last_child(intent.tag, orders.STOP_LOSS)
        if stop is not None and stop.may_exist:
            state = orders.find(client, stop.tag)
            if not isinstance(state, dict):
                place_stop = False
            elif state["status"] in orders.ORDER_LIVE:
                sl_order_id = state["id"]
        result = await protect_entry(
            client, LiveTradeRequest(**request), session, intent.tag, found["id"],
            sl_order_id, place_stop=place_stop)
        await send_critical_alert(
            f"order-recovered:{intent.tag}",
            f"{context}: found an unrecorded live {request['direction']} position in "
            f"{intent.symbol} (account {intent.account_id}), qty {request['quantity']}; "
            + (f"protecting it FAILED ({result.error_code}). Check FYERS now."
               if not result.success else
               "it is now being managed, and has a stop-loss." if result.sl_order_id else
               "it is now being managed, but its STOP-LOSS IS UNCONFIRMED. Check FYERS now."))


# --- The user resolves one ----------------------------------------------------


async def resolve_by_user(intent, client, arrived: bool, username: str) -> None:
    """What the user found out about an order FYERS never confirmed.

    Raises ValueError if FYERS itself says otherwise.
    """
    if client is not None and isinstance(orders.find(client, intent.tag), dict):
        raise ValueError("FYERS does list this order, so it is being handled automatically")
    await orders.learn(
        intent, orders.RESOLVED,
        message=f"resolved by {username}: {'it reached FYERS' if arrived else 'never arrived'}")
    logger.warning("Order %s (%s %s) resolved by %s: arrived=%s",
                   intent.tag, intent.purpose, intent.symbol, username, arrived)
    if client is None or arrived:
        return
    # It isn't there, so a position it left without a stop-loss gets one.
    from backend.api.routes.paper_trading import _broker_net_qty, _position_lock
    async with _position_lock, get_async_session() as session:
        position = await _open_position(session, intent)
        if position is not None:
            await _restore_stop(client, position, _broker_net_qty(client, intent.symbol))
            await session.commit()


# --- Positions at the broker that aren't in our records ------------------------


async def close_orphan(client, account_id: str, position: dict, context: str) -> bool:
    """Close one, unless something else may already be closing it."""
    symbol = position.get("symbol", "UNKNOWN")
    net = int(position.get("netQty", 0))
    if not net:
        return False

    async def leave(why: str) -> bool:
        await send_critical_alert(
            f"orphan:{account_id}:{symbol}",
            f"{context}: {symbol} (account {account_id}) is open at the broker but not in our "
            f"records, and NOT closing it automatically: {why}. Check FYERS now.")
        return False

    if await orders.is_blocked(account_id, symbol):
        return await leave("one of its orders is unresolved")
    try:
        book = client._fyers_model.orderbook()
        if not isinstance(book, dict) or book.get("s") != "ok":
            return await leave("the order book can't be read")
        working = [o for o in book.get("orderBook") or []
                   if o.get("symbol") == symbol and o.get("status") in orders.ORDER_LIVE]
    except Exception as exc:
        return await leave(f"the order book can't be read ({exc})")
    if any(not str(o.get("orderTag") or "").startswith("1:SA") for o in working):
        return await leave("someone else has an order working in it")

    # Saved before its stop-loss is touched: if that fails, the stop stays.
    payload = {
        "symbol": symbol, "qty": abs(net), "type": 2, "side": -1 if net > 0 else 1,
        "productType": position.get("productType") or "INTRADAY",
        "limitPrice": 0, "stopPrice": 0, "validity": "DAY", "disclosedQty": 0,
        "offlineOrder": False,
    }
    tag = None
    try:
        tag = await orders.prepare(account_id, payload, orders.CLOSE)
        with orders.in_progress(tag):
            return await _close_orphan(client, account_id, symbol, net, payload, tag, working,
                                       context, leave)
    except Exception as exc:
        return await leave(f"the close could not be prepared or sent ({exc})")
    finally:
        await orders.withdraw(tag)      # unless it was sent


async def _close_orphan(client, account_id, symbol, net, payload, tag, working, context,
                        leave) -> bool:
    for o in working:
        if not (await client.cancel_order(str(o.get("id")))).success:
            return await leave("its stop-loss can't be cancelled")

    # Again after cancelling: one of those may have just filled.
    now = (broker_positions(client) or {}).get(symbol)
    if now is None or (now and (now > 0) != (net > 0)):
        return await leave("its position can't be confirmed, and its stop-loss is cancelled"
                           if working else "its position can't be confirmed")
    if not now:
        return True
    payload["qty"] = abs(now)
    resp = await orders.send(client, account_id, payload, orders.CLOSE, tag=tag, prepared=True)
    if resp.success:
        logger.warning("%s: closing orphan %s, order %s", context, symbol, resp.order_id)
        return True
    return await leave(f"the close did not go through ({resp.message})")


async def sweep_account(client, account_id: str) -> None:
    """Kill switch: close everything at the broker that we have no row for."""
    async with get_async_session() as session:
        ours = set((await session.execute(select(Position.symbol).where(
            Position.account_id == account_id, Position.status == "OPEN"))).scalars())
    resp = client._fyers_model.positions()
    if not isinstance(resp, dict) or resp.get("s") != "ok":
        await send_critical_alert(
            f"kill-switch-sweep:{account_id}",
            f"KILL SWITCH: account {account_id}'s positions can't be read. Check FYERS now.")
        return
    for position in resp.get("netPositions") or []:
        # One of ours that's still open was refused by its own close, with an alert.
        if position.get("symbol") not in ours:
            await close_orphan(client, account_id, position, "KILL SWITCH")
