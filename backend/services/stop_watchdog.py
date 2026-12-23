"""Watch every open live position's stop-loss as FYERS shows it. Every 20 s, with the
loss monitor.

We send a stop-loss as SL-M (type 3, no limit). FYERS may hold it as a stop-limit
(type 4) with a limit about 1.5% below the trigger (first live test: trigger
158.86, limit 156.48). A stop-limit that the market gaps through both trigger and
limit never fills, and the position is unprotected without the order ever ending.

Each cycle, for each open live position that has a stop-loss order:

* read its order-book row and record FYERS' actual type and limit on the position
  (FYERS recomputes the limit when the trigger moves, so it is read every time);
* check it is the stop WE expect: opposite side to the position, our recorded trigger
  (tick rounding allowed) and, for a stop-limit, a protective limit. If not: CRITICAL
  alert and the no-stop-loss banner (a wrong trigger or limit only once the same
  finding is seen in two cycles in a row, as a trail may be mid-update). On the wrong side (it would add to the position)
  it is cancelled and the symbol held, like an oversized one;
* compare the quantity the working stop still covers (its quantity less what has
  filled) with the quantity FYERS shows held for the position, partial exits
  included. Equal: fine. Stop SMALLER than held: the uncovered part has no
  stop-loss (the no-stop-loss banner says so) and a CRITICAL alert goes out; nothing
  is resized. Stop LARGER than held (or nothing held): if it triggered it would open
  the opposite position, so it is CANCELLED, confirmed at FYERS (a cancel can't open
  anything, and is never held back), and the symbol is held (migration 061; see
  `_sweep_stops` below for when a new one follows):
    - confirmed cancelled: the position has no stop-loss (banner + CRITICAL); a
      stop-loss no larger than what is held may be placed;
    - FILLED while it was being cancelled: the position may now be reversed. CRITICAL
      "CHECK FYERS NOW"; nothing at all is sent in the symbol;
    - not shown ended in time: in doubt, as any order whose cancel isn't confirmed;
* if the stop is still unfilled and the price, read in this same cycle, is beyond its
  LIMIT (a sell stop: below it; a buy stop: above it), alert and close what is left
  through the normal safe-close path.

The order book is also read from its own side (`_sweep_stops`), all of a symbol's working
stops together, against what is held: the day's snapshot of what the account carried in plus
today's net fills from the trade book (`orders.judge_held`); FYERS' positions row is only a
cross-check (`orders.cross_check`: 2 cycles apart, an alert, the smaller of the two used).
Exit-side stops, ours and the user's, must not exceed it: ours that don't fit are cancelled
at once (the position's own is kept first), as is one that would ADD; the symbol is held,
CRITICAL alert. One with nothing to protect needs positions AND trade book both read and
both showing nothing. A position left with less stop than it holds, its cancel shown
CANCELLED by FYERS, gets ONE new stop at the same trigger for the part no other working
stop (the user's included) covers. A stop the user placed by hand is never cancelled (alert
only). If what is held can't be told, more than one stop of OURS on a side: all but the
attached one are cancelled (with none attached, the one whose quantity equals what our
records show still open is kept, if exactly one does), an alert.

No stop-loss is placed or changed (`orders.send_stop`, `orders.modify_stop`) unless the
working exit-side stops plus it fit inside what FYERS shows held, and each is decided
under the symbol's stop lock (a Postgres advisory lock, this process's own lock when the
database can't be reached), kept until FYERS' order book shows the new stop.

A hold keeps entries and closes out of the symbol. Every cycle each hold is checked
against FYERS and released only on its word. Today's: the working stops cover exactly
what is held ("no position and no working stop" included). One from an earlier day, or
a REVERSED one: only if positions AND the order book are read and show no position and
no working order in the symbol. Otherwise it stays (alerted CRITICAL once it is from an
earlier day, and listed on the dashboard). A hold never lapses by date alone.

Nothing is done on a price that wasn't fetched in this cycle, or when FYERS' order book
can't be read or shows the stop ended (the no-stop-loss alert covers those). A stop too
SMALL, or a position's own stop too large where only the snapshot or the POSITIONS say so
(no fill in the symbol today, or the trade book can't be read), must be seen in two cycles
in a row: FYERS' positions can trail its order book by a moment after a fill. When today's
fills in the trade book make it too large, one cycle is enough. A symbol FYERS
doesn't list among its positions, or positions that can't be read, say nothing.
"""

