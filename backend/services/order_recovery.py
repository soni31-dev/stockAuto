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
import math
import re
from dataclasses import fields
from datetime import datetime, timezone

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


# What of a FYERS position row is logged: numbers and names only.
POSITION_LOG_FIELDS = ("symbol", "netQty", "qty", "buyQty", "sellQty", "side", "productType")


def position_row(client, symbol: str) -> dict | None:
    """FYERS' raw positions row for ``symbol`` (its logged fields only); {} if FYERS
    lists none (flat); None if it can't be read."""
    try:
        resp = client._fyers_model.positions()
        if not isinstance(resp, dict) or resp.get("s") != "ok":
            return None
        for p in resp.get("netPositions") or []:
            if p.get("symbol") == symbol:
                return {k: p[k] for k in POSITION_LOG_FIELDS if k in p}
        return {}
    except Exception as exc:
        logger.warning("Broker positions unreadable: %s", exc)
        return None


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
    try:
        await orders.replay_journal()
    except Exception as exc:
        logger.error("Order journal replay failed: %s", exc)
    for intent in await orders.store.expired():
        # A day order can't outlive its day.
        if intent.status in orders.ACTIVE:
            await orders.learn(intent, orders.RESOLVED, message="expired with its trading day")
        if intent.quarantined:
            await orders.store.release(intent.tag, "expired with its trading day")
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
    for intent in await orders.store.quarantined():
        client = clients.get(intent.account_id)
        if client is not None:
            try:
                await _watch_quarantined(intent, client, context)
            except Exception as exc:
                logger.error("Checking quarantined order %s failed: %s", intent.tag, exc)
    for intent in await orders.store.lost_watched():
        client = clients.get(intent.account_id)
        if client is not None:
            try:
                await _watch_lost(intent, client, context)
            except Exception as exc:
                logger.error("Watching lost order %s failed: %s", intent.tag, exc)
    try:
        await alert_unprotected(context)
    except Exception as exc:
        logger.error("Checking for positions without a stop-loss failed: %s", exc)


async def _watch_quarantined(intent, client, context: str) -> None:
    """The user said it did not fill. FYERS may yet show otherwise.

    Releases its close slot only once FYERS shows that very order cancelled
    or rejected (or, in finish_order, filled and accounted for).
    """
    from backend.api.routes.paper_trading import (
        _broker_net_qty, _close_live_position, _position_lock)
    found = orders.find(client, intent.tag)
    if not isinstance(found, dict):
        return      # still not shown: still may be working
    if found["status"] in orders.ORDER_DEAD and not found["filled"]:
        await orders.store.release(intent.tag, f"FYERS shows it {found['message'] or 'ended'}")
        return
    late = (f"{context}: the {intent.purpose} order for {intent.symbol} (account "
            f"{intent.account_id}) that was resolved as NOT FILLED is at FYERS after all "
            f"({'filled' if found['status'] not in orders.ORDER_LIVE else 'working'}). "
            f"Tag {intent.tag}.")
    await send_critical_alert(f"quarantine-late:{intent.tag}", late)
    async with _position_lock, get_async_session() as session:
        await orders.store.mark(intent.tag, orders.RESOLVED, found["id"], session=session)
        position = await _open_position(session, intent)
        if intent.purpose == orders.ENTRY or position is None:
            await session.commit()
            return
        if found["status"] in orders.ORDER_LIVE:
            # It is the position's exit order: the next close cancels it, and
            # accounts for it, before sending anything.
            if position.sl_order_id is None:
                position.sl_order_id = found["id"]
            await session.commit()
            return
        # It filled.
        net = _broker_net_qty(client, intent.symbol)
        if net == 0:
            await session.commit()
            await _close_live_position(client, position, "RECOVERED",
                                       found["price"] or None, session)
            await orders.store.release(intent.tag, "it filled; its position is closed")
        elif position.sl_order_id is None:
            position.sl_order_id = found["id"]
        await session.commit()


