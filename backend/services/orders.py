"""Send orders to FYERS at most once. Nothing is ever sent again.

Every order is an "intent" with a unique tag, saved in ``order_intents``
before it is sent; if it can't be saved it isn't sent. Its status only ever
moves forward (``IntentStore.mark`` is the one place that changes it):

    CREATED -> SENDING -> ACCEPTED | REJECTED | UNKNOWN
                          ACCEPTED -> FILLED | CANCELLED | RESOLVED
                          UNKNOWN  -> whatever FYERS later says, or RESOLVED

SENDING is on record before FYERS is called: in the database or, if that has
just failed, in a local journal file. So CREATED (and not in the journal) means
never sent, and such an order may be withdrawn: CREATED -> CANCELLED.

FYERS gets the tag with the order, so when an answer is lost the order can be
looked for. NOT FINDING IT PROVES NOTHING: FYERS' books can lag. It stays
UNKNOWN, its symbol takes no new trades, and order_recovery.py keeps looking
for ORDER_RECONCILE_SECONDS before asking the user (the Resolve button). Only
FYERS' own rejection of that very order means it was not placed.

After a start, an account sends nothing until its broker state was readable.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time as clock
import uuid
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from backend.core.config import get_settings
from backend.database import get_async_session
from backend.services.broker_api import OrderResponse
from backend.services.critical_alert import send_critical_alert

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))

ENTRY, STOP_LOSS, CLOSE = "ENTRY", "STOP_LOSS", "CLOSE"
CREATED, SENDING, ACCEPTED, REJECTED, UNKNOWN, FILLED, CANCELLED, RESOLVED = (
    "CREATED", "SENDING", "ACCEPTED", "REJECTED", "UNKNOWN", "FILLED", "CANCELLED", "RESOLVED")

# The only moves there are. Staying put is not a move.
TRANSITIONS: dict[str, frozenset[str]] = {
    CREATED: frozenset({SENDING, CANCELLED}),
    SENDING: frozenset({ACCEPTED, REJECTED, UNKNOWN}),
    ACCEPTED: frozenset({FILLED, CANCELLED, RESOLVED}),
    UNKNOWN: frozenset({ACCEPTED, REJECTED, FILLED, CANCELLED, RESOLVED}),
    REJECTED: frozenset(), FILLED: frozenset(), CANCELLED: frozenset(), RESOLVED: frozenset(),
}
ACTIVE = frozenset({CREATED, SENDING, ACCEPTED, UNKNOWN})


class IllegalTransition(RuntimeError):
    """An order's status can't go back, or skip ahead."""


class ActiveCloseExists(RuntimeError):
    """That position already has a close order that isn't finished."""


def check_transition(tag: str, old: str, new: str) -> None:
    if new not in TRANSITIONS[old]:
        raise IllegalTransition(f"order {tag}: {old} -> {new} is not allowed")


def steps_to(old: str, new: str) -> list[str]:
    """The moves that record ``new``, when several facts arrive at once.

    E.g. a crash left CREATED and FYERS lists the order: it was SENDING, too.
    """
    if old == new:
        return []
    if old == CREATED and new not in TRANSITIONS[CREATED]:
        return [SENDING, *steps_to(SENDING, new)]
    if old == SENDING and new in (FILLED, CANCELLED):
        return [ACCEPTED, new]
    if old == SENDING and new == RESOLVED:
        return [UNKNOWN, new]
    if old == ACCEPTED and new == REJECTED:
        return [CANCELLED]      # the exchange refused what FYERS had accepted
    return [new]

# FYERS order-book statuses.
ORDER_LIVE = frozenset({4, 6})      # in transit, pending
ORDER_DEAD = frozenset({1, 5, 7})   # cancelled, rejected, expired

# After a lost answer: look straight away at these intervals, then every
# _POLL_SECONDS until _LOOK_UP_SECONDS are up. That is only the start of the
# reconciliation window: callers may be holding a lock other closes need, so
# the rest of it is done by order_recovery.py in the background.
_LOOK_UP_DELAYS = (1.0, 2.0, 4.0)
_POLL_SECONDS = 2.0
_LOOK_UP_SECONDS = 10.0