from __future__ import annotations

import logging
from datetime import datetime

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
_cancel_attempts: dict = {}               # position id (or stray order id) -> cancels tried

OK, SHORT, OVER = "ok", "short", "over"
_seen: dict[int, tuple[str, int, int]] = {}     # position id -> last cycle's (kind, stop, held)
_uncovered: dict[int, int] = {}                 # position id -> shares with no stop-loss
_seen_over: dict[str, tuple[int, int]] = {}     # stop id -> last cycle's (stop, held)
_not_protecting: dict[int, str] = {}            # position id -> why its stop is not the right one
_bad_seen: dict[int, str] = {}                  # position id -> last cycle's finding about it


def not_protecting(position_id: int) -> str | None:
    """Why this position's working stop-loss is not the one we expect (wrong side, trigger
    or limit), if it is not."""
    return _not_protecting.get(position_id)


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
    try:
        held_symbols = {h.symbol for h in await orders.holds_for(account_id)}
    except Exception as exc:
        logger.error("Holds can't be read: %s", exc)
        return          # nothing can be decided, and nothing is sent
    positions = orders.positions_net(client)            # None: unreadable, says nothing
    net_by_symbol = positions or {}
    to_close: list[tuple[int, str, orders.StopRow, float]] = []
    to_cancel: list[tuple[int, str, orders.StopRow, int, str]] = []     # wrong side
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
                    _not_protecting.pop(pos.id, None)
                    _bad_seen.pop(pos.id, None)
                    continue
                wrong_side = await _check_expectation(account_id, pos, row)
                if wrong_side:
                    to_cancel.append((pos.id, pos.symbol, row,
                                      _wrong_side_held(pos, net_by_symbol),
                                      "is on the wrong side (it would add to the position)"))
                else:
                    await _check_quantity(account_id, pos, row, net_by_symbol)
                price = prices.get(pos.symbol)
                if (not wrong_side and pos.symbol not in held_symbols and price is not None
                        and orders.limit_breached(row, price)):
                    to_close.append((pos.id, pos.symbol, row, price))
                else:
                    _attempts.pop(pos.id, None)
            try:
                await session.commit()
            except Exception as exc:
                logger.error("Stop-loss type/limit not saved: %s", exc)
            for gone in (set(_seen) | set(_not_protecting)) - {p.id for p in rows}:
                _forget_quantity(gone)
                _not_protecting.pop(gone, None)
                _bad_seen.pop(gone, None)

        for pos_id, symbol, row, held, kind in to_cancel:
            await _cancel_oversized(account_id, client, pos_id, symbol, row, held, kind)
        await _sweep_stops(account_id, client, positions,
                           {p.sl_order_id: p.id for p in rows})

    await _settle_holds(account_id, client, positions)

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


async def take_snapshots(clients: dict) -> None:
    """Every account's snapshot of what it carried into the day, from 09:15 IST: at startup
    (if later) and every cycle of the monitor, flat accounts included, until it exists. No
    new entry is opened for a live account without it (`paper_trading._load_books`,
    `live_test_order.run`)."""
    if datetime.now(orders.IST).time() < orders.SNAPSHOT_FROM:
        return
    for account_id, client in clients.items():
        if client is None or getattr(client, "_fyers_model", None) is None:
            continue
        try:
            await orders.ensure_snapshot(client, account_id)
        except Exception as exc:
            logger.error("Carried-in snapshot for account %s: %s", account_id, exc)