async def live_stop_ids(positions) -> dict[int, str | None]:
    """Position id -> its live stop-loss order id, or None if it has none.

    Live: our records show a stop-loss order for it that FYERS accepted and
    that isn't cancelled, filled, rejected or UNKNOWN (orders.live_stops). A
    planned stop price is not a stop-loss; neither is a close standing in as
    its exit order.
    """
    live = await orders.store.live_stops(
        (p.account_id, p.sl_order_id) for p in positions if p.sl_order_id)
    return {p.id: (p.sl_order_id if (str(p.account_id), str(p.sl_order_id)) in live
                   else None) for p in positions}


async def unprotected_positions() -> list[dict]:
    """Open live positions with no live stop-loss at FYERS."""
    async with get_async_session() as session:
        rows = (await session.execute(select(Position).where(
            Position.status == "OPEN"))).scalars().all()
    stops = await live_stop_ids(rows)
    manual = await manual_stop_ids([p for p in rows if stops[p.id] is None])
    out = []
    for p in (p for p in rows if stops[p.id] is None and manual.get(p.id) is None):
        # Waiting for the user's Resolve. (A quarantined one was resolved.)
        waiting = [i for i in await orders.store.unfinished(p.account_id, p.symbol)
                   if orders.awaiting_resolve(i)]
        out.append({"position_id": p.id, "account_id": str(p.account_id), "symbol": p.symbol,
                    "direction": p.direction, "quantity": p.quantity,
                    "unresolved_order": bool(waiting)})
    # A working stop-loss that doesn't cover all of the position (stop_watchdog).
    from backend.services.stop_watchdog import not_protecting, uncovered_quantity
    try:
        holds = {(h.account_id, h.symbol): h for a in {str(p.account_id) for p in rows}
                 for h in await orders.holds_for(a)}
    except Exception as exc:
        logger.error("Holds unreadable for the no-stop-loss list: %s", exc)
        holds = {}
    listed = {e["position_id"] for e in out}
    for p in rows:
        if p.id in listed:
            continue
        hold = holds.get((str(p.account_id), p.symbol))
        shares = uncovered_quantity(p.id)
        wrong = not_protecting(p.id)
        base = {"position_id": p.id, "account_id": str(p.account_id), "symbol": p.symbol,
                "direction": p.direction, "quantity": p.quantity}
        if hold is not None and hold.state == orders.REVERSED:
            out.append({**base, "unresolved_order": True, "reversed": True})
        elif hold is not None:
            out.append({**base, "unresolved_order": True, "stop_too_large": True})
        elif wrong:
            # Its stop-loss is not the one we expect: no stop-loss, as far as protection goes.
            out.append({**base, "unresolved_order": True, "not_protecting": wrong})
        elif shares:
            out.append({**base, "unresolved_order": False, "uncovered_quantity": shares})
    # A position with no stop-loss left after the oversized one was cancelled is listed
    # above like any other with none; its hold only limits what may be placed.
    for e in out:
        h = holds.get((e["account_id"], e["symbol"]))
        if h is not None and h.state == orders.NO_STOP:
            e["held_quantity"] = h.held_quantity
        elif h is not None and h.state == orders.REVERSED:
            e["reversed"] = True
    return out


async def held_symbols() -> list[dict]:
    """Every symbol on hold, for the dashboard: nothing is sent in them. Holds only the
    order journal knows (its database row was never written) are listed too."""
    try:
        holds = await orders.all_holds()
    except Exception as exc:
        logger.error("Holds unreadable for the dashboard: %s", exc)
        holds = []
    out = []
    for h in holds:
        out.append({"account_id": h.account_id, "symbol": h.symbol, "state": h.state,
                    "why": h.why, "since": h.since.isoformat() if h.since else None,
                    "from_an_earlier_day": h.from_an_earlier_day, "journal_only": False})
    known = {(h.account_id, h.symbol) for h in holds}
    for (account_id, symbol), state in sorted(orders.journal_holds().items()):
        if (account_id, symbol) not in known:
            out.append({"account_id": account_id, "symbol": symbol, "state": state,
                        "why": "the order journal shows it held; its database row was not "
                               "written", "since": None, "from_an_earlier_day": False,
                        "journal_only": True})
    for e in out:
        e["warning"] = (
            f"⚠ {e['symbol'].replace('NSE:', '').replace('-EQ', '')} is ON HOLD "
            f"({e['state']}{', from an earlier day' if e['from_an_earlier_day'] else ''}): "
            f"{e['why']}. No orders are sent in it until FYERS shows it settled.")
    return out