ABSENT, UNREADABLE = "absent", "unreadable"


@dataclass(frozen=True)
class Intent:
    tag: str
    account_id: str
    symbol: str
    purpose: str
    status: str
    parent_tag: str | None
    request: dict | None
    order_id: str | None
    created_at: datetime
    payload: dict | None = None
    position_id: int | None = None

    @property
    def age(self) -> float:
        return (datetime.now(timezone.utc) - self.created_at).total_seconds()

    @property
    def may_exist(self) -> bool:
        """FYERS may have it, or have had it."""
        return self.status not in (CREATED, REJECTED) and not (
            self.status == CANCELLED and self.order_id is None)     # withdrawn


def _midnight() -> datetime:
    return datetime.combine(datetime.now(IST).date(), time.min, IST)


class IntentStore:
    """order_intents. Each call commits by itself: it must survive a crash."""

    _COLUMNS = ("tag, account_id, symbol, purpose, status, parent_tag, request, "
                "order_id, created_at, payload, position_id")
    # Today's only: day orders don't outlive the day, nor does the order book.
    _TODAY = "created_at >= :midnight"
    # A stop-loss that is ACCEPTED is doing its job; anything else unfinished
    # blocks new trades in its symbol.
    _UNRESOLVED = ("(status IN ('CREATED', 'SENDING', 'UNKNOWN') "
                   "OR (status = 'ACCEPTED' AND purpose IN ('ENTRY', 'CLOSE')))")
    _UNFINISHED = "status IN ('CREATED', 'SENDING', 'ACCEPTED', 'UNKNOWN')"

    async def record(self, tag, account_id, symbol, purpose, payload, parent, request,
                     position_id=None) -> None:
        """Save a new order. Raises ActiveCloseExists for a second close."""
        try:
            async with self._session() as s:
                await s.execute(text(
                    "INSERT INTO order_intents (tag, account_id, symbol, purpose, parent_tag, "
                    "payload, request, position_id) VALUES (:t, :a, :s, :p, :parent, "
                    "CAST(:payload AS JSONB), CAST(:request AS JSONB), :position)"),
                    {"t": tag, "a": account_id, "s": symbol, "p": purpose, "parent": parent,
                     "payload": json.dumps(payload, default=str), "position": position_id,
                     "request": json.dumps(request, default=str) if request else None})
                await s.commit()
        except IntegrityError as exc:
            if "one_active_close" in str(exc):
                raise ActiveCloseExists(
                    f"{symbol} already has a close order that isn't finished") from exc
            raise

    async def mark(self, tag, status, order_id=None, message=None, session=None) -> None:
        """Move an order to ``status``: the only code that changes one.

        With ``session``, as part of the caller's transaction. Raises
        IllegalTransition; recording the status it already has is fine.
        """
        if session is None:
            async with self._session() as s:
                await self._mark(s, tag, status, order_id, message)
                await s.commit()
        else:
            await self._mark(session, tag, status, order_id, message)

    async def _mark(self, s, tag, status, order_id, message) -> None:
        old = (await s.execute(text(
            "SELECT status FROM order_intents WHERE tag = :t FOR UPDATE"), {"t": tag})).scalar()
        if old is None:
            raise LookupError(f"no order {tag}")
        if old != status:
            check_transition(tag, old, status)
        await s.execute(text(
            "UPDATE order_intents SET status = :s, order_id = COALESCE(:o, order_id), "
            "message = COALESCE(:m, message), updated_at = NOW() WHERE tag = :t"),
            {"t": tag, "s": status, "o": order_id or None, "m": message or None})

    async def attempted(self, tag) -> None:
        """It is about to be handed to FYERS. Raises if it ever was before."""
        async with self._session() as s:
            old = (await s.execute(text(
                "SELECT status FROM order_intents WHERE tag = :t FOR UPDATE"),
                {"t": tag})).scalar()
            if old != CREATED:      # SENDING -> SENDING would be a second try
                raise IllegalTransition(f"order {tag} is {old}: it can't be sent again")
            await self._mark(s, tag, SENDING, None, None)
            await s.commit()

    async def finish_order(self, account_id, order_id, status, session) -> None:
        """An order is filled or gone, and ``session`` accounts for it.

        (Nothing to do for an order that isn't ours.)
        """
        tag = (await session.execute(text(
            "SELECT tag FROM order_intents WHERE account_id = :a AND order_id = :o "
            "AND status IN ('ACCEPTED', 'UNKNOWN')"),
            {"a": str(account_id), "o": str(order_id)})).scalar()
        if tag is not None:
            await self._mark(session, tag, status, None, None)

    async def by_order_id(self, account_id, order_id) -> Intent | None:
        async with get_async_session() as s:
            row = (await s.execute(text(
                f"SELECT {self._COLUMNS} FROM order_intents "
                "WHERE account_id = :a AND order_id = :o ORDER BY created_at DESC LIMIT 1"),
                {"a": str(account_id), "o": str(order_id)})).mappings().first()
        return Intent(**row) if row else None

    async def expired(self) -> list[Intent]:
        """Unfinished orders from earlier days."""
        async with get_async_session() as s:
            rows = (await s.execute(text(
                f"SELECT {self._COLUMNS} FROM order_intents "
                f"WHERE created_at < :midnight AND {self._UNFINISHED}"),
                {"midnight": _midnight()})).mappings().all()
        return [Intent(**r) for r in rows]

    @asynccontextmanager
    async def _session(self):
        async with get_async_session() as s:
            # Never wait forever for a row a caller's transaction has locked.
            await s.execute(text("SET LOCAL lock_timeout = '3s'"))
            yield s

    async def unresolved(self, account_id=None, symbol=None) -> list[Intent]:
        return await self._select(self._UNRESOLVED, account_id, symbol)

    async def unfinished(self, account_id=None, symbol=None) -> list[Intent]:
        return await self._select(self._UNFINISHED, account_id, symbol)

    async def get(self, tag) -> Intent | None:
        async with get_async_session() as s:
            row = (await s.execute(text(
                f"SELECT {self._COLUMNS} FROM order_intents WHERE tag = :t"),
                {"t": tag})).mappings().first()
        return Intent(**row) if row else None

    async def _select(self, which, account_id, symbol) -> list[Intent]:
        sql = f"SELECT {self._COLUMNS} FROM order_intents WHERE {self._TODAY} AND {which}"
        params: dict = {"midnight": _midnight()}
        if account_id is not None:
            sql += " AND account_id = :a"
            params["a"] = str(account_id)
        if symbol is not None:
            sql += " AND symbol = :s"
            params["s"] = symbol
        async with get_async_session() as s:
            rows = (await s.execute(text(sql + " ORDER BY created_at"), params)).mappings().all()
        return [Intent(**r) for r in rows]

    async def last_child(self, parent, purpose) -> Intent | None:
        async with get_async_session() as s:
            row = (await s.execute(text(
                f"SELECT {self._COLUMNS} FROM order_intents WHERE parent_tag = :t "
                "AND purpose = :p ORDER BY created_at DESC LIMIT 1"),
                {"t": parent, "p": purpose})).mappings().first()
        return Intent(**row) if row else None