async def _sweep_stops(account_id, client, positions: dict[str, int] | None,
                       attached: dict[str, int]) -> None:
    """Start from the order book, not from our positions: every working stop there, per
    symbol, together. ``attached``: stop order id -> the open position that owns it.

    What is held is the day's snapshot of what the account carried in plus today's net fills
    from the trade book (`orders.judge_held`); FYERS' positions row is a cross-check
    (`orders.cross_check`, once per cycle here). Working stops on the exit side, ours and the
    user's together, must not exceed it: ours that don't fit are cancelled at once (the
    attached one is kept first; it takes a second sight unless today's fills in the trade
    book make it too large), as is one that would ADD. One with nothing to protect is
    cancelled only if the positions are read and show no position AND the trade book is read
    and shows no unexited fill; otherwise an alert. A stop the user placed by hand is never
    touched: alert only. What is held can't be told (the trade book is down and the row is
    missing): when more than one of OUR stops is working on a side, all but the attached one
    are cancelled (with none attached, the one equal to our recorded open quantity is kept
    if exactly one is) and a CRITICAL alert goes out (`_held_unconfirmed`). An order book
    that can't be read: an alert.

    Each cancel (and the replacement after it) runs under the position lock and the
    symbol's stop lock, in that order."""
    from backend.services.order_recovery import _known_order_ids, is_ours
    book = orders.working_stop_book(client)
    if book is None:
        await send_critical_alert(
            f"stop-book-unreadable:{account_id}",
            f"Account {account_id}: FYERS' order book can't be read, so its working stops "
            f"can't be checked this cycle. Nothing was changed.")
        return
    by_symbol: dict[str, list] = {}
    for row, raw in book:
        if raw.get("symbol"):
            by_symbol.setdefault(raw["symbol"], []).append((row, raw))
    traded = orders.traded_net_by_symbol(client)        # None: unreadable
    carried = await orders.carried_in(account_id)       # None: no snapshot (yet)
    # (also with no stop working: the next stop placed must see the disagreement)
    await orders.cross_check(account_id, positions, traded, carried)
    if not by_symbol:
        return

    for symbol, found in by_symbol.items():
        ours: set[str] = set()
        for row, raw in found:
            if row.id in attached or is_ours(raw):
                ours.add(row.id)
                continue
            try:
                if row.id in await _known_order_ids(account_id, symbol):
                    ours.add(row.id)
            except Exception as exc:
                logger.error("Stop %s: our records can't be read: %s", row.id, exc)
        rows = [row for row, _ in found]
        held, basis = orders.held_judgement(account_id, symbol, positions, traded, carried)
        if held is None:
            await _held_unconfirmed(account_id, client, symbol, rows, ours, attached)
            continue
        excess, manual_over, unproven = _excess(
            rows, ours, attached, held, _flat_proven(positions, traded, symbol))
        for row in rows:        # a sighting ends once the stop fits again
            if row.id not in {r.id for r, _ in excess}:
                _seen_over.pop(row.id, None)
        for row in manual_over:
            what = ("would ADD to the position" if held and (row.side > 0) == (held > 0)
                    else "has no position at FYERS to protect (it would open one)" if not held
                    else f"is for more, with any other stop placed by hand, than the "
                         f"{abs(held)} held")
            await send_critical_alert(
                f"stop-stray-manual:{row.id}",
                f"{symbol} (account {account_id}): a stop order {row.id} placed by hand "
                f"{what} (FYERS shows {held} held). It is yours, so nothing was changed. "
                f"Check it.")
        for row in unproven:
            await send_critical_alert(
                f"stop-stray-tradebook:{row.id}",
                f"{symbol} (account {account_id}): stop order {row.id} may be a stray (no "
                f"position shown), but FYERS' positions and trade book don't BOTH show that "
                f"nothing is held. It was NOT cancelled. Check FYERS.")
        for row, kind in excess:
            # The position's own stop is the one thing between it and a loss. It is cancelled
            # at once when today's fills in the trade book make it too large (they are exact);
            # when only the snapshot or the positions say so (no fill in the symbol today, or
            # the trade book is down: the row can trail the order book), on a second sight
            # (the same stop and the same held, a cycle apart). The others at once.
            if row.id in attached and not (
                    basis == orders.BOOKS and traded is not None and symbol in traded):
                sight = (row.quantity - row.filled, held)
                if _seen_over.get(row.id) != sight:
                    _seen_over[row.id] = sight
                    continue
            await _cancel_oversized(account_id, client, attached.get(row.id), symbol, row,
                                    abs(held), kind, quantity_ours=ours, attached=attached)


def _flat_proven(positions, traded, symbol: str) -> bool:
    """Positions readable and showing no position, AND the trade book readable and showing
    no unexited fill: the only proof that a stop has nothing to protect."""
    return (positions is not None and positions.get(symbol, 0) == 0
            and traded is not None and traded.get(symbol, 0) == 0)