def hold_release_snapshot(client, symbol: str) -> dict:
    """What FYERS shows for a held symbol, for the person releasing the hold, and
    ``problem``: why the hold may NOT be released (None only if FYERS positively shows no
    position and no working order in it). Holdings are information only."""
    out = {**fyers_snapshot(client, symbol), "problem": None, "holdings": None}
    if client is None or getattr(client, "_fyers_model", None) is None:
        out["problem"] = "the account isn't connected to FYERS"
        return out
    try:
        resp = client._fyers_model.holdings()
        if isinstance(resp, dict) and resp.get("s") == "ok":
            out["holdings"] = [h for h in resp.get("holdings") or []
                               if h.get("symbol") == symbol]
    except Exception as exc:
        out["holdings_error"] = str(exc)
    row = position_row(client, symbol)
    out["position_row"] = row
    working = orders.working_orders_in(client, symbol)
    net = None if not row else row.get("netQty", row.get("qty"))
    if row is None:
        out["problem"] = "FYERS' positions can't be read"
    elif row and net is None:
        out["problem"] = "FYERS' position row for it has no quantity"
    elif net:
        out["problem"] = f"FYERS shows a position in it (net {net})"
    elif working is None:
        out["problem"] = "FYERS' order book can't be read"
    elif working:
        out["problem"] = f"FYERS shows {working} working order(s) in it"
    return out


UNPROTECTED_REPEAT_SECONDS = 5 * 60


def no_stop_text(symbol: str, unresolved_order: bool, uncovered_quantity: int | None = None,
                 stop_too_large: bool = False, reversed_hold: bool = False,
                 not_protecting: str | None = None) -> str:
    short = symbol.replace("NSE:", "").replace("-EQ", "")
    if not_protecting:
        return (f"⚠ {short} has NO STOP-LOSS that protects it: its stop-loss at FYERS is not "
                f"what we expect ({not_protecting}). Check FYERS.")
    if reversed_hold:
        return (f"🚨 {short}: its oversized stop-loss FILLED while it was being cancelled, so "
                f"the position may now be REVERSED. CHECK FYERS NOW. No orders are sent in "
                f"{short}.")
    if uncovered_quantity:
        return (f"⚠ {short}: {uncovered_quantity} shares have NO STOP-LOSS (its stop-loss "
                f"covers less than the position). Check FYERS.")
    if stop_too_large:
        return (f"⚠ {short}: its stop-loss is LARGER than the position, so it could open the "
                f"opposite position. No orders are sent in {short} until you fix it in FYERS.")
    if unresolved_order:
        return (f"⚠ {short} has NO STOP-LOSS — unresolved order. "
                f"Check FYERS and press Resolve.")
    return f"⚠ {short} has NO STOP-LOSS. Check FYERS, then place one or close it."


# Position id -> when its no-stop-loss alert last went out (monotonic).
_unprotected_alerted: dict[int, float] = {}


async def alert_unprotected(context: str) -> None:
    """Telegram, at once and every 5 minutes, for each position without a stop."""
    import time
    now = time.monotonic()
    current = await unprotected_positions()
    for p in current:
        last = _unprotected_alerted.get(p["position_id"])
        if last is not None and now - last < UNPROTECTED_REPEAT_SECONDS:
            continue
        _unprotected_alerted[p["position_id"]] = now
        await send_critical_alert(
            f"no-stop-loss:{p['position_id']}:{now}",     # a new key: never held back
            f"{no_stop_text(p['symbol'], p['unresolved_order'], p.get('uncovered_quantity'), p.get('stop_too_large', False), p.get('reversed', False), p.get('not_protecting'))} "
            f"(account {p['account_id']}, {p['direction']} {p['quantity']})")
    for gone in set(_unprotected_alerted) - {p["position_id"] for p in current}:
        del _unprotected_alerted[gone]      # protected again, or closed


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
            and not orders.in_doubt(intent)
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
        await orders.cancel(client, intent.account_id, found["id"],
                            f"leftover stop-loss for {intent.symbol}: nothing left to protect")