store = IntentStore()

# Entries this process is in the middle of placing; recovery leaves them be.
_in_progress: set[str] = set()


@contextmanager
def in_progress(tag: str):
    _in_progress.add(tag)
    try:
        yield
    finally:
        _in_progress.discard(tag)


def being_placed(tag: str | None) -> bool:
    return tag in _in_progress


def new_tag() -> str:
    """FYERS allows 1-30 letters and digits."""
    return "SA" + uuid.uuid4().hex[:24]


async def is_blocked(account_id, symbol: str) -> bool:
    """Is some order for this symbol in an unresolved state? Fails closed."""
    try:
        return bool(await store.unresolved(account_id, symbol))
    except Exception as exc:
        logger.error("Order state unreadable, treating %s as blocked: %s", symbol, exc)
        return True


def find(client, tag: str) -> dict | str:
    """The order-book row with this tag, ABSENT, or UNREADABLE."""
    try:
        book = client._fyers_model.orderbook()
        if not isinstance(book, dict) or book.get("s") != "ok":
            return UNREADABLE
        orders = book.get("orderBook") or []
        for o in orders:
            if "orderTag" not in o:     # can't tell whose it is
                return UNREADABLE
        for o in orders:
            if _tag_matches(o, tag):
                return {"id": str(o.get("id")), "status": o.get("status"),
                        "filled": int(o.get("filledQty") or 0),
                        "price": float(o.get("tradedPrice") or 0),
                        "message": str(o.get("message") or "")}

        # Filled orders are in the trade book as well; both must agree.
        trades = client._fyers_model.tradebook()
        if not isinstance(trades, dict) or trades.get("s") != "ok":
            return UNREADABLE
        fills = [t for t in trades.get("tradeBook") or [] if _tag_matches(t, tag)]
        if fills:
            filled = sum(int(t.get("tradedQty") or 0) for t in fills)
            return {"id": str(fills[0].get("orderNumber")), "status": 2, "filled": filled,
                    "price": float(fills[0].get("tradePrice") or 0), "message": ""}
        return ABSENT
    except Exception as exc:
        logger.warning("Order book unreadable: %s", exc)
        return UNREADABLE