async def _recorded_remaining(account_id, symbol: str) -> dict[int, int]:
    """The shares our records say are still open in the symbol, by the side of the stop that
    protects them (-1 for a long, 1 for a short): quantity less what was exited in part.
    Empty if there is none, or the database can't be read."""
    try:
        async with get_async_session() as session:
            rows = (await session.execute(select(Position).where(
                Position.account_id == account_id, Position.symbol == symbol,
                Position.status == "OPEN"))).scalars().all()
    except Exception as exc:
        logger.error("Open positions in %s can't be read: %s", symbol, exc)
        return {}
    out: dict[int, int] = {}
    for pos in rows:
        side = -1 if pos.direction.upper() == "LONG" else 1
        out[side] = out.get(side, 0) + pos.quantity - (pos.partial_exit_qty or 0)
    return out


async def _held_unconfirmed(account_id, client, symbol: str, rows: list, ours: set[str],
                            attached: dict[str, int]) -> None:
    """Neither the snapshot with the trade book, nor FYERS' positions, tell what is held in
    the symbol. More than one of OUR stops on the same side may together be more than the
    position, which could REVERSE it, so all of ours but the position's own are cancelled (a
    cancel can't open anything; unprotected and visible is better than possibly reversed),
    with a CRITICAL alert. With none attached: the ONE stop whose quantity equals what our
    records say is still open is kept (if exactly one does), the rest cancelled; if none
    matches, or two do, all of ours. Stops placed by hand are never touched."""
    if not any(r.id in ours and r.id not in attached for r in rows):
        return              # only positions' own stops: nothing to judge, nothing to say
    by_side: dict[int, list] = {}
    for row in rows:
        if row.id in ours:
            by_side.setdefault(row.side, []).append(row)
    recorded = await _recorded_remaining(account_id, symbol)
    kept_text = []
    batch = []
    for side, mine in by_side.items():
        if len(mine) < 2:
            continue
        keep = [r for r in mine if r.id in attached]
        if not keep:
            same = [r for r in mine if r.quantity - r.filled == recorded.get(side)]
            keep = same if len(same) == 1 else []
            kept_text.append(
                f"kept {same[0].id} ({recorded.get(side)}, the quantity our records show "
                f"open)" if keep else
                f"none of our {len(mine)} stops matches the {recorded.get(side, 0)} our "
                f"records show open, or several do, so all of ours are cancelled")
        batch += [r for r in mine if r not in keep]
    await send_critical_alert(
        f"stop-held-unknown:{account_id}:{symbol}",
        f"{symbol} (account {account_id}): what FYERS holds can't be confirmed (neither its "
        f"trade book with today's carried-in snapshot, nor its positions, tell), so its "
        f"stop-losses can't be checked against it."
        + (f" Several stops of ours on a side: {'; '.join(kept_text)}." if kept_text else
           (" The extra stops of ours are cancelled, the position's own is kept."
            if batch else "")))
    for row in batch:
        await _cancel_oversized(
            account_id, client, None, symbol, row, None,
            "is one of several of our stops on the same side, and what FYERS holds "
            "can't be confirmed", quantity_ours=ours, attached=attached, unconfirmed=True)


def _excess(rows: list, ours: set[str], attached: dict[str, int], net: int,
            flat_proven: bool = True) -> tuple[list[tuple[orders.StopRow, str]], list, list]:
    """(our stops to cancel, each with why, unattached first; the user's stops that are
    wrong; our stops that look like strays with no position, but with no proof, so they are
    only alerted) for one symbol's working stops with ``net`` (signed) held. With ``net`` 0
    a stop is a stray only if ``flat_proven`` (see `_flat_proven`)."""
    side = -1 if net > 0 else 1
    exits = [r for r in rows if net and r.side == side]
    wrong = [r for r in rows if not (net and r.side == side)]
    manual = [r for r in exits if r.id not in ours]
    room = abs(net) - sum(r.quantity - r.filled for r in manual)
    cancel = []
    unproven = []
    for r in wrong:
        if r.id in ours:
            if net or flat_proven:
                cancel.append((r, "would ADD to the position" if net else
                               "has nothing to protect: FYERS' positions and trade book "
                               "show no position"))
            else:
                unproven.append(r)
    # The position's own stop is the one to keep.
    for r in sorted((r for r in exits if r.id in ours), key=lambda r: r.id not in attached):
        covers = r.quantity - r.filled
        if covers <= room:
            room -= covers
        else:
            cancel.append((r, f"is for {covers}, more than is left to protect of the "
                              f"{abs(net)} held"))
    cancel = [(r, kind if r.id in attached else f"is a STRAY: it {kind}") for r, kind in cancel]
    cancel.sort(key=lambda c: c[0].id in attached)
    over = [r for r in wrong if r.id not in ours]
    if sum(r.quantity - r.filled for r in manual) > abs(net):
        over += manual
    return cancel, over, unproven


