"""Watch every open live position's stop-loss as FYERS shows it. Every 20 s, with the
loss monitor.

We send a stop-loss as SL-M (type 3, no limit). FYERS may hold it as a stop-limit
(type 4) with a limit about 1.5% below the trigger (first live test: trigger
158.86, limit 156.48). A stop-limit that the market gaps through both trigger and
limit never fills, and the position is unprotected without the order ever ending.

Each cycle, for each open live position that has a stop-loss order:

* read its order-book row and record FYERS' actual type and limit on the position
  (FYERS recomputes the limit when the trigger moves, so it is read every time);
* if the stop is a working stop-limit that isn't protective (its limit on the wrong
  side of its trigger), alert;
* compare the quantity the working stop still covers (its quantity less what has
  filled) with the quantity FYERS shows held for the position, partial exits
  included. Equal: fine. Stop SMALLER than held: the uncovered part has no
  stop-loss (the no-stop-loss banner says so) and a CRITICAL alert goes out; nothing
  is resized. Stop LARGER than held (or nothing held): if it triggered it would open
  the opposite position, so it is CANCELLED, confirmed at FYERS (a cancel can't open
  anything, and is never held back), and the symbol is held (migration 061):
    - confirmed cancelled: the position has no stop-loss (banner + CRITICAL); a
      stop-loss no larger than what is held may be placed;
    - FILLED while it was being cancelled: the position may now be reversed. CRITICAL
      "CHECK FYERS NOW"; nothing at all is sent in the symbol;
    - not shown ended in time: in doubt, as any order whose cancel isn't confirmed;
* if the stop is still unfilled and the price, read in this same cycle, is beyond its
  LIMIT (a sell stop: below it; a buy stop: above it), alert and close what is left
  through the normal safe-close path.

A hold keeps entries and closes out of the symbol. Every cycle each hold is checked
against FYERS and released only on its word: the working stops cover exactly what is
held, which includes "no position and no working stop". A hold lapses with its day.

Nothing is done on a price that wasn't fetched in this cycle, or when FYERS' order book
can't be read or shows the stop ended (the no-stop-loss alert covers those). A quantity
difference must be seen in two cycles in a row before anything is done about it: FYERS'
positions can trail its order book by a moment after a fill. A symbol FYERS doesn't
list among its positions, or positions that can't be read, say nothing.
"""

from __future__ import annotations

import logging

from sqlalchemy import select

from backend.database import get_async_session
from backend.models.position import Position
from backend.services import orders
from backend.services.critical_alert import send_critical_alert

logger = logging.getLogger(__name__)

REASON = "STOP_SKIPPED"
# A close or a cancel that doesn't finish is not retried for ever.
MAX_CLOSE_ATTEMPTS = 3
MAX_CANCEL_ATTEMPTS = 3
_attempts: dict[int, int] = {}      # position id -> closes tried while beyond the limit
_cancel_attempts: dict[int, int] = {}

OK, SHORT, OVER = "ok", "short", "over"
_seen: dict[int, tuple[str, int, int]] = {}     # position id -> last cycle's (kind, stop, held)
_uncovered: dict[int, int] = {}                 # position id -> shares with no stop-loss


def uncovered_quantity(position_id: int) -> int:
    """Shares of this position that its working stop-loss does not cover."""
    return _uncovered.get(position_id, 0)


def quantity_state(direction: str, stop_remaining: int, net: int) -> tuple[str, int]:
    """(OK / SHORT / OVER, shares held on the position's side) for a working stop that
    still covers ``stop_remaining``, with FYERS showing ``net`` (signed) for the symbol."""
    held = max(net * (1 if direction.upper() == "LONG" else -1), 0)
    if stop_remaining == held:
        return OK, held
    return (SHORT if stop_remaining < held else OVER), held


