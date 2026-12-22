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
stops together, against what the TRADE book shows held (it updates before the positions; a
symbol with no trade today is carried in, and the positions say). Exit-side stops, ours and
the user's, must not exceed it: ours that don't fit are cancelled at once (the position's
own is kept first), as is one that would ADD or has nothing to protect; the symbol is held,
CRITICAL alert. A position left with no stop at all, its cancel shown by FYERS and the
quantity by the trade book, gets ONE new stop for exactly that at the same trigger. A stop
the user placed by hand is never cancelled (alert only). Trade book unreadable: nothing is
cancelled for its quantity (one that would ADD still is), an alert.

No stop-loss is placed or changed (`orders.send_stop`, `orders.modify_stop`) unless the
working exit-side stops plus it fit inside what the trade book shows held.

A hold keeps entries and closes out of the symbol. Every cycle each hold is checked
against FYERS and released only on its word. Today's: the working stops cover exactly
what is held ("no position and no working stop" included). One from an earlier day, or
a REVERSED one: only if positions AND the order book are read and show no position and
no working order in the symbol. Otherwise it stays (alerted CRITICAL once it is from an
earlier day, and listed on the dashboard). A hold never lapses by date alone.

Nothing is done on a price that wasn't fetched in this cycle, or when FYERS' order book
can't be read or shows the stop ended (the no-stop-loss alert covers those). A stop too
SMALL, or a position's own stop too large where only the POSITIONS say so (no trade today),
must be seen in two cycles in a row: FYERS' positions can trail its order book by a moment
after a fill. When the trade book shows the quantity, one cycle is enough. A symbol FYERS
doesn't list among its positions, or positions that can't be read, say nothing.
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
    from backend.services.order_recovery import broker_positions
    try:
        held_symbols = {h.symbol for h in await orders.holds_for(account_id)}
    except Exception as exc:
        logger.error("Holds can't be read: %s", exc)
        return          # nothing can be decided, and nothing is sent
    positions = broker_positions(client)                # None: unreadable, says nothing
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


async def _sweep_stops(account_id, client, positions: dict[str, int] | None,
                       attached: dict[str, int]) -> None:
    """Start from the order book, not from our positions: every working stop there, per
    symbol, together. ``attached``: stop order id -> the open position that owns it.

    What is held comes from the trade book (it updates before the positions do; a symbol
    it has no trade for is carried in, and the positions say). Working stops on the exit
    side, ours and the user's together, must not exceed it: ours that don't fit are
    cancelled at once (the attached one is kept first), one that would ADD or has nothing
    to protect too. A stop the user placed by hand is never touched: alert only. A trade
    book that can't be read: nothing is cancelled for its quantity (one that would ADD
    still is), and an alert. An order book that can't be read: an alert."""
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
    if not by_symbol:
        return
    traded = orders.traded_net_by_symbol(client)        # None: unreadable
    async with get_async_session() as session:
        directions = {s: d for s, d in (await session.execute(select(
            Position.symbol, Position.direction).where(
            Position.account_id == account_id, Position.status == "OPEN"))).all()}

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
        listed = (positions or {}).get(symbol)
        if traded is None:
            await _without_trade_book(account_id, client, symbol, rows, ours, attached,
                                      listed or 0, directions.get(symbol, ""))
            continue
        net = traded.get(symbol, listed)
        excess, manual_over = _excess(rows, ours, attached, net)
        for row in rows:        # a sighting ends once the stop fits again
            if row.id not in {r.id for r, _ in excess}:
                _seen_over.pop(row.id, None)
        for row in manual_over:
            what = ("would ADD to the position" if net and (row.side > 0) == (net > 0)
                    else "has no position at FYERS to protect (it would open one)" if not net
                    else f"is for more, with any other stop placed by hand, than the "
                         f"{abs(net)} held")
            await send_critical_alert(
                f"stop-stray-manual:{row.id}",
                f"{symbol} (account {account_id}): a stop order {row.id} placed by hand "
                f"{what} (FYERS shows {net or 0} held). It is yours, so nothing was changed. "
                f"Check it.")
        for row, kind in excess:
            # With no trade today only the positions say so, and they can trail: the
            # position's own stop is then cancelled on the second sight, not the first.
            if row.id in attached and symbol not in traded:
                sight = (row.quantity - row.filled, net)
                if _seen_over.get(row.id) != sight:
                    _seen_over[row.id] = sight
                    continue
            await _cancel_oversized(account_id, client, attached.get(row.id), symbol, row,
                                    abs(net or 0), kind, quantity_ours=ours,
                                    attached=attached)