def _tag_matches(row: dict, tag: str) -> bool:
    # FYERS stores our tag as "1:<tag>".
    return str(row.get("orderTag") or "").split(":", 1)[-1] == tag


async def _look_up(client, tag: str) -> dict | str:
    """Like ``find``, giving a just-sent order time to show up."""
    started = clock.monotonic()
    found: dict | str = UNREADABLE
    delays = list(_LOOK_UP_DELAYS)
    while True:
        await asyncio.sleep(delays.pop(0) if delays else _POLL_SECONDS)
        found = find(client, tag)
        if isinstance(found, dict):
            return found
        if not delays and clock.monotonic() - started >= _LOOK_UP_SECONDS:
            return found


def is_unknown(response) -> bool:
    return getattr(response, "unknown", False) is True


async def prepare(account_id, payload: dict, purpose: str, *, parent: str | None = None,
                  request: dict | None = None, position_id: int | None = None) -> str:
    """Save an order that may be needed, without sending it. Returns its tag.

    Raises if it can't be saved, in which case it must not be sent.
    """
    tag = new_tag()
    extra = {"position_id": position_id} if position_id is not None else {}
    await store.record(tag, str(account_id), payload["symbol"], purpose,
                       {**payload, "orderTag": tag}, parent, request, **extra)
    return tag


# Handed to FYERS by this process, whatever the database managed to note.
_sent: set[str] = set()


def _journal_file() -> Path:
    return Path(get_settings().order_journal_file)


def _journal(tag: str) -> None:
    """Note durably that this is about to be sent, as the database can't."""
    path = _journal_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(tag + "\n")
        f.flush()
        os.fsync(f.fileno())


def _journaled() -> set[str]:
    path = _journal_file()
    return set(path.read_text().split()) if path.exists() else set()


async def replay_journal() -> None:
    """Move the journal into the database, now that it works again."""
    tags = _journaled()
    for tag in tags:
        intent = await store.get(tag)
        if intent is not None and intent.status == CREATED:
            await store.mark(tag, SENDING)
    if tags:
        # Some may have been added meanwhile; those wait for the next time.
        path = _journal_file()
        rest = path.with_suffix(".new")
        rest.write_text("".join(t + "\n" for t in _journaled() - tags))
        rest.replace(path)


def never_sent(intent: Intent) -> bool:
    """By our own record, made before anything is sent. (FYERS not showing an
    order says nothing of the kind.)"""
    try:
        return (intent.status == CREATED and intent.tag not in _sent
                and intent.tag not in _journaled())
    except OSError as exc:
        logger.error("The order journal is unreadable: %s", exc)
        return False


async def withdraw(*tags) -> None:
    """Cancel prepared orders that were never sent. Best effort: recovery would."""
    for tag in tags:
        if not tag or tag in _sent:
            continue
        try:
            intent = await store.get(tag)
            if intent is not None and never_sent(intent):
                await store.mark(tag, CANCELLED, message="not needed")
        except Exception as exc:
            logger.warning("Could not withdraw prepared order %s: %s", tag, exc)