async def _restore_stop(client, position, net) -> None:
    """Give a position without a stop-loss a new one, if it surely has none."""
    from backend.api.routes.paper_trading import _replace_protective_sl
    if position.sl_order_id or not net or (net > 0) != (position.direction == "LONG"):
        return
    for other in await orders.store.unfinished(position.account_id, position.symbol):
        if other.purpose != orders.ENTRY:
            return      # there may be one already, or a close that would sell twice
    if await orders.store.quarantined(position.account_id, position.symbol):
        return          # one that "did not fill" may still be working
    if await manual_stops(client, position.account_id, position.symbol, position.direction):
        return          # one the user placed by hand (or the book is unreadable): not touched
    await _replace_protective_sl(client, position)


async def restore_stop_after_rejection(client, account_id, symbol: str, direction: str,
                                       trigger: float, *, cap: int | None = None,
                                       parent: str | None = None, why: str) -> str | None:
    """FYERS explicitly REJECTED a close, after its stop-loss was cancelled to
    make way for it: put a stop-loss back at once, through orders.send, for
    what FYERS shows held (never more than ``cap``). Returns its order id.

    Only for an explicit rejection. A close whose answer is UNKNOWN may yet
    fill, and a stop beside it could sell twice: that is left to the banner,
    the alerts and Resolve.
    """
    from backend.core.tick_size import round_stop
    account_id = str(account_id)
    sign = 1 if direction.upper() == "LONG" else -1
    held = (broker_positions(client) or {}).get(symbol)
    if held is None or held * sign <= 0:
        if held is None:
            await send_critical_alert(
                f"unprotected:{account_id}:{symbol}",
                f"{symbol} (account {account_id}) may have NO STOP-LOSS at the broker: "
                f"{why}, and FYERS' positions can't be read to put one back. Check FYERS now.")
        return None
    if await manual_stops(client, account_id, symbol, direction):
        logger.warning("%s: not putting a stop-loss back: the user's own is working", symbol)
        return None
    quantity = abs(held) if cap is None else min(abs(held), int(cap))
    payload = {
        "symbol": symbol, "qty": quantity, "type": 3, "side": -sign,
        "productType": "INTRADAY", "limitPrice": 0,
        "stopPrice": float(round_stop(symbol, trigger, direction.upper())),
        "validity": "DAY", "disclosedQty": 0, "offlineOrder": False,
    }
    resp = await orders.send(client, account_id, payload, orders.STOP_LOSS, parent=parent)
    if resp.success and resp.order_id:
        logger.critical("%s: stop-loss put back for %s (%d at %.2f), order %s", why, symbol,
                        quantity, payload["stopPrice"], resp.order_id)
        return resp.order_id
    if not orders.is_unknown(resp):
        await send_critical_alert(
            f"unprotected:{account_id}:{symbol}",
            f"{symbol} (account {account_id}) has NO STOP-LOSS at the broker: {why}, and "
            f"putting one back failed ({resp.message}). Manual action required.")
    return None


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
            await orders.cancel(client, intent.account_id, found["id"],
                                f"{intent.symbol} has two exit orders")
            return False
        if position is not None:
            position.sl_order_id = found["id"]
        await mark(orders.ACCEPTED)
        if orders.in_doubt(intent):
            # Its cancel didn't take: FYERS shows it working, as a stop-loss.
            await orders.store.cancel_unconfirmed(intent.account_id, found["id"], False,
                                                  session)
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
                intent.status == orders.ACCEPTED and intent.order_id == position.sl_order_id
                and not orders.in_doubt(intent)):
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