async def check_stops(account_id: str, client, prices: dict[str, float],
                      act: bool = True) -> None:
    """``prices``: live prices fetched in this cycle, and only those. ``act=False``: the
    account is being closed out already; only the holds are looked after."""
    if client is None or getattr(client, "_fyers_model", None) is None:
        return
    from backend.services.order_recovery import broker_positions
    try:
        held_symbols = {h.symbol for h in await orders.holds_for(account_id)}
        await orders.expire_holds()
    except Exception as exc:
        logger.error("Holds can't be read: %s", exc)
        return          # nothing can be decided, and nothing is sent
    net_by_symbol = broker_positions(client) or {}      # unreadable: says nothing
    to_close: list[tuple[int, str, orders.StopRow, float]] = []
    to_cancel: list[tuple[int, str, orders.StopRow, int]] = []
    if act:
        async with get_async_session() as session:
            rows = (await session.execute(select(Position).where(
                Position.account_id == account_id, Position.status == "OPEN",
                Position.sl_order_id.isnot(None)))).scalars().all()
            for pos in rows:
                row = orders.stop_row(client, pos.sl_order_id)
                if not isinstance(row, orders.StopRow):
                    continue
                await _record(session, pos, row)
                if not row.working:
                    _attempts.pop(pos.id, None)
                    _forget_quantity(pos.id)
                    continue
                await _alert_if_unprotective(pos, row)
                over = await _check_quantity(account_id, pos, row, net_by_symbol)
                if over is not None:
                    to_cancel.append((pos.id, pos.symbol, row, over))
                price = prices.get(pos.symbol)
                if (pos.symbol not in held_symbols and price is not None
                        and orders.limit_breached(row, price)):
                    to_close.append((pos.id, pos.symbol, row, price))
                else:
                    _attempts.pop(pos.id, None)
            try:
                await session.commit()
            except Exception as exc:
                logger.error("Stop-loss type/limit not saved: %s", exc)
            for gone in set(_seen) - {p.id for p in rows}:
                _forget_quantity(gone)

        for pos_id, symbol, row, held in to_cancel:
            await _cancel_oversized(account_id, client, pos_id, symbol, row, held)

    await _settle_holds(account_id, client, net_by_symbol)

    for pos_id, symbol, row, price in to_close:
        tried = _attempts.get(pos_id, 0)
        if tried >= MAX_CLOSE_ATTEMPTS:
            await send_critical_alert(
                f"stop-skipped-gave-up:{pos_id}",
                f"{symbol} (account {account_id}): the price {price:g} is past its stop-limit's "
                f"limit {row.limit:g} and {tried} closes did not finish. CHECK FYERS NOW.")
            continue
        _attempts[pos_id] = tried + 1
        await send_critical_alert(
            f"stop-skipped:{pos_id}:{tried}",
            f"{symbol} (account {account_id}): the price {price:g} is past its stop-loss's "
            f"limit {row.limit:g} (trigger {row.trigger:g}) and the stop has not filled. "
            f"Closing what is left.")
        from backend.api.routes.paper_trading import close_live_positions
        closed, total = await close_live_positions(REASON, account_id=account_id, symbol=symbol)
        logger.warning("%s: %s closed %d/%d", REASON, symbol, closed, total)


def _forget_quantity(position_id: int) -> None:
    _seen.pop(position_id, None)
    _uncovered.pop(position_id, None)
    _cancel_attempts.pop(position_id, None)


async def _check_quantity(account_id, pos: Position, row: orders.StopRow,
                          net_by_symbol: dict[str, int]) -> int | None:
    """Compare the stop with the position. Returns the held quantity if the stop is
    LARGER than it, seen twice in a row (to be cancelled); else None."""
    if pos.symbol not in net_by_symbol:
        return None             # unreadable, or not listed: not proof of anything
    covers = row.quantity - row.filled
    kind, held = quantity_state(pos.direction, covers, net_by_symbol[pos.symbol])
    if kind == OK:
        _forget_quantity(pos.id)
        return None
    if _seen.get(pos.id) != (kind, covers, held):
        _seen[pos.id] = (kind, covers, held)        # first sight: look again next cycle
        if kind == SHORT:
            _uncovered.pop(pos.id, None)
        return None
    if kind == SHORT:
        _uncovered[pos.id] = held - covers
        await send_critical_alert(
            f"stop-short:{pos.id}",
            f"{pos.symbol} (account {account_id}): FYERS shows {held} held but its "
            f"stop-loss covers only {covers}. {held - covers} have NO STOP-LOSS. Check FYERS "
            f"and fix the stop-loss; nothing was changed.")
        return None
    _uncovered.pop(pos.id, None)
    return held


