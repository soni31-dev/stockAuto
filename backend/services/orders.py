"""Send orders to FYERS at most once. Nothing is ever sent again.

Every order gets a unique tag and is saved in ``order_intents`` BEFORE it is
sent; if it can't be saved it isn't sent. FYERS gets the tag with the order,
so when an answer is lost (timeout, dropped connection, crash) the order can
be looked for. Not finding it proves nothing — FYERS' books can lag — so it is
not sent again: it stays UNKNOWN, its symbol takes no new trades, and
order_recovery.py keeps looking for ORDER_RECONCILE_SECONDS before asking the
user to say what happened (the Resolve button on the dashboard).

Statuses: PENDING (saved, perhaps sent: ``attempts`` says), PLACED (FYERS has
it), UNKNOWN, and finished: DONE, REJECTED, NOT_PLACED.

After a start, an account sends nothing until its broker state was readable.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time as clock
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import text

from backend.database import get_async_session
from backend.services.broker_api import AuthenticationError, OrderResponse
from backend.services.critical_alert import send_critical_alert

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))

ENTRY, STOP_LOSS, CLOSE = "ENTRY", "STOP_LOSS", "CLOSE"
PENDING, PLACED, REJECTED, NOT_PLACED, UNKNOWN, DONE = (
    "PENDING", "PLACED", "REJECTED", "NOT_PLACED", "UNKNOWN", "DONE")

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
    attempts: int = 1
    payload: dict | None = None

    @property
    def age(self) -> float:
        return (datetime.now(timezone.utc) - self.created_at).total_seconds()

    @property
    def was_sent(self) -> bool:
        """Sent, or can't be ruled out."""
        return self.attempts > 0 and self.status not in (REJECTED, NOT_PLACED)


class IntentStore:
    """order_intents. Each call commits by itself: it must survive a crash."""

    _COLUMNS = ("tag, account_id, symbol, purpose, status, parent_tag, request, "
                "order_id, created_at, attempts, payload")
    # Today's only: day orders don't outlive the day, nor does the order book.
    _TODAY = "created_at >= :midnight"
    # A stop-loss that is PLACED is doing its job; anything else unfinished
    # blocks new trades in its symbol.
    _UNRESOLVED = ("(status IN ('PENDING', 'UNKNOWN') "
                   "OR (status = 'PLACED' AND purpose IN ('ENTRY', 'CLOSE')))")
    _UNFINISHED = "status IN ('PENDING', 'UNKNOWN', 'PLACED')"

    async def record(self, tag, account_id, symbol, purpose, payload, parent, request) -> None:
        async with get_async_session() as s:
            await s.execute(text(
                "INSERT INTO order_intents (tag, account_id, symbol, purpose, parent_tag, "
                "payload, request) VALUES (:t, :a, :s, :p, :parent, "
                "CAST(:payload AS JSONB), CAST(:request AS JSONB))"),
                {"t": tag, "a": account_id, "s": symbol, "p": purpose, "parent": parent,
                 "payload": json.dumps(payload, default=str),
                 "request": json.dumps(request, default=str) if request else None})
            await s.commit()

    async def mark(self, tag, status, order_id=None, message=None, session=None) -> None:
        """With ``session``, part of the caller's transaction."""
        await self._execute(
            "UPDATE order_intents SET status = :s, order_id = COALESCE(:o, order_id), "
            "message = COALESCE(:m, message), updated_at = NOW() WHERE tag = :t",
            {"t": tag, "s": status, "o": order_id or None, "m": message or None}, session)

    async def finish_order(self, account_id, order_id, session=None) -> None:
        """An order of ours is filled or gone, and has been accounted for."""
        await self._execute(
            "UPDATE order_intents SET status = 'DONE', updated_at = NOW() "
            "WHERE account_id = :a AND order_id = :o AND status = 'PLACED'",
            {"a": str(account_id), "o": str(order_id)}, session)

    async def attempted(self, tag) -> None:
        await self._execute("UPDATE order_intents SET attempts = attempts + 1, "
                            "updated_at = NOW() WHERE tag = :t", {"t": tag})

    async def release(self, *tags) -> None:
        """Saved but not needed after all."""
        await self._execute(
            "UPDATE order_intents SET status = 'NOT_PLACED', updated_at = NOW() "
            "WHERE tag = ANY(:t) AND status = 'PENDING' AND attempts = 0", {"t": list(tags)})

    async def _execute(self, sql, params, session=None) -> None:
        if session is not None:
            await session.execute(text(sql), params)
            return
        async with get_async_session() as s:
            await s.execute(text(sql), params)
            await s.commit()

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
        params: dict = {"midnight": datetime.combine(datetime.now(IST).date(), time.min, IST)}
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


async def prepare(account_id, payload: dict, purpose: str, *,
                  parent: str | None = None, request: dict | None = None) -> str:
    """Save an order that may be needed, without sending it. Returns its tag.

    Raises if it can't be saved, in which case it must not be sent.
    """
    tag = new_tag()
    await store.record(tag, str(account_id), payload["symbol"], purpose,
                       {**payload, "orderTag": tag}, parent, request)
    return tag


async def release(*tags) -> None:
    """Drop prepared orders that were not sent. Best effort: recovery would."""
    try:
        await store.release(*[t for t in tags if t and t not in _sent])
    except Exception as exc:
        logger.warning("Could not release prepared orders: %s", exc)


async def mark(tag, status, order_id=None, message=None) -> None:
    """Best effort: if it fails, recovery finds out from the broker."""
    try:
        await store.mark(tag, status, order_id, message)
    except Exception as exc:
        logger.error("Could not mark order %s as %s: %s", tag, status, exc)


# Sent by this process, whatever the database managed to note about it.
_sent: set[str] = set()


def never_sent(intent: Intent) -> bool:
    return intent.attempts == 0 and intent.tag not in _sent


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

    tag = tag or new_tag()
    if not prepared:
        try:
            await store.record(tag, account_id, symbol, purpose,
                               {**payload, "orderTag": tag}, parent, request)
            await store.attempted(tag)
        except Exception as exc:
            await release(tag)
            return await refuse(f"the database could not save it first ({exc}). Stop-losses "
                                f"at the broker stay in place")
    else:
        try:
            await store.attempted(tag)
        except Exception as exc:
            # It is saved, so it may be sent even if the database has just failed.
            logger.error("Could not note that %s is being sent: %s", tag, exc)

    _sent.add(tag)
    try:
        response = await client.place_order({**payload, "orderTag": tag})
    except AuthenticationError as exc:
        response = OrderResponse(message=str(exc))          # never left this machine
    except Exception as exc:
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
            await mark(tag, UNKNOWN, message=why)
            await send_critical_alert(
                f"order-unknown:{account_id}:{symbol}",
                f"{what}: NOT KNOWN whether FYERS has it ({why}). It will not be sent again, "
                f"and {symbol} takes no new trades until this is settled. Tag {tag}.")
            return OrderResponse(status="unknown", message=why, unknown=True)

    if response.success:
        await mark(tag, PLACED, response.order_id)
    else:
        await mark(tag, REJECTED, response.order_id, response.message)
    return response