# --- A stop placed by hand in the FYERS app ----------------------------------

_OUR_TAG = re.compile(r"SA[0-9a-f]{24}")


def is_ours(row: dict) -> bool:
    """Placed by this app: FYERS stores our tag as "1:<tag>". Anything else
    ("2:Untagged", or no tag) was placed by hand."""
    return _OUR_TAG.fullmatch(str(row.get("orderTag") or "").split(":", 1)[-1]) is not None


def _client_for(account_id):
    from backend.services.account_auth_manager import get_account_auth_manager
    client = get_account_auth_manager()._managers.get(str(account_id))
    return client if client is not None and getattr(client, "_fyers_model", None) else None


async def _known_order_ids(account_id, symbol: str) -> set[str]:
    """Order ids our own records know: any order we sent, and any position's
    standing exit. Whatever else is working in the symbol isn't ours."""
    from sqlalchemy import text
    async with get_async_session() as session:
        known = {str(r[0]) for r in await session.execute(text(
            "SELECT order_id FROM order_intents WHERE account_id = :a AND symbol = :s "
            "AND order_id IS NOT NULL"), {"a": str(account_id), "s": symbol})}
        known |= {str(r[0]) for r in await session.execute(
            select(Position.sl_order_id).where(
                Position.account_id == account_id, Position.symbol == symbol,
                Position.sl_order_id.isnot(None)))}
    return known


async def manual_stops(client, account_id, symbol: str, direction: str) -> list[dict] | None:
    """Working stop-loss orders in this symbol that this app did NOT place and
    that would sell a long (buy a short): not tagged as ours, and not an order
    our records know. None if the order book can't be read.

    This app never modifies or cancels one: it is the user's.
    """
    try:
        book = client._fyers_model.orderbook()
    except Exception as exc:
        logger.warning("Order book unreadable looking for manual stops: %s", exc)
        return None
    if not isinstance(book, dict) or book.get("s") != "ok":
        return None
    side = -1 if direction.upper() == "LONG" else 1
    candidates = [o for o in book.get("orderBook") or []
                  if o.get("symbol") == symbol and o.get("status") in orders.ORDER_LIVE
                  and int(o.get("type") or 0) in (3, 4) and int(o.get("side") or 0) == side
                  and not is_ours(o)]
    if not candidates:
        return []
    try:
        known = await _known_order_ids(account_id, symbol)
    except Exception as exc:
        logger.warning("Manual stop check for %s: our records unreadable: %s", symbol, exc)
        return None
    return [{"id": str(o.get("id")), "quantity": int(o.get("qty") or 0),
             "trigger": float(o.get("stopPrice") or 0)}
            for o in candidates if str(o.get("id")) not in known]


async def manual_stop_ids(positions, clients: dict | None = None) -> dict[int, str | None]:
    """Position id -> the id of the stop the user placed by hand at FYERS for all
    of it, else None. Anything unreadable is None: better a false alarm."""
    out: dict[int, str | None] = {}
    for p in positions:
        out[p.id] = None
        try:
            client = (clients or {}).get(str(p.account_id)) if clients else _client_for(p.account_id)
            if client is None:
                continue
            found = await manual_stops(client, p.account_id, p.symbol, p.direction)
            whole = [m for m in found or [] if m["quantity"] == p.quantity]
            if len(whole) == 1 and len(found) == 1:
                out[p.id] = whole[0]["id"]
        except Exception as exc:
            logger.warning("Manual stop check for %s failed: %s", p.symbol, exc)
    return out


# --- "Never arrived": a stop-loss beside an order that may yet turn up ----------

LOST_ORDER_WARNING = "If the lost order turns up later, both could fill."


def lost_order_phrase(symbol: str) -> str:
    return f"BOTH COULD FILL {symbol.replace('NSE:', '').replace('-EQ', '')}"


# The app's clock and the database's may differ by this much, no more: past it
# the never-arrived wait can't be trusted, so no stop-loss goes beside a lost order.
CLOCK_SKEW_SECONDS = 5.0