def _forget_quantity(position_id: int) -> None:
    _seen.pop(position_id, None)
    _uncovered.pop(position_id, None)


async def _check_quantity(account_id, pos: Position, row: orders.StopRow,
                          net_by_symbol: dict[str, int]) -> None:
    """A stop SMALLER than the position, seen twice in a row, is said. (A larger one is
    the business of `_sweep_stops`.)"""
    if pos.symbol not in net_by_symbol:
        return              # unreadable, or not listed: not proof of anything
    covers = row.quantity - row.filled
    kind, held = quantity_state(pos.direction, covers, net_by_symbol[pos.symbol])
    if kind != SHORT:
        _forget_quantity(pos.id)
        return
    if _seen.get(pos.id) != (kind, covers, held):
        _seen[pos.id] = (kind, covers, held)        # first sight: look again next cycle
        _uncovered.pop(pos.id, None)
        return
    _uncovered[pos.id] = held - covers
    await send_critical_alert(
        f"stop-short:{pos.id}",
        f"{pos.symbol} (account {account_id}): FYERS shows {held} held but its "
        f"stop-loss covers only {covers}. {held - covers} have NO STOP-LOSS. Check FYERS "
        f"and fix the stop-loss; nothing was changed.")


async def _cancel_oversized(account_id, client, pos_id: int | None, symbol: str,
                            row: orders.StopRow, held: int | None, kind: str, **kwargs) -> None:
    """`_cancel_oversized_locked` under the position lock and the symbol's stop lock (in that
    order), so no other stop-loss decision for the symbol runs between its judgement and the
    replacement."""
    from backend.api.routes.paper_trading import _position_lock
    try:
        async with _position_lock, orders.stop_lock(account_id, symbol):
            await _cancel_oversized_locked(
                account_id, client, pos_id, symbol, row, held, kind, **kwargs)
    except orders.StopLockBusy as exc:
        logger.warning("Stop %s (%s) not judged this cycle: %s", row.id, symbol, exc)