async def learn(intent: Intent, status: str, order_id=None, message=None, session=None) -> None:
    """Record what became of an order, through any moves in between."""
    for step in steps_to(intent.status, status):
        await store.mark(intent.tag, step, order_id, message, session)


async def note(tag: str, status: str, order_id=None, message=None) -> None:
    """Like ``learn``, best effort: if it fails, recovery finds out later."""
    try:
        intent = await store.get(tag)
        if intent is not None:
            await learn(intent, status, order_id, message)
    except Exception as exc:
        logger.error("Could not mark order %s as %s: %s", tag, status, exc)


# Accounts whose broker state has been read since this process started.
_ready: set[str] = set()


async def send(
    client, account_id, payload: dict, purpose: str, *,
    tag: str | None = None, parent: str | None = None, request: dict | None = None,
    prepared: bool = False,
) -> OrderResponse:
    """Place one order: exactly one attempt, ever.

    ``prepared``: it was saved earlier, under ``tag`` (see ``prepare``).
    ``unknown=True`` in the result means FYERS may have it: the caller must
    neither treat it as failed nor send another.
    """
    account_id, symbol = str(account_id), payload["symbol"]
    what = f"{purpose} order for {symbol} (account {account_id}, qty {payload.get('qty')})"

    async def refuse(why: str) -> OrderResponse:
        await send_critical_alert(
            f"order-not-sent:{account_id}:{symbol}:{purpose}", f"{what} NOT sent: {why}.")
        return OrderResponse(status="not_sent", message=f"not sent: {why}")

    # The broker first: after a restart it knows things we don't.
    if account_id not in _ready:
        from backend.services.order_recovery import reconcile_account
        if not await reconcile_account(client, account_id):
            return await refuse("FYERS' orders and positions can't be read since the restart")

    if getattr(client, "_fyers_model", client) is None:
        return await refuse("the account isn't connected to FYERS")

    tag = tag or new_tag()
    if not prepared:
        try:
            await store.record(tag, account_id, symbol, purpose,
                               {**payload, "orderTag": tag}, parent, request)
            await store.attempted(tag)
        except Exception as exc:
            await withdraw(tag)
            return await refuse(f"the database could not save it first ({exc}). Stop-losses "
                                f"at the broker stay in place")
    else:
        try:
            await store.attempted(tag)
        except IllegalTransition as exc:
            return await refuse(str(exc))
        except Exception as exc:
            # It is saved, and real money waits for it, so it may go out even
            # though the database has just failed: on record in the journal.
            if tag in _sent:
                return await refuse("it has been sent before")
            logger.error("Could not note that %s is being sent: %s", tag, exc)
            try:
                _journal(tag)
            except OSError as err:
                return await refuse(f"that can't be recorded anywhere ({exc}; {err})")

    _sent.add(tag)
    try:
        response = await client.place_order({**payload, "orderTag": tag})
    except Exception as exc:
        # Whatever went wrong, it may have left this machine.
        response = OrderResponse(message=str(exc), unknown=True)

    if is_unknown(response):
        logger.error("%s: no clear answer (%s); looking for it", what, response.message)
        found = await _look_up(client, tag)
        if isinstance(found, dict):
            if found["status"] in ORDER_DEAD and not found["filled"]:
                response = OrderResponse(order_id=found["id"], status="error",
                                         message=found["message"] or "order rejected")
            else:
                response = OrderResponse(order_id=found["id"], status="ok", success=True,
                                         message="found in the order book")
        else:
            why = ("not in the order book so far" if found == ABSENT
                   else "the order book can't be read")
            await note(tag, UNKNOWN, message=why)
            await send_critical_alert(
                f"order-unknown:{account_id}:{symbol}",
                f"{what}: NOT KNOWN whether FYERS has it ({why}). It will not be sent again, "
                f"and {symbol} takes no new trades until this is settled. Tag {tag}.")
            return OrderResponse(status="unknown", message=why, unknown=True)

    if response.success:
        await note(tag, ACCEPTED, response.order_id)
    else:
        await note(tag, REJECTED, response.order_id, response.message)
    return response