async def wait_left_seconds(lost: list) -> dict[str, float]:
    """Seconds still to wait before each of these orders may be treated as never
    arrived: from when it entered SENDING, by the database's clock alone."""
    wait = get_settings().never_arrived_wait_minutes * 60
    elapsed, _ = await orders.store.send_clock([q.tag for q in lost])
    return {q.tag: wait if elapsed.get(q.tag) is None else max(0.0, wait - elapsed[q.tag])
            for q in lost}


async def never_arrived_problems(client, position, lost: list, typed: str | None) -> str | None:
    """Why a stop-loss may NOT be placed on the user's word that ``lost`` orders
    never arrived; None if all five conditions hold.

    1. the user resolved each as "never arrived" (that is what ``lost`` are);
    2. NEVER_ARRIVED_WAIT_MINUTES have passed since each entered SENDING, by the
       database's clock (never the app's), which must agree with the app's to
       within CLOCK_SKEW_SECONDS;
    3. FYERS now positively shows the whole position held and no working order
       of any kind in the symbol;
    4. the user typed the second confirmation, warning included;
    5. (the order is a stop-loss, for what FYERS shows held: the caller's)
    """
    short = position.symbol.replace("NSE:", "").replace("-EQ", "")
    wait = get_settings().never_arrived_wait_minutes * 60
    try:
        elapsed, db_now = await orders.store.send_clock([q.tag for q in lost])
    except Exception as exc:
        return f"the database can't say how long ago it was sent ({exc})"
    skew = abs((datetime.now(timezone.utc) - db_now).total_seconds())
    if skew > CLOCK_SKEW_SECONDS:
        await send_critical_alert(
            "clock-skew:never-arrived",
            f"CRITICAL: the app's clock and the database's differ by {skew:.0f} s. The wait "
            f"before a stop-loss may go beside an order resolved as never arrived can't be "
            f"trusted, so none is placed ({position.symbol}). Fix the server's clock.")
        return (f"the app's clock and the database's differ by {skew:.0f} s (more than "
                f"{CLOCK_SKEW_SECONDS:.0f}): the wait can't be trusted. Fix the server's clock")
    for q in lost:
        seen = elapsed.get(q.tag)
        if seen is None:
            return (f"when order {q.tag} was sent isn't recorded: it can't be treated "
                    f"as never arrived")
        if seen < wait:
            more = max(1, math.ceil((wait - seen) / 60))
            return (f"order {q.tag} ({q.purpose}) was sent only {int(seen // 60)} min ago: "
                    f"wait {more} more minute{'s' if more != 1 else ''} before it can be "
                    f"treated as never arrived")
    try:
        book = client._fyers_model.orderbook()
    except Exception as exc:
        return f"FYERS' order book can't be read ({exc})"
    if not isinstance(book, dict) or book.get("s") != "ok":
        return "FYERS' order book can't be read"
    working = [o for o in book.get("orderBook") or []
               if o.get("symbol") == position.symbol and o.get("status") in orders.ORDER_LIVE]
    if working:
        return (f"FYERS shows a working order for {short} ({working[0].get('id')}): "
                f"nothing is placed beside it")
    held = broker_positions(client)
    sign = 1 if position.direction == "LONG" else -1
    shown = None if held is None else held.get(position.symbol)
    if shown is None:
        return "FYERS' positions can't be read"
    if shown * sign <= 0 or abs(shown) != position.quantity:
        return (f"FYERS shows {shown} in {short}, not the full {position.direction} "
                f"{position.quantity} expected")
    if typed != lost_order_phrase(position.symbol):
        return (f"{LOST_ORDER_WARNING} To place the stop-loss anyway, type "
                f"'{lost_order_phrase(position.symbol)}'")
    return None


