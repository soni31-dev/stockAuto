"""Send orders to FYERS at most once. Nothing is ever sent again.

Every order is an "intent" with a unique tag, saved in ``order_intents``
before it is sent; if it can't be saved it isn't sent. Its status only ever
moves forward (``IntentStore.mark`` is the one place that changes it):

    CREATED -> SENDING -> ACCEPTED | REJECTED | UNKNOWN
                          ACCEPTED -> FILLED | CANCELLED | RESOLVED
                          UNKNOWN  -> whatever FYERS later says, or RESOLVED

Every order is also appended to the journal file (checksummed, fsynced with
its directory) before FYERS is called; if it can't be, nothing is sent. The
journal is append-only evidence: an order is known never sent only if it is
CREATED and an intact journal begun before it has no entry for it. Missing,
torn or corrupt means it may have been sent. Such a never-sent order may be
withdrawn: CREATED -> CANCELLED.

FYERS gets the tag with the order, so when an answer is lost the order can be
looked for. NOT FINDING IT PROVES NOTHING: FYERS' books can lag. It stays
UNKNOWN, its symbol takes no new trades, and order_recovery.py keeps looking
for ORDER_RECONCILE_SECONDS before asking the user (the Resolve button). Only
FYERS' own rejection of that very order means it was not placed. Resolve is the
user's decision alone and sends nothing; an exit order resolved as "did not
fill" stays quarantined, holding its close slot, until FYERS shows it ended.

New positions (ENTRY) need ALLOW_LIVE_TRADING and no kill switch, here as well.

After a start, an account sends nothing until its broker state was readable.
"""

from __future__ import annotations