async def _cancel_oversized_locked(account_id, client, pos_id: int | None, symbol: str,
                                   row: orders.StopRow, held: int | None, kind: str, *,
                                   quantity_ours: set[str] | None = None,
                                   attached: dict[str, int] | None = None,
                                   unconfirmed: bool = False) -> None:
    """Cancel a stop-loss that FYERS has no room for, is on the wrong side, or is a stray
    (``pos_id`` None: no position of ours owns it), and hold the symbol. With
    ``quantity_ours`` (a quantity cancel) it is judged again, and a position left with
    less stop than it holds gets ONE for the part that no other stop covers (held less every
    other working stop on the exit side, the user's included), only on FYERS' word that
    the cancelled one is CANCELLED. ``unconfirmed``: what is held can't be told (``held``
    None); it is still one of several of ours on its side."""
    key = row.id if pos_id is None else pos_id
    tried = _cancel_attempts.get(row.id, 0)
    existing = await orders.known_hold(account_id, symbol)
    if existing is not None and existing.state == orders.REVERSED:
        return                  # it may be reversed: nothing more is done
    covers = row.quantity - row.filled
    why = (f"its stop-loss at FYERS ({row.id}) {kind}: FYERS shows {held} held"
           if held is not None else f"its stop-loss at FYERS ({row.id}) {kind}")
    if tried >= MAX_CANCEL_ATTEMPTS:
        await send_critical_alert(
            f"stop-over-gave-up:{key}",
            f"{symbol} (account {account_id}): {why}, and {tried} cancels did not finish. "
            f"CHECK FYERS NOW; cancel it there.")
        return
    async with get_async_session() as session:
        pos = None if pos_id is None else (await session.execute(select(Position).where(
            Position.id == pos_id, Position.status == "OPEN",
            Position.sl_order_id == row.id))).scalars().first()
        fresh = orders.stop_row(client, row.id)
        if (pos_id is not None and pos is None) or not isinstance(fresh, orders.StopRow) \
                or not fresh.working:
            return              # it changed while this waited: the next cycle decides
        if quantity_ours is not None:
            positions = orders.positions_net(client)
            traded = orders.traded_net_by_symbol(client)
            stops = orders.working_stops_in(client, symbol)
            if stops is None:
                return
            carried = await orders.carried_in(account_id)
            now, _ = orders.held_judgement(account_id, symbol, positions, traded, carried)
            if unconfirmed:
                # The batch was decided together by `_held_unconfirmed`; each is cancelled
                # while it is still unknown what is held.
                if held is not None or now is not None:
                    return      # no longer so: the next cycle decides
            else:
                if now is None or row.id not in {r.id for r, _ in _excess(
                        stops, quantity_ours, attached or {}, now,
                        _flat_proven(positions, traded, symbol))[0]}:
                    return      # no longer so: the next cycle decides
        _cancel_attempts[row.id] = tried + 1
        # Record before acting: the hold is in force from here, restart or not.
        await orders.set_hold(account_id, symbol, orders.OVERSIZED, why, stop_order_id=row.id,
                              stop_quantity=covers, held_quantity=held, session=session)
        await session.commit()
        await send_critical_alert(
            f"stop-over:{key}",
            f"{symbol} (account {account_id}): {why}. Cancelling it, and nothing else is sent "
            f"in {symbol} until it is settled.")
        ended = await orders.cancel_and_confirm(
            client, account_id, row.id, why, quantity=row.quantity)
        if ended is None:
            try:
                await orders.store.cancel_unconfirmed(account_id, row.id, True)
            except Exception as exc:
                logger.error("Could not mark %s's cancel unconfirmed: %s", row.id, exc)
            await send_critical_alert(
                f"stop-over-doubt:{key}",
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
                f"stop-over-filled:{key}",
                f"{symbol} (account {account_id}): the oversized stop-loss {row.id} FILLED "
                f"({ended['filled']} of {covers}) while it was being cancelled. The position "
                f"may now be CHANGED (doubled or reversed). CHECK FYERS NOW. Nothing more is sent in {symbol}.")
            return
        await orders.store.finish_order(account_id, row.id, orders.CANCELLED, session)
        _cancel_attempts.pop(row.id, None)
        # What is held now, not before the cancel (`orders.judge_held`).
        net, _ = orders.held_judgement(
            account_id, symbol, orders.positions_net(client),
            orders.traded_net_by_symbol(client), await orders.carried_in(account_id))
        if net is not None:
            held = abs(net)
        held_text = "an unconfirmed number of shares" if held is None else str(held)
        if pos is not None:
            pos.sl_order_id = None
            _forget_quantity(pos_id)
        await orders.set_hold(
            account_id, symbol, orders.NO_STOP,
            (f"its stray stop-loss {row.id} was cancelled; {held_text} held" if pos_id is None
             else f"its oversized stop-loss was cancelled; {held_text} held have NO "
                  f"STOP-LOSS"),
            held_quantity=held, session=session)
        await session.commit()
        if pos is not None and quantity_ours is not None and net \
                and ended["status"] == orders.CANCELLED_AT_FYERS and (net > 0) == (row.side < 0):
            # Every other stop still working on the exit side counts (the user's too): the
            # new one covers only what they leave.
            others = orders.working_stops_in(client, symbol)
            remainder = None if others is None else abs(net) - sum(
                r.quantity - r.filled for r in others if r.side == row.side)
            placed = (await _place_again(account_id, client, symbol, fresh, remainder)
                      if remainder and remainder > 0 else None)
            if placed:
                pos.sl_order_id = placed
                await session.commit()
                await send_critical_alert(
                    f"stop-resized:{key}",
                    f"{symbol} (account {account_id}): its stop-loss was for {covers} but "
                    f"{abs(net)} are held. It is cancelled (confirmed) and a new one for "
                    f"{remainder} at {fresh.trigger:g} is placed ({placed})"
                    + ("." if remainder == abs(net) else
                       f"; the other {abs(net) - remainder} are covered by stops placed "
                       f"by hand."))
                return
    if pos_id is None:
        await send_critical_alert(
            f"stop-over-cancelled:{key}",
            f"{symbol} (account {account_id}): its STRAY stop-loss {row.id} ({kind}) is "
            f"CANCELLED (confirmed). FYERS shows {held_text} held. The symbol stays held until "
            f"FYERS shows it settled.")
        return
    await send_critical_alert(
        f"stop-over-cancelled:{key}",
        f"{symbol} (account {account_id}): its stop-loss was larger than the position (or on "
        f"the wrong side) and is CANCELLED (confirmed). The {held_text} held have NO STOP-LOSS: "
        f"place one on the dashboard (it is sized from what FYERS holds).")