async def _watch_lost(intent, client, context: str) -> None:
    """An order resolved as "never arrived" is still looked for. If it EVER shows
    up: CRITICAL alert; and if it and the stop-loss placed beside it are both
    working, that stop-loss is cancelled (only on FYERS' word that it ended)."""
    from backend.api.routes.paper_trading import (
        _broker_net_qty, _close_live_position, _position_lock)
    found = orders.find(client, intent.tag)
    if not isinstance(found, dict):
        return
    state = ("filled" if found["filled"] else
             "working" if found["status"] in orders.ORDER_LIVE else "ended")
    await send_critical_alert(
        f"lost-order-turned-up:{intent.tag}",
        f"CRITICAL: the {intent.purpose} order for {intent.symbol} (account "
        f"{intent.account_id}) that was resolved as NEVER ARRIVED is at FYERS after all "
        f"({state}). Tag {intent.tag}, order {found['id']}. A stop-loss was placed beside "
        f"it on your word; check {intent.symbol} in FYERS now.")
    if state == "ended":
        return
    async with _position_lock, get_async_session() as session:
        await orders.store.mark(intent.tag, orders.RESOLVED, found["id"], session=session)
        position = await _open_position(session, intent)
        if position is None:
            await session.commit()
            return
        stop_id = position.sl_order_id
        if stop_id and stop_id != found["id"]:
            why = f"{context}: order {intent.tag} turned up after it was resolved as never arrived"
            ended = await orders.cancel_and_confirm(
                client, intent.account_id, stop_id, why, quantity=position.quantity)
            if ended is None:
                await orders.store.cancel_unconfirmed(intent.account_id, stop_id, True, session)
                await send_critical_alert(
                    f"lost-order-stop:{intent.tag}",
                    f"CRITICAL: {intent.symbol} has TWO exit orders ({found['id']} and "
                    f"{stop_id}) and FYERS doesn't confirm {stop_id} cancelled. Check FYERS now.")
            else:
                await orders.store.finish_order(
                    intent.account_id, stop_id,
                    orders.FILLED if ended["filled"] else orders.CANCELLED, session)
                position.sl_order_id = None
                if ended["filled"] and found["status"] in orders.ORDER_LIVE:
                    # The stop-loss filled, so the late order would open the other
                    # side: it is ours, and goes too.
                    await orders.cancel_and_confirm(client, intent.account_id, found["id"],
                                                    f"{why}: its stop-loss already filled")
        if state == "working":
            if position.sl_order_id is None and intent.purpose == orders.STOP_LOSS:
                position.sl_order_id = found["id"]      # it is the stop-loss after all
            await session.commit()
            return
        net = _broker_net_qty(client, intent.symbol)
        await session.commit()
        if net == 0:
            await _close_live_position(client, position, "RECOVERED", found["price"] or None,
                                       session)
            await session.commit()


# --- The user resolves one ----------------------------------------------------


async def resolve_by_user(intent, filled: bool, username: str, fyers_shown: dict | None,
                          fill_price: float | None = None) -> None:
    """The user's decision about an order FYERS never confirmed. Theirs alone:
    FYERS' books are shown to them, not consulted here. Sends no order.

    Filled: an entry gets its Position row (with NO stop-loss: the dashboard
    says so until one is placed), a close or stop-loss closes its position in
    our records. A close or stop-loss that did not fill is quarantined: it keeps
    its close slot until FYERS shows it cancelled or rejected, or the day ends.

    Raises LookupError if it isn't waiting to be resolved.
    """
    from backend.api.routes.paper_trading import _position_lock, record_closed
    choice = "filled" if filled else "did not fill"
    message = f"resolved by {username}: {choice}"
    async with _position_lock, get_async_session() as session:
        current = await orders.store.get(intent.tag)
        if current is None or not orders.awaiting_resolve(current):
            raise LookupError("That order is not waiting to be resolved")
        await orders.store.resolve(
            intent.tag, not filled and intent.purpose != orders.ENTRY, message, session)
        position = await _open_position(session, intent)
        if filled and intent.purpose != orders.ENTRY and position is not None:
            record_closed(position, fill_price, f"{intent.purpose} FILLED ({message})")
        elif filled and intent.purpose == orders.ENTRY and position is None:
            known = {f.name for f in fields(LiveTradeRequest)}
            request = {k: v for k, v in (intent.request or {}).items() if k in known}
            if request:
                if fill_price:
                    request["entry_price"] = fill_price
                await protect_entry(None, LiveTradeRequest(**request), session, intent.tag,
                                    intent.order_id or "", place_stop=False)
        await log_decision(session, "RESOLVE", choice, username, fyers_shown, intent=intent,
                           detail={"fill_price": fill_price})
        await session.commit()
    logger.warning("Order %s (%s %s) resolved by %s: %s",
                   intent.tag, intent.purpose, intent.symbol, username, choice)