async def _cancel_oversized(account_id, client, pos_id: int, symbol: str,
                            row: orders.StopRow, held: int) -> None:
    """Cancel a stop-loss larger than its position, and hold the symbol."""
    from backend.api.routes.paper_trading import _position_lock
    tried = _cancel_attempts.get(pos_id, 0)
    existing = await orders.known_hold(account_id, symbol)
    if existing is not None and existing.state == orders.REVERSED:
        return                  # it may be reversed: nothing more is done
    covers = row.quantity - row.filled
    why = (f"its stop-loss at FYERS ({row.id}) is for {covers} but FYERS shows only {held} "
           f"held: if it triggered it would open the opposite position")
    if tried >= MAX_CANCEL_ATTEMPTS:
        await send_critical_alert(
            f"stop-over-gave-up:{pos_id}",
            f"{symbol} (account {account_id}): {why}, and {tried} cancels did not finish. "
            f"CHECK FYERS NOW; cancel it there.")
        return
    _cancel_attempts[pos_id] = tried + 1
    async with _position_lock, get_async_session() as session:
        pos = (await session.execute(select(Position).where(
            Position.id == pos_id, Position.status == "OPEN",
            Position.sl_order_id == row.id))).scalars().first()
        fresh = orders.stop_row(client, row.id)
        if pos is None or not isinstance(fresh, orders.StopRow) or not fresh.working:
            return              # it changed while this waited: the next cycle decides
        # Record before acting: the hold is in force from here, restart or not.
        await orders.set_hold(account_id, symbol, orders.OVERSIZED, why, stop_order_id=row.id,
                              stop_quantity=covers, held_quantity=held, session=session)
        await session.commit()
        await send_critical_alert(
            f"stop-over:{pos_id}",
            f"{symbol} (account {account_id}): {why}. Cancelling it, and nothing else is sent "
            f"in {symbol} until it is settled.")
        ended = await orders.cancel_and_confirm(
            client, account_id, row.id, f"stop-loss larger than the position: {why}",
            quantity=row.quantity)
        if ended is None:
            try:
                await orders.store.cancel_unconfirmed(account_id, row.id, True)
            except Exception as exc:
                logger.error("Could not mark %s's cancel unconfirmed: %s", row.id, exc)
            await send_critical_alert(
                f"stop-over-doubt:{pos_id}",
                f"{symbol} (account {account_id}): FYERS does not show its oversized "
                f"stop-loss {row.id} cancelled, rejected or filled. It is IN DOUBT: it may "
                f"still trigger. Check FYERS now, then press Resolve.")
            return
        if ended["filled"]:
            await orders.store.finish_order(account_id, row.id, orders.FILLED, session)
            await orders.set_hold(
                account_id, symbol, orders.REVERSED,
                f"{why}; it FILLED ({ended['filled']}) while being cancelled, so the "
                f"position may now be reversed", session=session)
            await session.commit()
            await send_critical_alert(
                f"stop-over-filled:{pos_id}",
                f"{symbol} (account {account_id}): the oversized stop-loss {row.id} FILLED "
                f"({ended['filled']} of {covers}) while it was being cancelled. The position "
                f"may now be REVERSED. CHECK FYERS NOW. Nothing more is sent in {symbol}.")
            return
        await orders.store.finish_order(account_id, row.id, orders.CANCELLED, session)
        pos.sl_order_id = None
        await orders.set_hold(
            account_id, symbol, orders.NO_STOP,
            f"its oversized stop-loss was cancelled; {held} held have NO STOP-LOSS",
            held_quantity=held, session=session)
        await session.commit()
        _forget_quantity(pos_id)
    await send_critical_alert(
        f"stop-over-cancelled:{pos_id}",
        f"{symbol} (account {account_id}): its stop-loss was larger than the position and is "
        f"CANCELLED (confirmed). The {held} held have NO STOP-LOSS: place one on the "
        f"dashboard (it is sized from what FYERS holds).")


async def _settle_holds(account_id, client, net_by_symbol: dict[str, int]) -> None:
    """Release each hold on FYERS' word only: the working stops cover exactly what is
    held (so also: no position and no working stop). Held shares only ever go down."""
    try:
        holds = await orders.holds_for(account_id)
    except Exception as exc:
        logger.error("Holds can't be read: %s", exc)
        return
    for hold in holds:
        if hold.symbol not in net_by_symbol:
            continue            # unreadable or not listed: no proof either way
        stops = orders.working_stops_in(client, hold.symbol)
        if stops is None:
            continue
        net = net_by_symbol[hold.symbol]
        held = abs(net)
        covers = sum(r.quantity - r.filled for r in stops
                     if net == 0 or r.side == (-1 if net > 0 else 1))
        if covers == held:
            await orders.release_hold(account_id, hold.symbol)
            logger.warning("%s (account %s): FYERS shows its stop-loss covering the %d held; "
                           "released the hold", hold.symbol, account_id, held)
        elif hold.state != orders.REVERSED and held < (hold.held_quantity or held + 1):
            await orders.set_hold(account_id, hold.symbol, hold.state, hold.why,
                                  held_quantity=held)


async def _record(session, pos: Position, row: orders.StopRow) -> None:
    limit = row.limit if row.limit > 0 else None
    if pos.sl_order_type == row.type and (
            pos.sl_limit_price is None) == (limit is None) and (
            limit is None or abs(float(pos.sl_limit_price) - limit) < 1e-6):
        return
    logger.info("Stop-loss %s (%s): FYERS shows %s", row.id, pos.symbol, row.describe())
    pos.sl_order_type = row.type
    pos.sl_limit_price = limit


async def _alert_if_unprotective(pos: Position, row: orders.StopRow) -> None:
    ok, why = orders.stop_protects(row, row.trigger, row.quantity, row.side)
    if not ok:
        await send_critical_alert(
            f"stop-not-protective:{pos.id}",
            f"{pos.symbol} (account {pos.account_id}): its stop-loss is not protecting it: "
            f"{why}. Check FYERS.")