async def _place_again(account_id, client, symbol: str, old: orders.StopRow,
                       quantity: int) -> str | None:
    """ONE stop-loss for ``quantity`` at the cancelled one's trigger, through orders.send
    (which refuses it if other stops are working or FYERS shows no room)."""
    payload = {
        "symbol": symbol, "qty": quantity, "type": 3, "side": old.side,
        "productType": "INTRADAY", "limitPrice": 0, "stopPrice": old.trigger,
        "validity": "DAY", "disclosedQty": 0, "offlineOrder": False,
    }
    resp = await orders.send_stop(client, account_id, payload)
    return resp.order_id if resp.success else None


async def _settle_holds(account_id, client, positions: dict[str, int] | None) -> None:
    """Release each hold on FYERS' word only.

    A hold from today: the working stops cover exactly what is held (so also: nothing held
    and nothing working). A hold from an earlier day, or one where the position may be
    reversed: only if FYERS shows NO position (a row for the symbol at net 0) and NO
    working order in it. A symbol with no row, or anything unreadable, keeps the hold; a
    kept hold from an earlier day is alerted, and shows on the dashboard."""
    try:
        holds = await orders.holds_for(account_id)
    except Exception as exc:
        logger.error("Holds can't be read: %s", exc)
        return
    if positions is None:
        for hold in holds:      # FYERS' positions can't be read: nothing is released
            await _alert_if_stale(account_id, hold)
        return
    for hold in holds:
        net = positions.get(hold.symbol)
        stale = hold.from_an_earlier_day
        if net is None:         # no row for it: not proof of anything (nor is no row today)
            await _alert_if_stale(account_id, hold)
            continue
        working = orders.working_orders_in(client, hold.symbol)
        if working is None:
            await _alert_if_stale(account_id, hold)
            continue
        if stale or hold.state == orders.REVERSED:
            if net == 0 and working == 0:
                await _release(account_id, hold, "FYERS shows no position and no working order")
            else:
                await _alert_if_stale(account_id, hold)
            continue
        stops = orders.working_stops_in(client, hold.symbol)
        if stops is None:
            continue
        held = abs(net)
        covers = sum(r.quantity - r.filled for r in stops
                     if net == 0 or r.side == (-1 if net > 0 else 1))
        if covers == held:
            await _release(account_id, hold, f"FYERS shows its stop-loss covering the {held} held")
        elif held < (hold.held_quantity or held + 1):
            await orders.set_hold(account_id, hold.symbol, hold.state, hold.why,
                                  held_quantity=held)


async def sweep_holds(clients: dict, already_checked: set[str] = frozenset()) -> None:
    """Look after the holds of every account that has any, whether or not it has positions
    today (a hold outlives its day): at startup, and every cycle of the monitor. An account
    with no usable FYERS client keeps its holds, and says so."""
    from backend.services.order_recovery import broker_positions
    try:
        await orders.reconcile_pending_releases()
        holds = await orders.all_holds()
        # A hold the journal has but the database lacks (its row was never written): bring
        # it into the database, where every gate and the settle rules look.
        known = {(h.account_id, h.symbol) for h in holds}
        pending = orders.journal_pending_releases()     # (left: DB unreadable or row present)
        for (account_id, symbol), state in orders.journal_holds().items():
            if (account_id, symbol) not in known and (account_id, symbol) not in pending:
                await orders.set_hold(account_id, symbol, state,
                                      "carried over from the order journal: its database "
                                      "row was not written")
        holds = await orders.all_holds()
    except Exception as exc:
        logger.error("Holds can't be read: %s", exc)
        return
    for account_id in sorted({h.account_id for h in holds} - set(already_checked)):
        client = clients.get(account_id)
        try:
            if client is None or getattr(client, "_fyers_model", None) is None:
                for hold in [h for h in holds if h.account_id == account_id]:
                    await _alert_if_stale(account_id, hold)
                continue
            await _settle_holds(account_id, client, broker_positions(client))
        except Exception as exc:
            logger.error("Holds of account %s not looked after: %s", account_id, exc)