async def log_decision(session, action: str, choice: str, username: str,
                       fyers_shown: dict | None, *, intent=None, account_id=None,
                       symbol=None, detail: dict | None = None) -> None:
    """order_decisions: who chose what, when, and what FYERS showed them."""
    import json
    from sqlalchemy import text
    await session.execute(text(
        "INSERT INTO order_decisions (action, choice, tag, account_id, symbol, username, "
        "fyers_shown, detail) VALUES (:action, :choice, :tag, :a, :s, :u, "
        "CAST(:shown AS JSONB), CAST(:detail AS JSONB))"), {
        "action": action, "choice": choice, "tag": getattr(intent, "tag", None),
        "a": str(getattr(intent, "account_id", account_id) or "") or None,
        "s": getattr(intent, "symbol", symbol), "u": username,
        "shown": json.dumps(fyers_shown, default=str),
        "detail": json.dumps(detail or {}, default=str)})


def fyers_snapshot(client, symbol: str, tag: str | None = None) -> dict:
    """What FYERS shows for this stock right now. For the user to look at:
    its books can lag, so it is information, never proof."""
    from datetime import datetime, timezone
    out: dict = {"read_at": datetime.now(timezone.utc).isoformat(),
                 "note": "FYERS' books can lag by minutes. This is information, not proof.",
                 "orders": None, "trades": None, "position": None}
    if client is None or getattr(client, "_fyers_model", None) is None:
        out["error"] = "the account isn't connected to FYERS"
        return out

    def mine(row) -> bool:
        return row.get("symbol") == symbol or (
            tag is not None and str(row.get("orderTag") or "").split(":", 1)[-1] == tag)

    for key, call, rows in (("orders", "orderbook", "orderBook"),
                            ("trades", "tradebook", "tradeBook")):
        try:
            resp = getattr(client._fyers_model, call)()
            if isinstance(resp, dict) and resp.get("s") == "ok":
                out[key] = [{k: r.get(k) for k in (
                    "id", "orderNumber", "orderTag", "side", "qty", "tradedQty", "filledQty",
                    "status", "type", "tradedPrice", "tradePrice", "orderDateTime", "message")
                    if k in r} for r in resp.get(rows) or [] if mine(r)]
        except Exception as exc:
            out[f"{key}_error"] = str(exc)
    held = broker_positions(client)
    out["position"] = None if held is None else held.get(symbol)
    return out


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
    # Its working orders go first, and only on FYERS' word that each has ended:
    # an acknowledged cancel, or an order gone from the book, proves nothing.
    stops = []
    for o in working:
        ended = await orders.cancel_and_confirm(client, account_id, str(o.get("id")),
                                                f"{context}: closing orphan {symbol}")
        if ended is None:
            return await leave(f"its order {o.get('id')} isn't confirmed cancelled at FYERS")
        if int(o.get("type") or 0) in (3, 4) and float(o.get("stopPrice") or 0) > 0:
            stops.append(float(o["stopPrice"]))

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
    if stops and not orders.is_unknown(resp):
        # FYERS said no: its stop-loss goes back, the most protective it had.
        direction = "LONG" if now > 0 else "SHORT"
        trigger = max(stops) if direction == "LONG" else min(stops)
        await restore_stop_after_rejection(
            client, account_id, symbol, direction, trigger,
            why=f"{context}: the close of orphan {symbol} was rejected ({resp.message})")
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