import asyncio
import fcntl
import hashlib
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
    # RESOLVED by the user as not filled, yet it may still be working at
    # FYERS: it keeps its close slot, and is watched (see order_recovery.py).
    quarantined: bool = False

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
                "order_id, created_at, payload, position_id, quarantined")
    # Today's only: day orders don't outlive the day, nor does the order book.
    _TODAY = "created_at >= :midnight"
    # A stop-loss that is ACCEPTED is doing its job; anything else unfinished
    # blocks new trades in its symbol.
    _UNRESOLVED = ("(status IN ('CREATED', 'SENDING', 'UNKNOWN') OR quarantined "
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
        # FYERS has shown that very order finished: a quarantined one with it
        # can't be working any more.
        await session.execute(text(
            "UPDATE order_intents SET quarantined = FALSE WHERE account_id = :a "
            "AND order_id = :o AND quarantined"), {"a": str(account_id), "o": str(order_id)})

    async def live_stops(self, pairs) -> set[tuple[str, str]]:
        """Of these (account id, order id) pairs, the stop-losses that are live:
        ours, purpose STOP_LOSS, and ACCEPTED by FYERS (not cancelled, filled,
        rejected or UNKNOWN). Anything else, a close included, is not one."""
        pairs = {(str(a), str(o)) for a, o in pairs if a and o}
        if not pairs:
            return set()
        async with get_async_session() as s:
            rows = (await s.execute(text(
                "SELECT account_id, order_id FROM order_intents WHERE purpose = 'STOP_LOSS' "
                "AND status = 'ACCEPTED' AND order_id = ANY(:ids)"),
                {"ids": sorted({o for _, o in pairs})})).all()
        return {(str(a), str(o)) for a, o in rows} & pairs

    async def by_order_id(self, account_id, order_id) -> Intent | None:
        async with get_async_session() as s:
            row = (await s.execute(text(
                f"SELECT {self._COLUMNS} FROM order_intents "
                "WHERE account_id = :a AND order_id = :o ORDER BY created_at DESC LIMIT 1"),
                {"a": str(account_id), "o": str(order_id)})).mappings().first()
        return Intent(**row) if row else None

    async def any_unfinished(self) -> bool:
        """Of any day."""
        async with get_async_session() as s:
            return bool((await s.execute(text(
                f"SELECT 1 FROM order_intents WHERE {self._UNFINISHED} OR quarantined LIMIT 1")
            )).scalar())

    async def resolve(self, tag, quarantine: bool, message: str, session) -> None:
        """The user's answer: RESOLVED. An exit order that did not fill, as far
        as the user can tell, may still be working: it is quarantined."""
        await self._mark(session, tag, RESOLVED, None, message)
        if quarantine:
            await session.execute(text(
                "UPDATE order_intents SET quarantined = TRUE WHERE tag = :t"), {"t": tag})

    async def release(self, tag, message: str, session=None) -> None:
        """It can no longer be working at FYERS: it gives up its close slot."""
        sql = text("UPDATE order_intents SET quarantined = FALSE, "
                   "message = COALESCE(message, '') || ' / ' || :m, updated_at = NOW() WHERE tag = :t")
        if session is not None:
            await session.execute(sql, {"t": tag, "m": message})
            return
        async with self._session() as s:
            await s.execute(sql, {"t": tag, "m": message})
            await s.commit()

    async def quarantined(self, account_id=None, symbol=None) -> list[Intent]:
        return await self._select("quarantined", account_id, symbol)

    async def expired(self) -> list[Intent]:
        """Unfinished or quarantined orders from earlier days."""
        async with get_async_session() as s:
            rows = (await s.execute(text(
                f"SELECT {self._COLUMNS} FROM order_intents "
                f"WHERE created_at < :midnight AND ({self._UNFINISHED} OR quarantined)"),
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
    _ensure_journal()       # (it vouches only for orders created after it)
    tag = new_tag()
    extra = {"position_id": position_id} if position_id is not None else {}
    await store.record(tag, str(account_id), payload["symbol"], purpose,
                       {**payload, "orderTag": tag}, parent, request, **extra)
    return tag


# Handed to FYERS by this process, whatever the database managed to note.
_sent: set[str] = set()


def _journal_file() -> Path:
    return Path(get_settings().order_journal_file)


# --- The journal: append-only evidence that an order may have been sent -------
#
# One line per entry, each with its own checksum:
#     BEGIN <time> <sum>          the first line of every journal
#     SEND <tag> <time> <sum>     written, and fsynced with its directory,
#                                 before that order goes to FYERS
#     MARK <time> <sum>           after a damaged last line (see below)
#     CANCEL / MODIFY <order id> <time> <sum>
#                                 before a cancel or a stop-loss change
# Lines are only ever appended. Nothing in it is rewritten, truncated or
# deleted; a journal whose orders are all finished is moved to archive/.
#
# A journal vouches for orders created after its BEGIN: an order is known to
# be unsent only if such a journal has no SEND for it. Missing, torn, corrupt
# or unreadable means it may have been sent. Entries are appended one at a
# time, in order, and timestamped under the lock; an order's SEND comes after
# the order was created. So a damaged line can only be the SEND of an order
# created before the next intact entry was written: orders created after that
# are still vouched for. A damaged LAST line vouches for nothing until a MARK
# follows it (prepare writes one).

_BEGIN, _SEND_ENTRY, _MARK = "BEGIN", "SEND", "MARK"
_CANCEL, _MODIFY = "CANCEL", "MODIFY"


def _checksum(body: str) -> str:
    return hashlib.sha256(body.encode("ascii")).hexdigest()[:16]


def _entry(*fields: str) -> bytes:
    body = " ".join(fields)
    return f"{body} {_checksum(body)}\n".encode("ascii")


class JournalContents(frozenset):
    """The tags in the journal, and whether it can vouch for anything."""

    begun: datetime | None = None
    damaged: bool = False
    # Orders created from then on are vouched for: its BEGIN, or the first
    # intact entry after the last damaged line. None: nothing is.
    trusted_from: datetime | None = None
    end: int = 0            # bytes up to the end of the last whole line

    def __new__(cls, tags=(), begun=None, damaged=False, end=0, trusted_from=None):
        self = super().__new__(cls, tags)
        self.begun, self.damaged, self.end = begun, damaged, end
        self.trusted_from = trusted_from
        return self

    def vouches_for(self, created_at: datetime) -> bool:
        return self.trusted_from is not None and self.trusted_from <= created_at


def _parse_journal(data: bytes, start: int = 0) -> JournalContents:
    tags: set[str] = set()
    begun, damaged, end = None, False, start
    trusted, after_damage = None, False
    pos = start
    while pos < len(data):
        newline = data.find(b"\n", pos)
        raw = data[pos:] if newline < 0 else data[pos:newline]
        pos = len(data) if newline < 0 else newline + 1
        if newline >= 0:
            end = pos
        if not raw:
            continue
        try:
            fields = raw.decode("ascii").split(" ")
            body = " ".join(fields[:-1])
            if len(fields) < 3 or fields[-1] != _checksum(body):
                raise ValueError("bad checksum")
            if fields[0] == _BEGIN and len(fields) == 3:
                at = datetime.fromisoformat(fields[1])
                if start == 0 and begun is None and not tags and not damaged:
                    begun = trusted = at
            elif fields[0] == _SEND_ENTRY and len(fields) == 4:
                at = datetime.fromisoformat(fields[2])
                tags.add(fields[1])
            elif fields[0] == _MARK and len(fields) == 3:
                at = datetime.fromisoformat(fields[1])
            elif fields[0] in (_CANCEL, _MODIFY) and len(fields) == 4:
                at = datetime.fromisoformat(fields[2])     # (an order id, not a tag)
            else:
                raise ValueError("unknown entry")
            if after_damage:
                trusted, after_damage = at, False
        except ValueError:      # (UnicodeDecodeError is one)
            damaged, after_damage, trusted = True, True, None
    if begun is None and not damaged:
        trusted = None          # no BEGIN: not a journal from its start
    return JournalContents(tags, begun, damaged, end, trusted)


def _journaled() -> JournalContents:
    """Everything in the journal. Raises OSError if it can't be read."""
    path = _journal_file()
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return JournalContents()        # vouches for nothing
    return _parse_journal(data)


def _fsync_dir(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def _locked_journal():
    """The journal file, opened for appending, locked against other processes."""
    path = _journal_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    while True:
        fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o640)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            try:
                same = os.fstat(fd).st_ino == os.stat(path).st_ino
            except FileNotFoundError:
                same = False
            if same:            # not archived while this waited for the lock
                yield fd, path
                return
        finally:
            os.close(fd)        # (also releases the lock)


def _append(fd: int, path: Path, *entries: bytes) -> None:
    out = b""
    size = os.fstat(fd).st_size
    if size == 0:
        out += _entry(_BEGIN, datetime.now(timezone.utc).isoformat())
    elif os.pread(fd, 1, size - 1) != b"\n":
        out += b"\n"           # a torn line stays torn; it doesn't swallow this one
    out += b"".join(entries)
    view = memoryview(out)
    while view:
        view = view[os.write(fd, view):]
    os.fsync(fd)
    _fsync_dir(path.parent)


def _ensure_journal() -> None:
    """Have a journal that vouches for orders created from now on: start one
    if there is none, mark one whose last line is damaged. Raises OSError."""
    path = _journal_file()
    if path.exists() and path.stat().st_size and _journaled().trusted_from is not None:
        return
    with _locked_journal() as (fd, path):
        if not os.fstat(fd).st_size:
            _append(fd, path)
        elif _parse_journal(path.read_bytes()).trusted_from is None:
            _append(fd, path, _entry(_MARK, datetime.now(timezone.utc).isoformat()))


def _journal(tag: str) -> None:
    """On record, durably, that this order is about to be sent."""
    with _locked_journal() as (fd, path):
        _append(fd, path, _entry(_SEND_ENTRY, tag, datetime.now(timezone.utc).isoformat()))


def _checkpoint_file() -> Path:
    path = _journal_file()
    return path.with_name(path.name + ".replayed")


def _read_checkpoint(inode: int) -> int:
    try:
        saved = json.loads(_checkpoint_file().read_text())
        if saved.get("inode") == inode and isinstance(saved.get("end"), int):
            return saved["end"]
    except (OSError, ValueError, AttributeError):
        pass
    return 0


def _write_checkpoint(inode: int, end: int) -> None:
    """How far replay got. (Losing it only means replaying from the start.)"""
    target = _checkpoint_file()
    temp = target.with_name(target.name + ".tmp")
    with temp.open("w") as f:
        f.write(json.dumps({"inode": inode, "end": end}))
        f.flush()
        os.fsync(f.fileno())
    temp.replace(target)
    _fsync_dir(target.parent)


_journal_damage_reported = False


async def replay_journal() -> None:
    """Bring the database up to date with the journal. Only ever moves forward.

    Reads the journal and never writes to it: it stays as it is.
    """
    global _journal_damage_reported
    path = _journal_file()
    try:
        data = path.read_bytes()
        inode = os.stat(path).st_ino
    except FileNotFoundError:
        return
    except OSError as exc:
        await send_critical_alert(
            "order-journal-unreadable",
            f"The order journal can't be read ({exc}): every unconfirmed order is treated as "
            f"possibly sent, and its stock is locked until resolved.")
        return
    whole = _parse_journal(data)
    if whole.damaged or whole.begun is None:
        if not _journal_damage_reported:
            _journal_damage_reported = True
            await send_critical_alert(
                "order-journal-damaged",
                f"The order journal {path} has a damaged entry: every unconfirmed order is "
                f"treated as possibly sent, and its stock is locked until resolved.")
    start = _read_checkpoint(inode)
    if start > len(data):
        start = 0
    new = _parse_journal(data, start)
    for tag in sorted(new):
        intent = await store.get(tag)
        if intent is not None and intent.status == CREATED:
            await store.mark(tag, SENDING, message="sent, by the journal")
    if new.end > start:
        try:
            _write_checkpoint(inode, new.end)
        except OSError as exc:
            logger.warning("Order journal checkpoint not saved: %s", exc)


async def rotate_journal() -> bool:
    """Archive the journal once every order in it is finished. Never deletes it.

    Only when no order at all is unfinished, so that the new journal, which
    vouches only for orders created after it, leaves nothing out.
    """
    path = _journal_file()
    try:
        contents = _journaled()
    except OSError:
        return False
    if contents.begun is None and not contents and not contents.damaged:
        return False        # nothing there
    if contents.begun is not None and contents.begun.astimezone(IST).date() >= \
            datetime.now(IST).date():
        return False        # today's
    if await store.any_unfinished():
        return False
    for tag in contents:
        intent = await store.get(tag)
        if intent is not None and intent.status in ACTIVE:
            return False
    archive = path.parent / "archive"
    archive.mkdir(exist_ok=True)
    with _locked_journal() as (fd, path):
        target = archive / f"{path.stem}.{datetime.now(IST):%Y%m%d-%H%M%S}{path.suffix}"
        os.rename(path, target)         # never replaces: the name is new
        _fsync_dir(archive)
        _fsync_dir(path.parent)
    _ensure_journal()
    logger.info("Order journal archived to %s", target)
    return True


def never_sent(intent: Intent) -> bool:
    """By our own record, made before anything is sent. (FYERS not showing an
    order says nothing of the kind, and neither does a missing journal.)"""
    if intent.status != CREATED or intent.tag in _sent:
        return False
    try:
        journal = _journaled()
    except OSError as exc:
        logger.error("The order journal is unreadable: %s", exc)
        return False
    return journal.vouches_for(intent.created_at) and intent.tag not in journal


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


def new_orders_blocked(account_id) -> str | None:
    """Why no new position may be opened in this account, if it may not.

    ALLOW_LIVE_TRADING in the server's .env overrides everything else.
    """
    if not get_settings().allow_live_trading:
        return "ALLOW_LIVE_TRADING is off on the server"
    from backend.core.kill_switch import get_kill_switch_manager
    if get_kill_switch_manager().is_account_stopped(str(account_id)):
        return "the KILL SWITCH is on"
    return None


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

    if purpose == ENTRY:
        # New positions only: stop-losses and closes protect what is open.
        why = new_orders_blocked(account_id)
        if why:
            await withdraw(tag)
            return await refuse(why)

    tag = tag or new_tag()
    if not prepared:
        try:
            _ensure_journal()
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
            # though the database has just failed: the journal has it.
            if tag in _sent:
                return await refuse("it has been sent before")
            logger.error("Could not note that %s is being sent: %s", tag, exc)
            try:
                _journal(tag)
            except OSError as err:
                return await refuse(f"that can't be recorded anywhere ({exc}; {err})")
            prepared = None     # journaled already

    if prepared is not None:
        try:
            _journal(tag)
        except OSError as exc:
            # SENDING in the database, so it will be looked for, as it should:
            # nothing says so for certain, but it was not sent.
            return await refuse(f"the order journal can't be written ({exc}), so it was "
                                f"NOT sent. Resolve it as not filled")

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



# --- The other order calls: cancel, and moving a stop-loss ---------------------
#
# This module is the only code that calls FYERS' order endpoints (enforced by
# tests/test_order_path_guard.py). A cancel or a stop-loss change can't open a
# position, so ALLOW_LIVE_TRADING and the kill switch don't stop them: closes
# and protection need them. Each is journaled first, is tried exactly once,
# and is logged; nothing is sent if the journal can't be written.


def _journal_call(kind: str, order_id: str) -> None:
    with _locked_journal() as (fd, path):
        _append(fd, path, _entry(kind, str(order_id), datetime.now(timezone.utc).isoformat()))


async def cancel(client, account_id, order_id, why: str) -> OrderResponse:
    """Cancel one order at FYERS. One attempt; the caller checks what became
    of it (find), as a lost answer may still have cancelled it."""
    try:
        _journal_call(_CANCEL, order_id)
    except OSError as exc:
        logger.error("Cancel of %s NOT sent: the order journal can't be written (%s)",
                     order_id, exc)
        return OrderResponse(order_id=str(order_id), status="not_sent",
                             message=f"not sent: the order journal can't be written ({exc})")
    logger.warning("Cancelling order %s (account %s): %s", order_id, account_id, why)
    try:
        return await client.cancel_order(str(order_id))
    except Exception as exc:
        return OrderResponse(order_id=str(order_id), status="unknown", message=str(exc),
                             unknown=True)


async def modify_stop(client, account_id, order_id, stop_price: float) -> OrderResponse:
    """Move a working stop-loss's trigger. Only a stop-loss of ours that FYERS
    accepted: never a close, an entry, or an order in doubt. One attempt."""
    intent = await store.by_order_id(account_id, order_id)
    if intent is None or intent.purpose != STOP_LOSS or intent.status != ACCEPTED:
        why = ("it isn't one of our stop-losses" if intent is None or intent.purpose != STOP_LOSS
               else f"it is {intent.status}")
        logger.warning("Stop-loss %s not moved: %s", order_id, why)
        return OrderResponse(order_id=str(order_id), status="not_sent",
                             message=f"not sent: {why}")
    try:
        _journal_call(_MODIFY, order_id)
    except OSError as exc:
        return OrderResponse(order_id=str(order_id), status="not_sent",
                             message=f"not sent: the order journal can't be written ({exc})")
    logger.info("Moving stop-loss %s (%s) to %.2f", order_id, intent.symbol, stop_price)
    try:
        return await client.modify_order(
            {"id": str(order_id), "type": 3, "stopPrice": float(stop_price)})
    except Exception as exc:
        return OrderResponse(order_id=str(order_id), status="unknown", message=str(exc),
                             unknown=True)