async def _release(account_id, hold: orders.Hold, why: str) -> None:
    try:
        await orders.release_hold(account_id, hold.symbol)
    except Exception as exc:         # (the hold stays; orders.release_hold has alerted)
        logger.error("%s (account %s): the hold was NOT released: %s", hold.symbol,
                     account_id, exc)
        return
    logger.warning("%s (account %s): %s; released the hold", hold.symbol, account_id, why)


async def _alert_if_stale(account_id, hold: orders.Hold) -> None:
    if hold.from_an_earlier_day:
        await send_critical_alert(
            f"stale-hold:{account_id}:{hold.symbol}",
            f"{hold.symbol} (account {account_id}) is STILL ON HOLD from an earlier day "
            f"({hold.state}: {hold.why}). FYERS has not shown it flat with no working order, "
            f"so it stays held and nothing is sent in it. Check FYERS.")


async def _record(session, pos: Position, row: orders.StopRow) -> None:
    limit = row.limit if row.limit > 0 else None
    if pos.sl_order_type == row.type and (
            pos.sl_limit_price is None) == (limit is None) and (
            limit is None or abs(float(pos.sl_limit_price) - limit) < 1e-6):
        return
    logger.info("Stop-loss %s (%s): FYERS shows %s", row.id, pos.symbol, row.describe())
    pos.sl_order_type = row.type
    pos.sl_limit_price = limit


def _expected(pos: Position) -> tuple[int, float | None]:
    """The side its stop-loss order must have (opposite the position) and the trigger
    we recorded for it."""
    side = -1 if pos.direction.upper() == "LONG" else 1
    return side, (float(pos.sl_price) if pos.sl_price is not None else None)


async def _check_expectation(account_id, pos: Position, row: orders.StopRow) -> bool:
    """Is the working stop what WE expect: opposite side, our recorded trigger (give or
    take the exchange's tick rounding) and, for a stop-limit, a protective limit? If not,
    the position has no stop-loss as far as protection goes: CRITICAL alert and the
    no-stop-loss banner. Returns True if it is on the WRONG SIDE (it would add to the
    position: the caller cancels it, as for an oversized one)."""
    from backend.core.tick_size import tick_for
    side, trigger = _expected(pos)
    if trigger is None:
        trigger = row.trigger
    try:
        tolerance = float(tick_for(pos.symbol, trigger)) + 0.005
    except Exception:
        tolerance = 0.055
    ok, why = orders.stop_protects(row, trigger, row.quantity, side, tolerance)
    if ok:
        _not_protecting.pop(pos.id, None)
        _bad_seen.pop(pos.id, None)
        return False
    if row.side == side and _bad_seen.get(pos.id) != why:
        # Wrong trigger or limit: the same finding must be seen in two cycles in a row (a
        # trail may be mid-update). A wrong SIDE is acted on at once.
        _bad_seen[pos.id] = why
        return False
    _bad_seen[pos.id] = why
    _not_protecting[pos.id] = why
    await send_critical_alert(
        f"stop-not-protective:{pos.id}",
        f"{pos.symbol} (account {account_id}): its stop-loss is NOT what we expect, so the "
        f"position is NOT PROTECTED: {why}. Check FYERS.")
    return row.side != side


def _wrong_side_held(pos: Position, net_by_symbol) -> int:
    """The held quantity, for a wrong-side stop (acted on at once: it would add to the
    position, and the order book shows it). A positions response with no row for the
    symbol (lagging, partial) is no reason to leave it working: 0 held for now. This is only
    what the hold records first; after the cancel it is read again (`orders.judge_held`),
    which is what limits a stop placed afterwards."""
    return max(net_by_symbol.get(pos.symbol, 0) * (1 if pos.direction.upper() == "LONG" else -1), 0)
