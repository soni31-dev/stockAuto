"""Send orders to FYERS at most once.

Every order gets a unique tag, stored in ``order_intents`` before it is sent
and passed to FYERS with it. When the answer is lost (timeout, dropped
connection), the order book is searched for that tag: the order is only sent
again if it definitely isn't there. If that can't be established it stays
UNKNOWN: an alert goes out, the symbol takes no new trades, and
backend/services/order_recovery.py keeps asking.

Statuses: PENDING (about to be sent), PLACED, REJECTED, NOT_PLACED (never
reached FYERS), UNKNOWN, and for entries DONE (protected and recorded, or flat
again). An entry that is only PLACED still needs looking after.
"""

from __future__ import annotations

import asyncio
import json
import logging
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

# After a lost answer, how long to give the order to show up in the book.
_LOOK_UP_DELAYS = (1.0, 2.0, 4.0)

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

    @property
    def age(self) -> float:
        return (datetime.now(timezone.utc) - self.created_at).total_seconds()


class IntentStore:
    """order_intents. Each call commits by itself: it must survive a crash."""

    _COLUMNS = ("tag, account_id, symbol, purpose, status, parent_tag, request, "
                "order_id, created_at")
    # Today's only: day orders don't outlive the day, nor does the order book.
    _OPEN = ("created_at >= :midnight AND (status IN ('PENDING', 'UNKNOWN') "
             "OR (purpose = 'ENTRY' AND status = 'PLACED'))")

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

    async def mark(self, tag, status, order_id=None, message=None) -> None:
        async with get_async_session() as s:
            await s.execute(text(
                "UPDATE order_intents SET status = :s, order_id = COALESCE(:o, order_id), "
                "message = COALESCE(:m, message), updated_at = NOW() WHERE tag = :t"),
                {"t": tag, "s": status, "o": order_id or None, "m": message or None})
            await s.commit()

    async def attempted(self, tag) -> None:
        async with get_async_session() as s:
            await s.execute(text("UPDATE order_intents SET attempts = attempts + 1, "
                                 "updated_at = NOW() WHERE tag = :t"), {"t": tag})
            await s.commit()

    async def unresolved(self, account_id=None, symbol=None) -> list[Intent]:
        sql = f"SELECT {self._COLUMNS} FROM order_intents WHERE {self._OPEN}"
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
    found: dict | str = UNREADABLE
    for delay in _LOOK_UP_DELAYS:
        await asyncio.sleep(delay)
        found = find(client, tag)
        if isinstance(found, dict):
            return found
    return found


async def _attempt(client, payload: dict) -> OrderResponse:
    try:
        return await client.place_order(payload)
    except AuthenticationError as exc:
        return OrderResponse(message=str(exc))          # never left this machine
    except Exception as exc:
        return OrderResponse(message=str(exc), unknown=True)


def is_unknown(response) -> bool:
    return getattr(response, "unknown", False) is True


async def send(
    client, account_id, payload: dict, purpose: str, *,
    tag: str | None = None, parent: str | None = None, request: dict | None = None,
) -> OrderResponse:
    """Place one order, at most once.

    ``unknown=True`` in the result means FYERS may have it: the caller must
    neither treat it as failed nor send another.
    """
    tag = tag or new_tag()
    account_id, symbol = str(account_id), payload["symbol"]
    payload = {**payload, "orderTag": tag}
    what = f"{purpose} order for {symbol} (account {account_id}, qty {payload.get('qty')})"

    try:
        await store.record(tag, account_id, symbol, purpose, payload, parent, request)
        recorded = True
    except Exception as exc:
        if purpose == ENTRY:
            logger.error("%s not sent: it could not be recorded first: %s", what, exc)
            return OrderResponse(message=f"not sent: could not be recorded ({exc})")
        # An exit protects real money; a database fault must not stop it. The
        # tag still allows the order book to be checked.
        recorded = False
        await send_critical_alert(
            f"order-unrecorded:{account_id}:{symbol}",
            f"{what}: sending it although the database could not record it ({exc}).")

    async def note(status, order_id=None, message=None) -> None:
        if not recorded:
            return
        try:
            await store.mark(tag, status, order_id, message)
        except Exception as exc:
            # Still PENDING there, so recovery will look it up by its tag.
            logger.error("Could not mark order %s as %s: %s", tag, status, exc)

    async def attempt() -> OrderResponse:
        if recorded:
            try:
                await store.attempted(tag)
            except Exception as exc:
                logger.warning("Could not count an attempt for %s: %s", tag, exc)
        return await _attempt(client, payload)

    async def settle(response: OrderResponse) -> OrderResponse | str:
        """What really happened; ABSENT or UNREADABLE if that isn't clear."""
        if not is_unknown(response):
            return response
        logger.error("%s: no clear answer (%s); checking the order book", what, response.message)
        found = await _look_up(client, tag)
        if not isinstance(found, dict):
            return found
        if found["status"] in ORDER_DEAD and not found["filled"]:
            return OrderResponse(order_id=found["id"], status="error",
                                 message=found["message"] or "order rejected")
        return OrderResponse(order_id=found["id"], status="ok", success=True,
                             message="found in the order book")

    result = await settle(await attempt())
    if result == ABSENT:
        logger.warning("%s never reached FYERS; sending it once more", what)
        result = await settle(await attempt())

    if isinstance(result, str):
        # Lost twice, or the books can't be read.
        why = ("sent twice with no answer, and not in the order book yet"
               if result == ABSENT else "no answer, and the order book can't be read")
        await note(UNKNOWN, message=why)
        await send_critical_alert(
            f"order-unknown:{account_id}:{symbol}",
            f"{what}: NOT KNOWN whether FYERS has it ({why}). It will not be sent again, "
            f"and {symbol} takes no new trades until this is resolved. Check it in FYERS. "
            f"Tag {tag}.")
        return OrderResponse(status="unknown", message=why, unknown=True)

    if result.success:
        await note(PLACED, result.order_id)
    else:
        await note(REJECTED, result.order_id, result.message)
    return result