def _excess(rows: list, ours: set[str], attached: dict[str, int],
            net: int | None) -> tuple[list[tuple[orders.StopRow, str]], list]:
    """(our stops to cancel, each with why, unattached first; the user's stops that are
    wrong) for one symbol's working stops with ``net`` (signed) held; None: nothing says."""
    if net is None:         # no trade today and no positions row
        return ([(r, "is a STRAY: the trade book shows no filled entry for it")
                 for r in rows if r.id in ours and r.id not in attached],
                [r for r in rows if r.id not in ours])
    side = -1 if net > 0 else 1
    exits = [r for r in rows if net and r.side == side]
    wrong = [r for r in rows if not (net and r.side == side)]
    manual = [r for r in exits if r.id not in ours]
    room = abs(net) - sum(r.quantity - r.filled for r in manual)
    cancel = []
    for r in wrong:
        if r.id in ours:
            cancel.append((r, "would ADD to the position" if net else
                           "has nothing to protect: the trade book shows its position "
                           "already fully exited"))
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
    return cancel, over


async def _without_trade_book(account_id, client, symbol, rows, ours, attached, net,
                              direction) -> None:
    """The trade book can't be read: only a stop that would ADD to the position is
    cancelled (a cancel can't open anything). Everything else: an alert."""
    sign = (net > 0) - (net < 0)
    db_sign = {"LONG": 1, "SHORT": -1}.get(str(direction).upper(), 0)
    covered = 0
    for row in rows:
        adds = (sign or db_sign) != 0 and row.side == (sign or db_sign)
        if adds and row.id in ours:
            if row.id not in attached:          # (an attached one: the wrong-side rule)
                await _cancel_oversized(account_id, client, None, symbol, row, abs(net),
                                        "is a STRAY: it would ADD to the position")
            continue
        if sign and row.side == -sign:
            covered += row.quantity - row.filled
        elif row.id not in ours:
            await send_critical_alert(
                f"stop-stray-manual:{row.id}",
                f"{symbol} (account {account_id}): a stop order {row.id} placed by hand "
                f"{'would ADD to the position' if adds else 'has no position to protect'} "
                f"(FYERS shows {net} held). It is yours, so nothing was changed. Check it.")
        elif row.id not in attached:
            await send_critical_alert(
                f"stop-stray-tradebook:{row.id}",
                f"{symbol} (account {account_id}): stop order {row.id} has no position "
                f"in FYERS' positions, and the trade book can't be read to tell whether "
                f"it is a stray. It was NOT cancelled. Check FYERS.")
    if sign and covered > abs(net):
        await send_critical_alert(
            f"stop-over-tradebook:{account_id}:{symbol}",
            f"{symbol} (account {account_id}): working stops cover {covered} but FYERS' "
            f"positions show {abs(net)} held, and the trade book can't be read to confirm "
            f"it. Nothing was cancelled or placed. Check FYERS now.")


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
                            row: orders.StopRow, held: int, kind: str, *,
                            quantity_ours: set[str] | None = None,
                            attached: dict[str, int] | None = None) -> None:
    """Cancel a stop-loss that FYERS has no room for, is on the wrong side, or is a stray
    (``pos_id`` None: no position of ours owns it), and hold the symbol. With
    ``quantity_ours`` (a quantity cancel) it is judged again under the lock, and a position
    left with no stop at all gets ONE for what the trade book shows held."""
    from backend.api.routes.paper_trading import _position_lock
    key = row.id if pos_id is None else pos_id
    tried = _cancel_attempts.get(row.id, 0)
    existing = await orders.known_hold(account_id, symbol)
    if existing is not None and existing.state == orders.REVERSED:
        return                  # it may be reversed: nothing more is done
    covers = row.quantity - row.filled
    why = f"its stop-loss at FYERS ({row.id}) {kind}: FYERS shows {held} held"
    if tried >= MAX_CANCEL_ATTEMPTS:
        await send_critical_alert(
            f"stop-over-gave-up:{key}",
            f"{symbol} (account {account_id}): {why}, and {tried} cancels did not finish. "
            f"CHECK FYERS NOW; cancel it there.")
        return
    async with _position_lock, get_async_session() as session:
        pos = None if pos_id is None else (await session.execute(select(Position).where(
            Position.id == pos_id, Position.status == "OPEN",
            Position.sl_order_id == row.id))).scalars().first()
        fresh = orders.stop_row(client, row.id)
        if (pos_id is not None and pos is None) or not isinstance(fresh, orders.StopRow) \
                or not fresh.working:
            return              # it changed while this waited: the next cycle decides
        if quantity_ours is not None:
            from backend.services.order_recovery import broker_positions
            traded = orders.traded_net_by_symbol(client)
            stops = orders.working_stops_in(client, symbol)
            if traded is None or stops is None:
                return
            now = traded.get(symbol, (broker_positions(client) or {}).get(symbol))
            if row.id not in {r.id for r, _ in _excess(stops, quantity_ours,
                                                       attached or {}, now)[0]}:
                return          # no longer so: the next cycle decides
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
        # What is held now, not before the cancel; only the trade book's word counts.
        traded = orders.traded_net_by_symbol(client)
        net = None if traded is None else traded.get(symbol)
        if net is not None:
            held = abs(net)
        if pos is not None:
            pos.sl_order_id = None
            _forget_quantity(pos_id)
        await orders.set_hold(
            account_id, symbol, orders.NO_STOP,
            (f"its stray stop-loss {row.id} was cancelled; {held} held" if pos_id is None
             else f"its oversized stop-loss was cancelled; {held} held have NO STOP-LOSS"),
            held_quantity=held, session=session)
        await session.commit()
        if pos is not None and quantity_ours is not None and net \
                and ended["status"] == orders.CANCELLED_AT_FYERS and (net > 0) == (row.side < 0):
            placed = await _place_again(account_id, client, symbol, fresh, abs(net))
            if placed:
                pos.sl_order_id = placed
                await session.commit()
                await send_critical_alert(
                    f"stop-resized:{key}",
                    f"{symbol} (account {account_id}): its stop-loss was for {covers} but "
                    f"{abs(net)} are held. It is cancelled (confirmed) and a new one for "
                    f"{abs(net)} at {fresh.trigger:g} is placed ({placed}).")
                return
    if pos_id is None:
        await send_critical_alert(
            f"stop-over-cancelled:{key}",
            f"{symbol} (account {account_id}): its STRAY stop-loss {row.id} ({kind}) is "
            f"CANCELLED (confirmed). FYERS shows {held} held. The symbol stays held until "
            f"FYERS shows it settled.")
        return
    await send_critical_alert(
        f"stop-over-cancelled:{key}",
        f"{symbol} (account {account_id}): its stop-loss was larger than the position (or on "
        f"the wrong side) and is CANCELLED (confirmed). The {held} held have NO STOP-LOSS: "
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
    what the hold records first; after the cancel it is re-read from the trade book, which
    is what limits a stop placed afterwards."""
    return max(net_by_symbol.get(pos.symbol, 0) * (1 if pos.direction.upper() == "LONG" else -1), 0)
