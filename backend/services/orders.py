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
import contextvars
import fcntl
import hashlib
import importlib.abc
import json
import logging
import os
import re
import sys
import time as clock
import uuid
import weakref
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from backend.services.fyers_rate_limiter import priority_calls
from backend.core.config import get_settings
from backend.database import get_async_session
from backend.services.broker_api import OrderResponse
from backend.services.critical_alert import send_critical_alert

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))


# --- The FYERS SDK: only this module creates or holds it ----------------------
#
# Every account's FyersModel is built here (connect_sdk) and kept in a private
# registry. Everything else gets a ReadOnlyFyers: quotes, history, depth, the
# order and trade books, positions, funds and the profile, and nothing else.
# The SDK can't be built or subclassed anywhere else, and FYERS' order
# endpoints can't be called over HTTP unless send, cancel or modify_stop is
# placing that very call. (tests/test_order_path_guard.py checks both, and
# tests/test_sdk_sealed.py tries to get around them.)


class OrderPathViolation(RuntimeError):
    """Something other than orders.send / cancel / modify_stop tried to reach
    FYERS' order endpoints, or to build or subclass the FYERS SDK."""


READ_METHODS = frozenset({
    "quotes", "history", "depth", "orderbook", "tradebook", "positions", "funds",
    "get_profile", "holdings",
})


def _vault():
    """The registry and the gate, out of reach of attribute tricks: plain
    closures, bound to the names below once, at import."""
    sdks: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()
    gate = contextvars.ContextVar("fyers_order_gate", default=False)
    building = contextvars.ContextVar("fyers_sdk_building", default=False)
    openers: list = []          # the code of send, cancel and modify_stop
    builders: list = []         # the code of connect_sdk

    def admit(*functions, builder) -> None:
        if openers:
            raise OrderPathViolation("the order gate's openers are set once")
        openers.extend(f.__code__ for f in functions)
        builders.append(builder.__code__)

    def gate_open():
        caller = sys._getframe(1).f_code
        if not any(caller is c for c in openers):
            raise OrderPathViolation(
                f"{caller.co_qualname} may not reach FYERS' order endpoints: only "
                f"orders.send, orders.cancel and orders.modify_stop may")
        return gate.set(True)

    def gate_close(token) -> None:
        gate.reset(token)

    def gate_is_open() -> bool:
        return gate.get() is True

    def hold(owner, model) -> None:
        if model is None:
            sdks.pop(owner, None)
        else:
            sdks[owner] = model

    def holds(owner) -> bool:
        return owner in sdks

    def read(owner, name: str, args, kwargs):
        if name not in READ_METHODS:
            raise OrderPathViolation(f"{name} is not a read")
        return getattr(sdks[owner], name)(*args, **kwargs)

    def order_sdk(owner):
        if not gate.get():
            raise OrderPathViolation(
                "FYERS' order endpoints are reached only through orders.send, "
                "orders.cancel and orders.modify_stop")
        return sdks.get(owner)

    def build(factory, kwargs):
        caller = sys._getframe(1).f_code
        if not any(caller is c for c in builders):
            raise OrderPathViolation("the FYERS SDK is built only by orders.connect_sdk")
        token = building.set(True)
        try:
            return factory(**kwargs)
        finally:
            building.reset(token)

    def is_building() -> bool:
        return building.get() is True

    return (admit, gate_open, gate_close, gate_is_open, hold, holds, read, order_sdk,
            build, is_building)


(_admit, _gate_open, _gate_close, gate_is_open, _hold, _holds, _read, _order_sdk,
 _build, _is_building) = _vault()
del _vault


class ReadOnlyFyers:
    """What everything outside this module gets for an account's FYERS SDK.
    Reads only: there is no order method on it, nor any way to its SDK."""

    __slots__ = ("_owner",)

    def __init__(self, owner):
        object.__setattr__(self, "_owner", owner)

    def __setattr__(self, name, value):
        raise OrderPathViolation("the FYERS read-only client can't be changed")

    def __delattr__(self, name):
        raise OrderPathViolation("the FYERS read-only client can't be changed")

    def __bool__(self) -> bool:
        return True

    def __repr__(self) -> str:
        return "<ReadOnlyFyers>"

    def quotes(self, *a, **kw):
        return _read(self._owner, "quotes", a, kw)

    def history(self, *a, **kw):
        return _read(self._owner, "history", a, kw)

    def depth(self, *a, **kw):
        return _read(self._owner, "depth", a, kw)

    def orderbook(self, *a, **kw):
        return _read(self._owner, "orderbook", a, kw)

    def tradebook(self, *a, **kw):
        return _read(self._owner, "tradebook", a, kw)

    def positions(self, *a, **kw):
        return _read(self._owner, "positions", a, kw)

    def funds(self, *a, **kw):
        return _read(self._owner, "funds", a, kw)

    def get_profile(self, *a, **kw):
        return _read(self._owner, "get_profile", a, kw)

    def holdings(self, *a, **kw):
        return _read(self._owner, "holdings", a, kw)


def hold_sdk(owner, model) -> None:
    """``owner``'s SDK (an account's client), kept here; None drops it."""
    _hold(owner, model)


def read_only(owner) -> ReadOnlyFyers | None:
    """``owner``'s SDK, as everything outside this module may use it."""
    return ReadOnlyFyers(owner) if _holds(owner) else None


def order_sdk(owner):
    """``owner``'s SDK, while send, cancel or modify_stop is placing a call;
    OrderPathViolation at any other time."""
    return _order_sdk(owner)


def connect_sdk(owner, *, limiter_key: str, **kwargs) -> None:
    """Build an account's FyersModel (the only place one is built), in the
    account's rate limit (fyers_rate_limiter, keyed by ``limiter_key``), and
    keep it for ``owner``. Returns nothing: nothing outside this module gets it.
    ``owner`` sees it through read_only(owner); orders reach it through here."""
    from fyers_apiv3 import fyersModel
    from backend.services.fyers_client import _limit_call_time
    from backend.services.fyers_rate_limiter import get_limiter, wrap_fyers_model
    model = _build(fyersModel.FyersModel, kwargs)
    _limit_call_time(model)
    _hold(owner, wrap_fyers_model(model, get_limiter(limiter_key)))


# Non-GET calls to these FYERS paths are orders (place, modify, cancel, exit,
# convert, GTT, baskets, multi-leg, smart orders...): only through the gate.
# Login and the data API are not.
_FYERS_LOGIN_PATHS = ("/api/v3/validate-authcode", "/api/v3/generate-authcode",
                      "/api/v3/token", "/vagator/")


def _is_fyers_order_call(method: str, url) -> bool:
    from urllib.parse import urlsplit
    if str(method).upper() in ("GET", "HEAD", "OPTIONS"):
        return False
    parts = urlsplit(str(url))
    host = (parts.hostname or "").lower()
    if not (host == "fyers.in" or host.endswith(".fyers.in")):
        return False
    return not any(parts.path.startswith(p) for p in _FYERS_LOGIN_PATHS)


def _seal_http() -> None:
    """requests and aiohttp refuse FYERS order calls outside the gate."""
    import requests
    original = requests.Session.request
    if getattr(original, "_fyers_sealed", False):
        return

    def request(self, method, url, *args, **kwargs):
        if _is_fyers_order_call(method, url) and not gate_is_open():
            raise OrderPathViolation(f"{method} {url}: FYERS order calls go through orders.py")
        return original(self, method, url, *args, **kwargs)
    request._fyers_sealed = True
    requests.Session.request = request
    try:
        import aiohttp
    except ImportError:
        return
    original_async = aiohttp.ClientSession._request
    if getattr(original_async, "_fyers_sealed", False):
        return

    async def _request(self, method, str_or_url, *args, **kwargs):
        if _is_fyers_order_call(method, str_or_url) and not gate_is_open():
            raise OrderPathViolation(
                f"{method} {str_or_url}: FYERS order calls go through orders.py")
        return await original_async(self, method, str_or_url, *args, **kwargs)
    _request._fyers_sealed = True
    aiohttp.ClientSession._request = _request


def _refuse_httpcore(request) -> None:
    url = request.url
    full = (url.scheme + b"://" + url.host + url.target).decode("ascii", "replace") \
        if b"://" not in url.target else url.target.decode("ascii", "replace")
    method = request.method.decode("ascii", "replace")
    if _is_fyers_order_call(method, full) and not gate_is_open():
        raise OrderPathViolation(f"{method} {full}: FYERS order calls go through orders.py")


def _httpcore_guard(send):
    if getattr(send, "_fyers_sealed", False):
        return send
    if asyncio.iscoroutinefunction(send):
        async def guarded(self, request, *args, **kwargs):
            _refuse_httpcore(request)
            return await send(self, request, *args, **kwargs)
    else:
        def guarded(self, request, *args, **kwargs):
            _refuse_httpcore(request)
            return send(self, request, *args, **kwargs)
    guarded._fyers_sealed = True
    return guarded


def _seal_httpcore() -> None:
    """Every httpcore class that takes a request (the pools include the proxy
    ones). Written out name by name: the source guard allows no computed names."""
    try:
        import httpcore
    except ImportError:
        return
    httpcore.ConnectionPool.handle_request = _httpcore_guard(
        httpcore.ConnectionPool.handle_request)
    httpcore.AsyncConnectionPool.handle_async_request = _httpcore_guard(
        httpcore.AsyncConnectionPool.handle_async_request)
    httpcore.HTTPConnection.handle_request = _httpcore_guard(
        httpcore.HTTPConnection.handle_request)
    httpcore.AsyncHTTPConnection.handle_async_request = _httpcore_guard(
        httpcore.AsyncHTTPConnection.handle_async_request)
    httpcore.HTTP11Connection.handle_request = _httpcore_guard(
        httpcore.HTTP11Connection.handle_request)
    httpcore.AsyncHTTP11Connection.handle_async_request = _httpcore_guard(
        httpcore.AsyncHTTP11Connection.handle_async_request)
    if hasattr(httpcore.HTTP2Connection, "handle_request"):
        httpcore.HTTP2Connection.handle_request = _httpcore_guard(
            httpcore.HTTP2Connection.handle_request)
    if hasattr(httpcore.AsyncHTTP2Connection, "handle_async_request"):
        httpcore.AsyncHTTP2Connection.handle_async_request = _httpcore_guard(
            httpcore.AsyncHTTP2Connection.handle_async_request)


def _httpcore_unsealed() -> list[str]:
    try:
        import httpcore
    except ImportError:
        return []
    return [name for name, missing in (
        ("ConnectionPool",
         not getattr(httpcore.ConnectionPool.handle_request, "_fyers_sealed", False)),
        ("AsyncConnectionPool",
         not getattr(httpcore.AsyncConnectionPool.handle_async_request, "_fyers_sealed", False)),
        ("HTTPConnection",
         not getattr(httpcore.HTTPConnection.handle_request, "_fyers_sealed", False)),
        ("AsyncHTTPConnection",
         not getattr(httpcore.AsyncHTTPConnection.handle_async_request, "_fyers_sealed", False)),
        ("HTTP11Connection",
         not getattr(httpcore.HTTP11Connection.handle_request, "_fyers_sealed", False)),
        ("AsyncHTTP11Connection",
         not getattr(httpcore.AsyncHTTP11Connection.handle_async_request, "_fyers_sealed", False)),
        ("HTTP2Connection",
         (hasattr(httpcore.HTTP2Connection, "handle_request")
                      and not getattr(httpcore.HTTP2Connection.handle_request, "_fyers_sealed", False))),
        ("AsyncHTTP2Connection",
         (hasattr(httpcore.AsyncHTTP2Connection, "handle_async_request")
                      and not getattr(httpcore.AsyncHTTP2Connection.handle_async_request, "_fyers_sealed", False))),
    ) if missing]


def _seal_http_below() -> None:
    """The layers under requests: http.client (urllib), urllib3's connection
    pools (requests' own adapters, Session.send, PoolManager) and httpx. Found by tests/test_runtime_seal_probes.py:
    sealing only Session.request left Session.send, HTTPAdapter.send, urllib3,
    urllib and httpx open."""
    import http.client
    original = http.client.HTTPConnection.putrequest
    if not getattr(original, "_fyers_sealed", False):
        def putrequest(self, method, url, *args, **kwargs):
            full = url if "://" in str(url) else (
                f"{'https' if isinstance(self, http.client.HTTPSConnection) else 'http'}"
                f"://{self.host}{url}")
            if _is_fyers_order_call(method, full) and not gate_is_open():
                raise OrderPathViolation(
                    f"{method} {full}: FYERS order calls go through orders.py")
            return original(self, method, url, *args, **kwargs)
        putrequest._fyers_sealed = True
        http.client.HTTPConnection.putrequest = putrequest
    try:
        import urllib3.connectionpool as pool
    except ImportError:
        pool = None
    if pool is not None and not getattr(pool.HTTPConnectionPool.urlopen, "_fyers_sealed",
                                        False):
        original_urlopen = pool.HTTPConnectionPool.urlopen

        def urlopen(self, method, url, *args, **kwargs):
            full = url if "://" in str(url) else f"{self.scheme}://{self.host}{url}"
            if _is_fyers_order_call(method, full) and not gate_is_open():
                raise OrderPathViolation(
                    f"{method} {full}: FYERS order calls go through orders.py")
            return original_urlopen(self, method, url, *args, **kwargs)
        urlopen._fyers_sealed = True
        pool.HTTPConnectionPool.urlopen = urlopen
    _seal_httpcore()
    try:
        import httpx
    except ImportError:
        return
    for cls in (httpx.Client, httpx.AsyncClient):
        send = cls.send
        if getattr(send, "_fyers_sealed", False):
            continue
        if asyncio.iscoroutinefunction(send):
            async def guarded(self, request, *args, _send=send, **kwargs):
                if _is_fyers_order_call(request.method, request.url) and not gate_is_open():
                    raise OrderPathViolation(
                        f"{request.method} {request.url}: FYERS order calls go through orders.py")
                return await _send(self, request, *args, **kwargs)
        else:
            def guarded(self, request, *args, _send=send, **kwargs):
                if _is_fyers_order_call(request.method, request.url) and not gate_is_open():
                    raise OrderPathViolation(
                        f"{request.method} {request.url}: FYERS order calls go through orders.py")
                return _send(self, request, *args, **kwargs)
        guarded._fyers_sealed = True
        cls.send = guarded


def _seal_sdk_class(module) -> None:
    """The SDK's FyersModel: built only by connect_sdk, never subclassed."""
    cls = getattr(module, "FyersModel", None)
    if cls is None or cls.__dict__.get("_fyers_sealed"):
        return
    original_init = cls.__init__

    def __init__(self, *args, **kwargs):
        if not _is_building():
            raise OrderPathViolation(
                "the FYERS SDK is built only by backend.services.orders.connect_sdk")
        original_init(self, *args, **kwargs)

    def __init_subclass__(sub, **kwargs):
        raise OrderPathViolation(
            f"{sub.__qualname__}: the FYERS SDK (FyersModel) may not be subclassed")

    cls.__init__ = __init__
    cls.__init_subclass__ = classmethod(__init_subclass__)
    cls._fyers_sealed = True
    stray = cls.__subclasses__()
    if stray:
        raise OrderPathViolation(f"FyersModel was subclassed before it was sealed: {stray}")


_SDK_MODULE = "fyers_apiv3.fyersModel"


class _SealOnImport(importlib.abc.MetaPathFinder):
    """However the SDK is (re)imported — reload included — it comes sealed."""

    def find_spec(self, name, path, target=None):
        if name != _SDK_MODULE:
            return None
        for finder in sys.meta_path:
            if finder is self or not hasattr(finder, "find_spec"):
                continue
            spec = finder.find_spec(name, path, target)
            if spec is not None and spec.loader is not None:
                spec.loader = _SealingLoader(spec.loader)
                return spec
        return None


class _SealingLoader(importlib.abc.Loader):
    def __init__(self, inner):
        self._inner = inner

    def create_module(self, spec):
        return self._inner.create_module(spec)

    def exec_module(self, module):
        self._inner.exec_module(module)
        _seal_sdk_class(module)


def _seal() -> None:
    _seal_http()
    _seal_http_below()
    if not any(isinstance(f, _SealOnImport) for f in sys.meta_path):
        sys.meta_path.insert(0, _SealOnImport())
    if _SDK_MODULE in sys.modules:
        _seal_sdk_class(sys.modules[_SDK_MODULE])
    else:
        try:
            importlib.import_module(_SDK_MODULE)    # sealed by _SealOnImport
        except ImportError:
            pass            # not installed: nothing can build it either


def verify_sealed() -> None:
    """At startup: fail loudly unless the SDK and HTTP are sealed."""
    import requests
    _seal()
    problems = []
    if not getattr(requests.Session.request, "_fyers_sealed", False):
        problems.append("requests is not sealed")
    import http.client
    if not getattr(http.client.HTTPConnection.putrequest, "_fyers_sealed", False):
        problems.append("http.client is not sealed")
    if _httpcore_unsealed():
        problems.append(f"httpcore is not sealed: {_httpcore_unsealed()}")
    module = sys.modules.get(_SDK_MODULE)
    if module is not None:
        import gc
        gc.collect()        # a refused subclass lingers until collected
        cls = module.FyersModel
        if not cls.__dict__.get("_fyers_sealed"):
            problems.append("FyersModel is not sealed")
        if cls.__subclasses__():
            problems.append(f"FyersModel has subclasses: {cls.__subclasses__()}")
    if not any(isinstance(f, _SealOnImport) for f in sys.meta_path):
        problems.append("the import seal is missing")
    if problems:
        raise OrderPathViolation("; ".join(problems))


_seal()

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
CANCELLED_AT_FYERS = 1
ORDER_FILLED = 2

# After a cancel: how often to look for FYERS showing the order ended (for up
# to settings.order_cancel_confirm_seconds).
_CANCEL_POLL_SECONDS = 0.5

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
    # A stop-loss's trigger (see modify_stop): what FYERS last confirmed, the
    # most protective one ever sent, and whether a change's answer was lost.
    trigger_price: float | None = None
    trigger_attempted: float | None = None
    trigger_unknown: bool = False
    # Cancelled, and FYERS hasn't shown it ended: it may still fill. (Its
    # status can't go back to UNKNOWN; this flag makes it count as in doubt.)
    cancel_unconfirmed: bool = False
    # Resolved as "never arrived" and a stop-loss placed on that word: it no
    # longer holds the close slot, but is looked for at FYERS for good.
    lost_watch: bool = False

    @property
    def in_doubt(self) -> bool:
        return in_doubt(self)

    @property
    def age(self) -> float:
        return (datetime.now(timezone.utc) - self.created_at).total_seconds()

    @property
    def may_exist(self) -> bool:
        """FYERS may have it, or have had it."""
        return self.status not in (CREATED, REJECTED) and not (
            self.status == CANCELLED and self.order_id is None)     # withdrawn


def in_doubt(order) -> bool:
    """THE one test of "FYERS may have this order and we can't say what became of
    it": it is UNKNOWN, or it is ACCEPTED but a cancel of it was never confirmed
    (an order's status can't go back to UNKNOWN, so cancel_unconfirmed carries
    that). Nothing outside this module reads either fact itself: a new kind of
    doubt is added here, and in IN_DOUBT_SQL, and every guard has it.

    ``order`` is an Intent, or anything with ``status`` and ``cancel_unconfirmed``.
    """
    return order.status == UNKNOWN or (
        order.status == ACCEPTED and bool(order.cancel_unconfirmed))


def awaiting_resolve(order) -> bool:
    """The user's Resolve may decide it: not yet answered, or in doubt."""
    return order.status in (CREATED, SENDING) or in_doubt(order)


# in_doubt(), for SQL. Keep the two the same.
IN_DOUBT_SQL = "(status = 'UNKNOWN' OR (status = 'ACCEPTED' AND cancel_unconfirmed))"


def _midnight() -> datetime:
    return datetime.combine(datetime.now(IST).date(), time.min, IST)


class IntentStore:
    """order_intents. Each call commits by itself: it must survive a crash."""

    _COLUMNS = ("tag, account_id, symbol, purpose, status, parent_tag, request, "
                "order_id, created_at, payload, position_id, quarantined, "
                "trigger_price::float AS trigger_price, "
                "trigger_attempted::float AS trigger_attempted, trigger_unknown, "
                "cancel_unconfirmed, lost_watch")
    # Today's only: day orders don't outlive the day, nor does the order book.
    _TODAY = "created_at >= :midnight"
    # A stop-loss that is ACCEPTED is doing its job; anything else unfinished
    # blocks new trades in its symbol.
    _UNRESOLVED = (f"(status IN ('CREATED', 'SENDING') OR {IN_DOUBT_SQL} OR quarantined "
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
            "message = COALESCE(:m, message), updated_at = NOW(), "
            # The send attempt, on the database's clock (see send_clock).
            "sent_after = CASE WHEN :s = 'SENDING' AND sent_after IS NULL "
            "THEN NOW() - created_at ELSE sent_after END WHERE tag = :t"),
            {"t": tag, "s": status, "o": order_id or None, "m": message or None})
        if status in (ACCEPTED, REJECTED, FILLED, CANCELLED, RESOLVED) and not (
                old == ACCEPTED and status == ACCEPTED):
            _journal_event(_CLEAR, tag)      # (see journal_in_doubt)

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
                f"AND status = 'ACCEPTED' AND NOT {IN_DOUBT_SQL} AND order_id = ANY(:ids)"),
                {"ids": sorted({o for _, o in pairs})})).all()
        return {(str(a), str(o)) for a, o in rows} & pairs

    async def tags(self, account_id, symbol: str | None = None) -> dict[str, int | None]:
        """Every recorded order's tag and side, for one account (and symbol)."""
        sql = ("SELECT tag, payload->>'side' FROM order_intents WHERE account_id = :a"
               + (" AND symbol = :s" if symbol else ""))
        async with self._session() as s:
            rows = await s.execute(text(sql), {"a": str(account_id), "s": symbol})
            return {r[0]: int(r[1]) if r[1] else None for r in rows}

    async def knows(self, account_id, order_id) -> bool:
        """Is this an order id we sent, or a position's recorded exit?"""
        async with self._session() as s:
            return (await s.execute(text(
                "SELECT 1 FROM order_intents WHERE account_id::text = :a AND order_id = :o "
                "UNION ALL SELECT 1 FROM positions WHERE account_id::text = :a "
                "AND sl_order_id = :o LIMIT 1"),
                {"a": str(account_id), "o": str(order_id)})).first() is not None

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

    async def trigger_sending(self, tag, attempted: float) -> None:
        """Before a stop-loss change goes out: the most protective price ever
        sent, and in doubt until FYERS answers. Raises if it can't be saved."""
        async with self._session() as s:
            await s.execute(text(
                "UPDATE order_intents SET trigger_attempted = :a, trigger_unknown = TRUE, "
                "updated_at = NOW() WHERE tag = :t"), {"t": tag, "a": attempted})
            await s.commit()

    async def trigger_known(self, tag, price: float | None) -> None:
        """FYERS answered (with the price it now has, or None: it kept the old
        one), or showed the order's trigger."""
        async with self._session() as s:
            await s.execute(text(
                "UPDATE order_intents SET trigger_price = COALESCE(:p, trigger_price), "
                "trigger_unknown = FALSE, updated_at = NOW() WHERE tag = :t"),
                {"t": tag, "p": price})
            await s.commit()

    async def cancel_unconfirmed(self, account_id, order_id, doubt: bool,
                                 session=None) -> None:
        """A cancel FYERS hasn't confirmed (True), or FYERS has shown the order
        again (False). With ``session``, as part of the caller's transaction."""
        sql = text("UPDATE order_intents SET cancel_unconfirmed = :d, updated_at = NOW() "
                   "WHERE account_id = :a AND order_id = :o AND status = 'ACCEPTED' "
                   "RETURNING tag")
        params = {"a": str(account_id), "o": str(order_id), "d": doubt}

        def note_in_journal(rows) -> None:
            for (tag,) in rows:
                _journal_event(_DOUBT if doubt else _CLEAR, tag)

        if session is not None:
            note_in_journal((await session.execute(sql, params)).all())
            return
        async with self._session() as s:
            note_in_journal((await s.execute(sql, params)).all())
            await s.commit()

    async def send_clock(self, tags) -> tuple[dict[str, float | None], datetime]:
        """Seconds since each order entered SENDING, and the database's own now.

        Both from the database's clock (NOW()): the app's clock, wrong or moved,
        can't shorten them. None: the send moment wasn't recorded.
        """
        async with get_async_session() as s:
            rows = (await s.execute(text(
                "SELECT tag, EXTRACT(EPOCH FROM (NOW() - (created_at + sent_after)))::float "
                "AS elapsed, NOW() AS db_now FROM order_intents WHERE tag = ANY(:tags)"),
                {"tags": list(tags)})).all()
            now = rows[0].db_now if rows else (await s.execute(text("SELECT NOW()"))).scalar()
        return {r.tag: r.elapsed for r in rows}, now

    async def in_doubt(self, account_id, symbol) -> list[Intent]:
        """Today's orders in this symbol that are in doubt (see in_doubt())."""
        return await self._select(IN_DOUBT_SQL, account_id, symbol)

    async def quarantined(self, account_id=None, symbol=None) -> list[Intent]:
        return await self._select("quarantined", account_id, symbol)

    async def accept_lost(self, tag, session=None) -> None:
        """The user's "never arrived" was accepted (see never_arrived_problems):
        it gives up its close slot, and is watched for good."""
        await self._set_lost(tag, True, session)

    async def reinstate_lost(self, tag, session=None) -> None:
        """The stop-loss placed on that word failed: back to quarantine."""
        await self._set_lost(tag, False, session)

    async def _set_lost(self, tag, accepted: bool, session) -> None:
        sql = text("UPDATE order_intents SET quarantined = :q, lost_watch = :w, "
                   "updated_at = NOW() WHERE tag = :t")
        params = {"t": tag, "q": not accepted, "w": accepted}
        if session is not None:
            await session.execute(sql, params)
            return
        async with self._session() as s:
            await s.execute(sql, params)
            await s.commit()

    async def lost_watched(self, account_id=None, symbol=None) -> list[Intent]:
        """Every one, of any day: they are looked for for good."""
        sql = f"SELECT {self._COLUMNS} FROM order_intents WHERE lost_watch"
        params: dict = {}
        if account_id is not None:
            sql += " AND account_id = :a"
            params["a"] = str(account_id)
        if symbol is not None:
            sql += " AND symbol = :s"
            params["s"] = symbol
        async with get_async_session() as s:
            rows = (await s.execute(text(sql + " ORDER BY created_at"), params)).mappings().all()
        return [Intent(**r) for r in rows]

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

    async def last_close(self, position_id) -> Intent | None:
        """The newest close saved for this position."""
        async with get_async_session() as s:
            row = (await s.execute(text(
                f"SELECT {self._COLUMNS} FROM order_intents WHERE position_id = :p "
                "AND purpose = :c ORDER BY created_at DESC LIMIT 1"),
                {"p": position_id, "c": CLOSE})).mappings().first()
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


# --- Symbol holds (migration 061) ---------------------------------------------------
#
# A working stop-loss that is not the right one for its position (larger than it, or on
# the wrong side) could, if it triggered, open or add to a position. stop_watchdog
# cancels it (confirmed at FYERS) and holds the symbol. The hold is a database row, so
# it is in force after a restart, before any order path runs, and every gate reads it
# from the database. It is also written to the order journal (HOLD / RELEASE lines), so
# that with the database down the fallback still sees it, and the journal's rotation
# carries it on. A hold never lapses by date: it is released only on FYERS' word, by
# stop_watchdog, and a hold from an earlier day only when FYERS shows the symbol flat
# with no working order.

OVERSIZED, NO_STOP, REVERSED = "OVERSIZED", "NO_STOP", "REVERSED"


@dataclass(frozen=True)
class Hold:
    account_id: str
    symbol: str
    state: str                  # OVERSIZED: cancel not confirmed; NO_STOP: cancelled; REVERSED
    stop_order_id: str | None
    stop_quantity: int | None
    held_quantity: int | None   # what FYERS showed held when last read
    why: str
    since: datetime | None = None

    @property
    def from_an_earlier_day(self) -> bool:
        return self.since is not None and self.since.astimezone(IST).date() < \
            datetime.now(IST).date()


_HOLD_COLUMNS = ("account_id, symbol, state, stop_order_id, stop_quantity, held_quantity, "
                 "why, created_at")
# The last answer for each symbol, used ONLY when the database can't be read.
_hold_seen: dict[tuple[str, str], Hold | None] = {}


def _as_hold(row) -> Hold:
    return Hold(str(row[0]), row[1], row[2], row[3], row[4], row[5], row[6], row[7])


def _is_uuid(value) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


async def get_hold(account_id, symbol: str) -> Hold | None:
    """The hold on this symbol, if any. Raises if the database can't be read."""
    if not _is_uuid(account_id):
        return None         # no account like that can have a hold
    async with get_async_session() as s:
        row = (await s.execute(text(
            f"SELECT {_HOLD_COLUMNS} FROM symbol_holds WHERE account_id = :a AND symbol = :s"),
            {"a": str(account_id), "s": symbol})).first()
    hold = _as_hold(row) if row else None
    _hold_seen[(str(account_id), symbol)] = hold
    return hold


async def known_hold(account_id, symbol: str) -> Hold | None:
    """The hold on this symbol: from the database, or if that can't be read, what was
    last known (nothing, in a process that never read it: see symbol_in_doubt, which
    then asks the journal)."""
    try:
        return await get_hold(account_id, symbol) or _pending_hold(account_id, symbol)
    except Exception as exc:
        logger.error("Could not read %s's hold from the database: %s", symbol, exc)
        seen = _hold_seen.get((str(account_id), symbol))
        if seen is not None:
            return seen
        state = journal_hold_state(account_id, symbol)
        if state is None:
            return None
        return Hold(str(account_id), symbol, state, None, None, None,
                    "the order journal shows it held, and the database can't be read")


def _pending_hold(account_id, symbol: str) -> Hold | None:
    """A hold whose release the journal began and never confirmed: still held, even if the
    database row is gone (only RELEASE_CONFIRMED, written once the sweep sees the row gone,
    ends it)."""
    if (str(account_id), symbol) not in journal_pending_releases():
        return None
    state = journal_hold_state(account_id, symbol)
    if state is None:
        return None
    return Hold(str(account_id), symbol, state, None, None, None,
                "its release was begun and not confirmed in the order journal")


async def holds_for(account_id) -> list[Hold]:
    if not _is_uuid(account_id):
        return []
    async with get_async_session() as s:
        rows = (await s.execute(text(
            f"SELECT {_HOLD_COLUMNS} FROM symbol_holds WHERE account_id = :a ORDER BY symbol"),
            {"a": str(account_id)})).all()
    return [_as_hold(r) for r in rows]


async def all_holds() -> list[Hold]:
    """Every hold, every account."""
    async with get_async_session() as s:
        rows = (await s.execute(text(
            f"SELECT {_HOLD_COLUMNS} FROM symbol_holds ORDER BY account_id, symbol"))).all()
    return [_as_hold(r) for r in rows]


async def set_hold(account_id, symbol: str, state: str, why: str, *, stop_order_id=None,
                   stop_quantity: int | None = None, held_quantity: int | None = None,
                   session=None) -> None:
    """Hold the symbol, or change the hold's state. What is not given is kept.

    A new hold, or a new state, goes to the journal first (durably, as an order does
    before it is sent); a journal that can't be written is logged loudly, and the
    database row (which is what the gates read) is written regardless."""
    account_id = str(account_id)
    try:
        before = await get_hold(account_id, symbol)
    except Exception:
        before = None
    if before is None or before.state != state:
        try:
            _journal_hold(account_id, symbol, state)
        except OSError as exc:
            logger.error("Order journal: could not record the hold on %s: %s", symbol, exc)
            await send_critical_alert(
                f"hold-journal:{account_id}:{symbol}",
                f"{symbol} (account {account_id}): its hold is recorded in the database but "
                f"the order journal can't be written. With the database down it would not "
                f"show as held.")
    sql = text(
        "INSERT INTO symbol_holds (account_id, symbol, state, stop_order_id, stop_quantity, "
        "held_quantity, why) VALUES (:a, :s, :st, :o, :q, :h, :w) "
        "ON CONFLICT (account_id, symbol) DO UPDATE SET state = EXCLUDED.state, "
        "stop_order_id = COALESCE(EXCLUDED.stop_order_id, symbol_holds.stop_order_id), "
        "stop_quantity = COALESCE(EXCLUDED.stop_quantity, symbol_holds.stop_quantity), "
        "held_quantity = COALESCE(EXCLUDED.held_quantity, symbol_holds.held_quantity), "
        "why = EXCLUDED.why, updated_at = NOW()")
    params = {"a": account_id, "s": symbol, "st": state,
              "o": None if stop_order_id is None else str(stop_order_id),
              "q": stop_quantity, "h": held_quantity, "w": why}
    if session is not None:
        await session.execute(sql, params)
    else:
        async with get_async_session() as s:
            await s.execute(sql, params)
            await s.commit()
    _hold_seen.pop((account_id, symbol), None)


class HoldReleaseFailed(Exception):
    """The database step of a release failed: the hold stays."""


async def release_hold(account_id, symbol: str) -> None:
    """Lift a hold, in this order: the journal's RELEASE_PENDING (durably; the hold still
    counts as held until the end), the database row deleted and committed, then
    RELEASE_CONFIRMED. If the pending line can't be written, or the database step fails,
    nothing is released (the hold stays and this raises; the second also alerts). If only
    the last line fails, the database is released and the journal still says held until
    ``reconcile_pending_releases`` writes it. Never sends an order. Raises OSError (the
    journal) or HoldReleaseFailed (the database)."""
    account_id = str(account_id)
    _journal_release_pending(account_id, symbol)
    try:
        async with get_async_session() as s:
            await s.execute(text("DELETE FROM symbol_holds WHERE account_id = :a AND symbol = :s"),
                            {"a": account_id, "s": symbol})
            await s.commit()
    except Exception as exc:
        _hold_seen.pop((account_id, symbol), None)
        logger.error("Could not release the hold on %s: %s", symbol, exc)
        await send_critical_alert(
            f"hold-release-db:{account_id}:{symbol}",
            f"{symbol} (account {account_id}): the release of its hold FAILED at the database "
            f"({exc}). It stays held; the order journal shows it held too.")
        raise HoldReleaseFailed(f"{symbol}: the database step failed ({exc})") from exc
    _hold_seen[(account_id, symbol)] = None
    await _confirm_release(account_id, symbol)


release_hold_by_user = release_hold     # the admin's release is the same steps


async def _confirm_release(account_id: str, symbol: str) -> None:
    try:
        _journal_hold(account_id, symbol, None)
    except OSError as exc:
        logger.error("Order journal: could not confirm the release of %s: %s", symbol, exc)
        await send_critical_alert(
            f"hold-release-journal:{account_id}:{symbol}",
            f"{symbol} (account {account_id}): its hold is released in the database, but the "
            f"order journal can't be written, so it still shows as held (and would, with "
            f"the database down).")


async def reconcile_pending_releases() -> None:
    """A release the journal began and never confirmed (a crash between the database delete
    and the last line, or a failed one): with the database row gone, write RELEASE_CONFIRMED;
    with the row still there, or the database unreadable, it stays held."""
    for account_id, symbol in sorted(journal_pending_releases()):
        try:
            if await get_hold(account_id, symbol) is not None:
                continue
        except Exception as exc:
            logger.error("Pending release of %s not reconciled: %s", symbol, exc)
            continue
        await _confirm_release(account_id, symbol)


def hold_blocks(hold: Hold, purpose: str | None, quantity: int | None = None) -> str | None:
    """Why this order may not be sent in the held symbol; None if it may.

    Entries and closes: never. A stop-loss: only once the oversized one is confirmed
    cancelled (NO_STOP), and no larger than what FYERS showed held. After a fill
    during the cancel (REVERSED) nothing at all. Cancels aren't orders here: they are
    never gated, and they can't open a position.
    """
    if (purpose == STOP_LOSS and hold.state == NO_STOP and quantity is not None
            and hold.held_quantity is not None and 0 < int(quantity) <= hold.held_quantity):
        return None
    return (f"{hold.symbol} is on hold ({hold.state}): {hold.why}. Nothing is sent in it "
            f"until it is settled with FYERS")


# --- What is ours -------------------------------------------------------------
#
# Only fills that carry a tag we recorded are ours. A position, an intent, an
# order's acknowledgement, a tag that merely looks like ours or an equal net
# quantity prove nothing: the shares may be the user's.

async def our_tags(account_id, symbol: str | None = None) -> dict[str, int | None]:
    """The tags of the orders we recorded for this account (and symbol), each with its
    side. From the journal (side unknown) when the database can't be read."""
    try:
        return await store.tags(account_id, symbol)
    except Exception as exc:
        logger.error("Our orders are read from the journal (database: %s)", exc)
    try:
        events = _journaled().events
    except OSError as exc:
        logger.error("Order journal unreadable: %s", exc)
        return {}
    return {e[1]: None for e in events if e[0] == _SEND_ENTRY and e[2] == str(account_id)
            and (symbol is None or e[3] == symbol)}


def _tag_of(row: dict) -> str:
    return str(row.get("orderTag") or "").split(":", 1)[-1]


async def owned(client, account_id, symbol: str) -> int | None:
    """Our net shares in ``symbol``: bought less sold by the fills FYERS' trade book shows
    under our tags. 0: we bought (or sold) and have since closed it. None: no proof either
    way (the trade book can't be read, or shows no fill of ours), so nothing may be sent."""
    tags = await our_tags(account_id, symbol)
    try:
        with priority_calls():      # a close must not be refused for our own data budget
            trades = client._fyers_model.tradebook()
        if not isinstance(trades, dict) or trades.get("s") != "ok":
            return None
        fills = [t for t in trades.get("tradeBook") or [] if _tag_of(t) in tags]
        net, rows = 0, None
        for t in fills:
            side = tags[_tag_of(t)] or int(t.get("side") or 0)
            if side not in (1, -1):     # the database is down and the trade doesn't say
                if rows is None:
                    with priority_calls():
                        book = client._fyers_model.orderbook()
                    rows = {str(o.get("id")): o for o in book.get("orderBook") or []}
                side = int(rows[str(t.get("orderNumber"))]["side"])
            net += side * int(t.get("tradedQty") or 0)
        return net if fills else None
    except Exception as exc:
        logger.warning("Trade book unreadable (owned): %s", exc)
        return None


def fill_price_by_tag(client, tag: str) -> float | None:
    """The average price the trade book shows for this tag's fills; None if it shows none."""
    try:
        with priority_calls():
            trades = client._fyers_model.tradebook()
        fills = [(int(t["tradedQty"]), float(t["tradePrice"]))
                 for t in trades.get("tradeBook") or [] if _tag_of(t) == tag]
        total = sum(q for q, _ in fills)
        return sum(q * p for q, p in fills) / total if total else None
    except Exception as exc:
        logger.warning("Fill price of %s unreadable: %s", tag, exc)
        return None


def filled_by_tag(client, tag: str) -> int | None:
    """Shares the trade book shows filled under this tag; None if it can't be read."""
    try:
        with priority_calls():
            trades = client._fyers_model.tradebook()
        if not isinstance(trades, dict) or trades.get("s") != "ok":
            return None
        return sum(int(t.get("tradedQty") or 0) for t in trades.get("tradeBook") or []
                   if _tag_of(t) == tag)
    except Exception as exc:
        logger.warning("Trade book unreadable: %s", exc)
        return None


async def wait_for_fills(client, tag: str) -> int:
    """The shares proven filled under this tag, giving a just-sent order time to show."""
    for attempt in range(_VISIBLE_POLLS):
        filled = filled_by_tag(client, tag)
        if filled:
            return filled
        if attempt < _VISIBLE_POLLS - 1:
            await asyncio.sleep(_VISIBLE_PAUSE)
    return 0


async def _is_our_order(client, account_id, order_id) -> bool:
    """May we cancel it? Our records know the id, or its row carries one of our tags."""
    try:
        if await store.knows(account_id, order_id):
            return True
    except Exception as exc:
        logger.error("Order ids unreadable (%s); judging %s by its tag", exc, order_id)
    tags = await our_tags(account_id)
    try:
        with priority_calls():
            book = client._fyers_model.orderbook()
        return any(str(o.get("id")) == str(order_id) and _tag_of(o) in tags
                   for o in book.get("orderBook") or [])
    except Exception as exc:
        logger.warning("Order book unreadable: %s", exc)
        return False


async def _exposure(client, account_id, symbol: str) -> str | None:
    """Why no new position may be opened in ``symbol`` now; None if everything FYERS shows
    in it is ours. An entry would net against outside shares, or join an outside order."""
    try:
        with priority_calls():
            net = positions_net(client)
            book = client._fyers_model.orderbook()
        rows = book.get("orderBook") if book.get("s") == "ok" else None
    except Exception as exc:
        logger.warning("Order book unreadable: %s", exc)
        net = rows = None
    if net is None or rows is None:
        return "FYERS' positions and order book can't both be read"
    tags = await our_tags(account_id, symbol)
    outside = net.get(symbol, 0)
    if outside:
        outside -= await owned(client, account_id, symbol) or 0
    foreign = [o for o in rows if o.get("symbol") == symbol
               and o.get("status") in ORDER_LIVE and _tag_of(o) not in tags]
    if outside or foreign:
        return (f"FYERS shows {outside} shares and {len(foreign)} working order(s) in "
                f"{symbol} that are not ours; they are left alone")
    return None


async def is_blocked(account_id, symbol: str) -> bool:
    """Is some order for this symbol in an unresolved state, or the symbol held? Fails closed."""
    if await known_hold(account_id, symbol) is not None:
        return True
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
#     SEND <tag> <time> <account> <symbol> <sum>
#                                 written, and fsynced with its directory,
#                                 before that order goes to FYERS. (Older
#                                 journals have no account or symbol: such a
#                                 SEND can't be told from one in any symbol.)
#     CLEAR <tag> <time> <sum>    the answer about that order is known (it was
#                                 accepted or refused, ended, resolved...)
#     DOUBT <tag> <time> <sum>    it is in doubt again (a cancel of it was never
#                                 confirmed)
#                                 A SEND stays "in doubt" until its CLEAR: that
#                                 is what in_doubt falls back on when the
#                                 database can't be read (see symbol_in_doubt).
#     MARK <time> <sum>           after a damaged last line (see below)
#     CANCEL <order id> <time> <sum>
#     MODIFY <order id> <trigger> <time> <sum>
#                                 before a cancel, or a stop-loss change to
#                                 that trigger price
#     HOLD <account> <symbol> <state> <time> <sum>
#     RELEASE <account> <symbol> <time> <sum>
#                                 a symbol hold (see symbol_holds) was made, or
#                                 changed state, or ended. The fallback treats a
#                                 HOLD with no later RELEASE as blocking, and
#                                 rotation carries each unreleased one over.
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
_CLEAR, _DOUBT = "CLEAR", "DOUBT"
_HOLD_ENTRY, _RELEASE = "HOLD", "RELEASE"
#     CARRIED <account> <IST date> <late 0|1> <SYMBOL=qty,...|-> <time> <sum>
#                                 what the account carried into that day (see
#                                 `ensure_snapshot`); read back when the database can't be.
#                                 It is not an order: nothing about holds or doubt.
_CARRIED = "CARRIED"
# A release is two lines: RELEASE_PENDING before the database row goes, RELEASE_CONFIRMED
# after it has. A HOLD with only a PENDING after it is STILL HELD. (A plain RELEASE, from
# an earlier journal, counts as confirmed.)
_RELEASE_PENDING, _RELEASE_CONFIRMED = "RELEASE_PENDING", "RELEASE_CONFIRMED"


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
    # (kind, tag, account, symbol, time, line number) for each SEND / CLEAR /
    # DOUBT; the numbers of the lines that are damaged; and how many lines.
    events: tuple = ()
    damaged_lines: tuple = ()
    lines: int = 0

    def __new__(cls, tags=(), begun=None, damaged=False, end=0, trusted_from=None,
                events=(), damaged_lines=(), lines=0):
        self = super().__new__(cls, tags)
        self.begun, self.damaged, self.end = begun, damaged, end
        self.trusted_from = trusted_from
        self.events, self.damaged_lines, self.lines = tuple(events), tuple(damaged_lines), lines
        return self

    def vouches_for(self, created_at: datetime) -> bool:
        return self.trusted_from is not None and self.trusted_from <= created_at


def _parse_journal(data: bytes, start: int = 0) -> JournalContents:
    tags: set[str] = set()
    begun, damaged, end = None, False, start
    trusted, after_damage = None, False
    events, damaged_lines, lineno = [], [], 0
    previous = None         # the time on the line before
    pos = start
    while pos < len(data):
        newline = data.find(b"\n", pos)
        raw = data[pos:] if newline < 0 else data[pos:newline]
        pos = len(data) if newline < 0 else newline + 1
        if newline >= 0:
            end = pos
        if not raw:
            continue
        lineno += 1
        try:
            fields = raw.decode("ascii").split(" ")
            body = " ".join(fields[:-1])
            if len(fields) < 3 or fields[-1] != _checksum(body):
                raise ValueError("bad checksum")
            if fields[0] == _BEGIN and len(fields) == 3:
                at = datetime.fromisoformat(fields[1])
                if start == 0 and begun is None and not tags and not damaged:
                    begun = trusted = at
            elif fields[0] == _SEND_ENTRY and len(fields) in (4, 6):
                at = datetime.fromisoformat(fields[2])
                tags.add(fields[1])
                events.append((_SEND_ENTRY, fields[1], *(fields[3:5] if len(fields) == 6
                                                         else (None, None)), at, lineno))
            elif fields[0] in (_CLEAR, _DOUBT) and len(fields) == 4:
                at = datetime.fromisoformat(fields[2])
                events.append((fields[0], fields[1], None, None, at, lineno))
            elif fields[0] == _HOLD_ENTRY and len(fields) == 6:
                at = datetime.fromisoformat(fields[4])
                events.append((_HOLD_ENTRY, fields[3], fields[1], fields[2], at, lineno))
            elif fields[0] in (_RELEASE, _RELEASE_CONFIRMED) and len(fields) == 5:
                at = datetime.fromisoformat(fields[3])
                events.append((_RELEASE, None, fields[1], fields[2], at, lineno))
            elif fields[0] == _RELEASE_PENDING and len(fields) == 5:
                at = datetime.fromisoformat(fields[3])
                events.append((_RELEASE_PENDING, None, fields[1], fields[2], at, lineno))
            elif fields[0] == _CARRIED and len(fields) == 7:
                at = datetime.fromisoformat(fields[5])
                _decode_carried(fields[4])
                events.append((_CARRIED, fields[4], fields[1], f"{fields[2]}|{fields[3]}",
                               at, lineno))
            elif fields[0] == _MARK and len(fields) == 3:
                at = datetime.fromisoformat(fields[1])
            elif fields[0] == _CANCEL and len(fields) == 4:
                at = datetime.fromisoformat(fields[2])     # (an order id, not a tag)
            elif fields[0] == _MODIFY and len(fields) in (4, 5):
                if len(fields) == 5:
                    float(fields[2])                        # the trigger price
                at = datetime.fromisoformat(fields[-2])
            else:
                raise ValueError("unknown entry")
            if previous is not None and at < previous:
                # Lines are appended in order, each timestamped under the lock: one
                # earlier than the line before means the clock was set back, and
                # nothing about its time can be trusted. Damage, like a bad checksum
                # (its event, if any, still counts).
                previous = at
                damaged, after_damage, trusted = True, True, None
                damaged_lines.append(lineno)
                continue
            previous = at
            if after_damage:
                trusted, after_damage = at, False
        except ValueError:      # (UnicodeDecodeError is one)
            damaged, after_damage, trusted = True, True, None
            damaged_lines.append(lineno)
    if begun is None and not damaged:
        trusted = None          # no BEGIN: not a journal from its start
    return JournalContents(tags, begun, damaged, end, trusted, events, damaged_lines, lineno)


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


def _begin_entry(following: bytes) -> bytes:
    """A journal's first line: never dated later than the line that follows it
    (that one was stamped first)."""
    begun = datetime.now(timezone.utc)
    for field in following.split(b"\n", 1)[0].decode("ascii", "replace").split(" "):
        try:
            begun = min(begun, datetime.fromisoformat(field))
            break
        except (ValueError, TypeError):
            continue
    return _entry(_BEGIN, begun.isoformat())


def _append(fd: int, path: Path, *entries: bytes) -> None:
    out = b""
    size = os.fstat(fd).st_size
    if size == 0:
        out += _begin_entry(entries[0] if entries else b"")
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


# tag -> (account id, symbol), set by send() just before it journals the order
# (_journal(tag) keeps its one argument).
_scope: dict[str, tuple[str, str]] = {}


def _journal(tag: str) -> None:
    """On record, durably, that this order is about to be sent."""
    where = _scope.pop(tag, None)
    with _locked_journal() as (fd, path):
        _append(fd, path, _entry(_SEND_ENTRY, tag, datetime.now(timezone.utc).isoformat(),
                                 *(where or ())))


def _journal_event(kind: str, tag: str) -> None:
    """CLEAR or DOUBT for an order. Best effort: a CLEAR that isn't written
    leaves the journal saying "in doubt", which is the safe side; a DOUBT that
    isn't written is logged loudly."""
    if not _journal_file().exists():
        return          # (no journal yet: nothing sent, nothing to clear)
    try:
        with _locked_journal() as (fd, path):
            _append(fd, path, _entry(kind, tag, datetime.now(timezone.utc).isoformat()))
    except OSError as exc:
        logger.error("Order journal: could not record %s for %s: %s", kind, tag, exc)


def _journal_hold(account_id: str, symbol: str, state: str | None) -> None:
    """HOLD (with its state) or, with ``state`` None, RELEASE: durably, like a SEND.
    Raises OSError."""
    now = datetime.now(timezone.utc).isoformat()
    entry = (_entry(_HOLD_ENTRY, account_id, symbol, state, now) if state
             else _entry(_RELEASE_CONFIRMED, account_id, symbol, now))
    with _locked_journal() as (fd, path):
        _append(fd, path, entry)


def _journal_release_pending(account_id: str, symbol: str) -> None:
    """RELEASE_PENDING: the release has begun; the hold still counts as held. Raises OSError."""
    entry = _entry(_RELEASE_PENDING, account_id, symbol, datetime.now(timezone.utc).isoformat())
    with _locked_journal() as (fd, path):
        _append(fd, path, entry)


def _encode_carried(carried: dict[str, int]) -> str:
    return ",".join(f"{s}={q}" for s, q in sorted(carried.items())) or "-"


def _decode_carried(payload: str) -> dict[str, int]:
    """Raises ValueError for a payload that is not one."""
    if payload == "-":
        return {}
    out = {}
    for part in payload.split(","):
        symbol, _, quantity = part.rpartition("=")
        if not symbol:
            raise ValueError("bad carried-in payload")
        out[symbol] = int(quantity)
    return out


def _journal_carried(account_id: str, day: str, late: bool, carried: dict[str, int]) -> None:
    """The snapshot, durably, like a SEND. Raises OSError."""
    entry = _entry(_CARRIED, account_id, day, "1" if late else "0", _encode_carried(carried),
                   datetime.now(timezone.utc).isoformat())
    with _locked_journal() as (fd, path):
        _append(fd, path, entry)


def journal_carried(account_id, day: str) -> dict[str, int] | None:
    """What the journal (the rotation day's archives, then the file in use) says the account
    carried into that IST day: the FIRST such line, as the database keeps the first. None if
    it has none or can't be read."""
    try:
        files = [*(_parse_journal(p.read_bytes()) for p in _day_archives()), _journaled()]
    except OSError:
        return None
    for journal in files:
        for kind, payload, acct, when, _at, _line in journal.events:
            if kind == _CARRIED and acct == str(account_id) and when.split("|")[0] == day:
                return _decode_carried(payload)
    return None


def journal_holds() -> dict[tuple[str, str], str]:
    """(account, symbol) -> state, for every unreleased HOLD the journal (the rotation day's
    archives, then the file in use) shows; empty if it can't be read."""
    try:
        files = [*(_parse_journal(p.read_bytes()) for p in _day_archives()), _journaled()]
    except OSError:
        return {}
    return _unreleased_holds([event for journal in files for event in journal.events])


_pending_cache: list = [None, frozenset()]      # (journal files' stamp, pending releases)


def journal_pending_releases() -> set[tuple[str, str]]:
    """The holds whose release was begun (PENDING) and never confirmed."""
    try:
        paths = [*_day_archives(), _journal_file()]
        stamp = tuple((str(p), s.st_mtime_ns, s.st_size) for p in paths
                      if p.exists() for s in [p.stat()])
        if _pending_cache[0] == stamp:
            return set(_pending_cache[1])       # (nothing was written since the last read)
        files = [*(_parse_journal(p.read_bytes()) for p in _day_archives()), _journaled()]
    except OSError:
        return set()
    found = _pending_releases([event for journal in files for event in journal.events])
    _pending_cache[:] = [stamp, frozenset(found)]
    return found


def journal_hold_state(account_id, symbol: str) -> str | None:
    """The state of an unreleased HOLD the journal shows for this symbol, if any."""
    return journal_holds().get((str(account_id), symbol))


def _unreleased_holds(events) -> dict[tuple[str, str], str]:
    """(account, symbol) -> state, for each HOLD with no RELEASE after it."""
    held: dict[tuple[str, str], str] = {}
    for kind, tag, acct, sym, _at, _line in events:
        if kind == _HOLD_ENTRY:
            held[(acct, sym)] = tag
        elif kind == _RELEASE:
            held.pop((acct, sym), None)
    return held


def _pending_releases(events) -> set[tuple[str, str]]:
    """The held (account, symbol)s with a RELEASE_PENDING after their HOLD and no confirmed
    RELEASE after that."""
    held, pending = set(), set()
    for kind, _tag, acct, sym, _at, _line in events:
        key = (acct, sym)
        if kind == _HOLD_ENTRY:
            held.add(key)
            pending.discard(key)
        elif kind == _RELEASE_PENDING and key in held:
            pending.add(key)
        elif kind == _RELEASE:
            held.discard(key)
            pending.discard(key)
    return pending


def journal_in_doubt(account_id, symbol: str, exclude_tag: str | None = None) -> str | None:
    """What the journal says when the database can't be read: None only if it
    POSITIVELY shows no order in doubt for this account and symbol; else why not.

    In doubt, by the journal: SENT (for this account and symbol, or a SEND too
    old to say) and not CLEARed since, or DOUBTed since its CLEAR. "Since" and
    "today" are the journal's own, in line order: the archives of the latest
    rotation day (see _day_archives), then the journal file in use.
    No clock is read: a clock that jumps can't hide an order. A line dated
    before the line above it is damage (see _parse_journal).
    Nothing is shown if the journal is missing, unreadable or has no BEGIN, or
    has a damaged line at or before this symbol's latest entry (or, with none,
    anywhere), or its last line is damaged: a damaged line may have been a SEND
    of this very symbol. The same goes for each of those archives: one that
    can't be read, doesn't begin properly or ends damaged shows nothing.
    """
    try:
        active = _journaled()
        archived = [_parse_journal(p.read_bytes()) for p in _day_archives()]
    except OSError as exc:
        return f"the order journal can't be read ({exc})"
    if active.begun is None:
        return "the order journal is missing, or doesn't begin properly"
    events, damaged_lines, lines = [], [], 0
    for journal in (*archived, active):
        if journal.begun is None:
            return "an archived order journal doesn't begin properly"
        if journal is not active and journal.lines in journal.damaged_lines:
            return "an archived order journal ends in a damaged line"
        events += [(*event[:-1], event[-1] + lines) for event in journal.events]
        damaged_lines += [number + lines for number in journal.damaged_lines]
        lines += journal.lines
    mine = {}           # tag -> pending, for the SENDs that may be this symbol's
    latest = 0
    holding = None
    for kind, tag, acct, sym, at, line in events:
        if kind in (_RELEASE_PENDING, _CARRIED):
            continue            # (a release begun: still held until it is confirmed; a
            #                     carried-in snapshot is no order)
        if kind in (_HOLD_ENTRY, _RELEASE):
            if sym == symbol and acct == str(account_id):
                holding = tag if kind == _HOLD_ENTRY else None
                latest = max(latest, line)
        elif kind == _SEND_ENTRY:
            if sym is not None and (sym != symbol or acct != str(account_id)):
                continue
            mine[tag] = True
            latest = max(latest, line)
        elif tag in mine:
            mine[tag] = kind == _DOUBT
            latest = max(latest, line)
    if damaged_lines and (lines in damaged_lines
                          or latest == 0 or damaged_lines[0] <= latest):
        return ("the order journal is damaged where it can't be told apart from an "
                f"order in {symbol}")
    if holding is not None:
        return (f"the order journal shows {symbol} on hold ({holding}) and not released")
    pending = [tag for tag, doubt in mine.items() if doubt and tag != exclude_tag]
    if pending:
        return (f"the order journal shows order {pending[0]} in {symbol} as sent and "
                f"never answered or settled")
    return None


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


def _archives() -> list[tuple[int, str, Path]]:
    """(sequence, rotation date, file) of every archived journal, in order."""
    path = _journal_file()
    pattern = re.compile(rf"{re.escape(path.stem)}\.(\d{{8}})\.r(\d+){re.escape(path.suffix)}")
    try:
        names = os.listdir(path.parent / "archive")
    except FileNotFoundError:
        return []
    found = []
    for name in names:
        match = pattern.fullmatch(name)
        if match:
            found.append((int(match[2]), match[1], path.parent / "archive" / name))
    return sorted(found)


def _day_archives() -> list[Path]:
    """The archives the fallback reads: all from the latest rotation's day,
    which holds everything of the current trading day that has been archived.
    The day is read from the names, not from a clock. Raises OSError."""
    found = _archives()
    if not found:
        return []
    active = os.stat(_journal_file()).st_ino if _journal_file().exists() else None
    return [file for _, day, file in found
            if day == found[-1][1]
            and os.stat(file).st_ino != active]     # (a rotation cut short: read once)


async def rotate_journal() -> bool:
    """Archive the journal once every order in it is finished. Never deletes it.

    Run by the scheduler after market close only (16:00 IST), and only if the
    database can be asked and shows every order in it final. Today's journal
    stays. The swap holds the lock that journal writes take, so nothing is
    written into a file while it is being archived; a line written after the
    database was asked is carried into the new journal as well. (The lock is not
    held while asking: a send in this process would block the event loop on it.)
    """
    path = _journal_file()
    try:
        snapshot = path.read_bytes()
    except OSError:
        return False
    contents = _parse_journal(snapshot)
    if contents.begun is None and not contents and not contents.damaged:
        return False        # nothing there
    if contents.begun is not None and contents.begun.astimezone(IST).date() >= \
            datetime.now(IST).date():
        return False        # today's
    try:
        if await store.any_unfinished():
            return False
        for tag in contents:
            intent = await store.get(tag)
            if intent is not None and intent.status in ACTIVE:
                return False
    except Exception as exc:
        logger.warning("Order journal not rotated: the database can't be asked: %s", exc)
        return False
    try:
        kept = await all_holds()
    except Exception as exc:
        logger.warning("Order journal not rotated: the holds can't be read: %s", exc)
        return False
    archive = path.parent / "archive"
    archive.mkdir(exist_ok=True)
    with _locked_journal() as (fd, path):
        data = path.read_bytes()
        if not data.startswith(snapshot):
            return False    # another process rotated it meanwhile
        late = data[len(snapshot):].lstrip(b"\n")
        if late and not late.endswith(b"\n"):
            late += b"\n"          # (a torn line stays torn: it doesn't swallow the next)
        # Every hold not yet released goes into the new journal: from this file's own
        # lines and from the database (which also covers a hold whose line was damaged).
        carried = {(a, sy): st for (a, sy), st in
                   _unreleased_holds(_parse_journal(data).events).items()}
        carried.update({(h.account_id, h.symbol): h.state for h in kept})
        now = datetime.now(timezone.utc).isoformat()
        late += b"".join(_entry(_HOLD_ENTRY, a, sy, st, now)
                         for (a, sy), st in sorted(carried.items()))
        # (a release begun and not confirmed is carried too: the hold is still held)
        late += b"".join(_entry(_RELEASE_PENDING, a, sy, now) for (a, sy) in sorted(
            _pending_releases(_parse_journal(data).events) & set(carried)))
        number = max((n for n, _, _ in _archives()), default=0) + 1
        target = archive / f"{path.stem}.{datetime.now(IST):%Y%m%d}.r{number:05d}{path.suffix}"
        os.link(path, target)           # fails, rather than replaces, if the name is taken
        _fsync_dir(archive)
        # The new journal is complete before it takes the old one's place.
        fresh = path.with_name(path.name + ".new")
        with fresh.open("wb") as f:
            f.write(_begin_entry(late) + late)
            f.flush()
            os.fsync(f.fileno())
        os.replace(fresh, path)
        _fsync_dir(path.parent)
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


async def symbol_in_doubt(account_id, symbol: str, exclude_tag: str | None = None,
                           purpose: str | None = None,
                           quantity: int | None = None) -> tuple[str | None, bool]:
    """(why, from_journal): why an order may not be sent in this symbol because
    another one there is in doubt; None only if that is POSITIVELY known not to be.

    From the database. If it can't be read: from the journal (the same
    append-only evidence recovery uses), which must positively show nothing in
    doubt for this account and symbol (see journal_in_doubt). Never "go ahead"
    on a guess.
    """
    try:
        hold = await get_hold(account_id, symbol) or _pending_hold(account_id, symbol)
    except Exception as exc:
        # The hold can't be read: what this process last knew, and the journal's HOLD
        # and RELEASE lines for what it can't know (a fresh process knows nothing).
        logger.error("Could not read %s's hold from the database: %s", symbol, exc)
        hold = _hold_seen.get((str(account_id), symbol))
        held = journal_in_doubt(account_id, symbol, exclude_tag)
        if held is not None:
            return (f"the hold on {symbol} can't be read from the database, and {held}: "
                    f"nothing is sent in {symbol}. Stop-losses at the broker stay in place"), True
    if hold is not None:
        why = hold_blocks(hold, purpose, quantity)
        if why is not None:
            return why, False
    try:
        doubts = [i for i in await store.in_doubt(account_id, symbol) if i.tag != exclude_tag]
    except Exception as exc:
        logger.error("Could not read %s's orders in doubt from the database: %s", symbol, exc)
        shown = journal_in_doubt(account_id, symbol, exclude_tag)
        return (None if shown is None else
                f"the database can't be read, and {shown}: nothing is sent in {symbol}. "
                f"Stop-losses at the broker stay in place"), True
    if doubts:
        return (f"order {doubts[0].tag} ({doubts[0].purpose}) in {symbol} is in doubt: FYERS "
                f"hasn't shown what became of it. Resolve it first"), False
    return None, False


async def new_orders_blocked(account_id, *, dashboard_switch: bool = True) -> str | None:
    """Why no new position may be opened in this account, if it may not.

    ALLOW_LIVE_TRADING in the server's .env overrides everything else; then the
    kill switch and the dashboard's live-trading switch must both allow it.
    ``dashboard_switch=False`` is the admin's one-share test order, and only that.
    """
    if not get_settings().allow_live_trading:
        return "ALLOW_LIVE_TRADING is off on the server"
    from backend.core.kill_switch import get_kill_switch_manager, refresh_switches
    from backend.services.trading_account import is_live_mode
    try:
        async with get_async_session() as session:
            await refresh_switches(session)
            if get_kill_switch_manager().is_account_stopped(str(account_id)):
                return "the KILL SWITCH is on"
            if dashboard_switch and not await is_live_mode(session):
                return "live trading is switched off"
    except Exception as exc:
        return f"no new position: the entry switches can't be read ({exc})"
    return None


async def send(
    client, account_id, payload: dict, purpose: str, *,
    tag: str | None = None, parent: str | None = None, request: dict | None = None,
    prepared: bool = False, check_room: bool = False, proven: int | None = None,
    test_order: bool = False,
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
        why = ("a test order is for one share only"
               if test_order and int(payload["qty"]) != 1
               else await _exposure(client, account_id, symbol))
        if why:
            await withdraw(tag)
            return await refuse(why)

    # Nothing is sent beside an order that is in doubt (an UNKNOWN one, or one
    # whose cancel FYERS never confirmed): it may be working, and may fill.
    why, from_journal = await symbol_in_doubt(
        account_id, symbol, tag, purpose, payload.get("qty"))
    if why is None and from_journal and purpose == ENTRY:
        why = "the database can't be read, and no new position is opened without it"
    if why is not None:
        await withdraw(tag)
        return await refuse(why)

    # A stop-loss (see send_stop): never more at FYERS than is held.
    if check_room:
        why = await stop_room(client, account_id, symbol, int(payload["side"]),
                              int(payload["qty"]))
        if why is not None:
            await withdraw(tag)
            logger.warning("%s NOT sent: %s", what, why)
            refused = await refuse(why)
            return OrderResponse(status=NO_ROOM, message=refused.message)

    # A stop-loss or close never takes more than our own fills bought.
    if purpose != ENTRY:
        ours = await owned(client, account_id, symbol)
        # A close proves ownership before it cancels the stop; a trade book that fails in
        # between must not leave the position with neither.
        ours = proven if ours is None else ours
        if ours is None or -int(payload["side"]) * ours < int(payload["qty"]):
            await withdraw(tag)
            refused = await refuse(
                "FYERS' trade book doesn't prove these shares are ours"
                if ours is None else f"only {ours} of these shares are ours")
            return (OrderResponse(status=NO_ROOM, message=refused.message)
                    if purpose == STOP_LOSS else refused)

    tag = tag or new_tag()
    _scope[tag] = (account_id, symbol)
    if not prepared:
        try:
            _ensure_journal()
            await store.record(tag, account_id, symbol, purpose,
                               {**payload, "orderTag": tag}, parent, request)
        except Exception as exc:
            await withdraw(tag)
            return await refuse(f"the database could not save it first ({exc}). Stop-losses "
                                f"at the broker stay in place")

    # The entry switches are read here, after the slow steps, so that one turned off
    # while the order was being prepared still stops it.
    if purpose == ENTRY:
        why = await new_orders_blocked(account_id, dashboard_switch=not test_order)
        if why:
            await withdraw(tag)
            return await refuse(why)

    if not prepared:
        try:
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
    gate = _gate_open()
    try:
        response = await client.place_order({**payload, "orderTag": tag})
    except Exception as exc:
        # Whatever went wrong, it may have left this machine.
        response = OrderResponse(message=str(exc), unknown=True)
    finally:
        _gate_close(gate)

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

    _journal_event(_CLEAR, tag)         # the answer is known, whatever it is
    if response.success:
        await note(tag, ACCEPTED, response.order_id)
    else:
        await note(tag, REJECTED, response.order_id, response.message)
    return response



async def send_stop(client, account_id, payload: dict, **kwargs) -> OrderResponse:
    """How every path places a stop-loss: `send`, refused (status NO_ROOM) unless FYERS'
    trade book and order book show room for it beside the stops already working. A guard
    test fails if other code sends a STOP_LOSS through `send` itself.

    The check and the send happen under the symbol's stop lock, which is kept until FYERS'
    order book shows the new stop (so the next caller counts it): two callers can't both pass
    the room check. If the stop does not show in time, it is alerted and the lock released."""
    symbol = payload["symbol"]
    try:
        async with stop_lock(account_id, symbol):
            resp = await send(client, account_id, payload, STOP_LOSS, check_room=True, **kwargs)
            if resp.success and resp.order_id:
                for attempt in range(_VISIBLE_POLLS):
                    if isinstance(order_by_id(client, resp.order_id), dict):
                        break
                    if attempt < _VISIBLE_POLLS - 1:
                        await asyncio.sleep(_VISIBLE_PAUSE)
                else:
                    await send_critical_alert(
                        f"stop-not-shown:{account_id}:{symbol}",
                        f"{symbol} (account {account_id}): the stop-loss {resp.order_id} was "
                        f"accepted but FYERS' order book does not show it yet. Check FYERS "
                        f"before another stop is placed.")
            return resp
    except StopLockBusy as exc:
        await withdraw(kwargs.get("tag"))
        await send_critical_alert(
            f"order-not-sent:{account_id}:{symbol}:{STOP_LOSS}",
            f"stop_loss order for {symbol} (account {account_id}) NOT sent: {exc}.")
        return OrderResponse(status=NO_ROOM, message=f"not sent: {exc}")


_VISIBLE_POLLS = 6
_VISIBLE_PAUSE = 0.5


# --- The other order calls: cancel, and moving a stop-loss ---------------------
#
# This module is the only code that calls FYERS' order endpoints (enforced by
# tests/test_order_path_guard.py). A cancel or a stop-loss change can't open a
# position, so ALLOW_LIVE_TRADING and the kill switch don't stop them: closes
# and protection need them. Each is journaled first, is tried exactly once,
# and is logged; nothing is sent if the journal can't be written.


def _journal_call(kind: str, order_id: str, *more: str) -> None:
    with _locked_journal() as (fd, path):
        _append(fd, path, _entry(kind, str(order_id), *more,
                                 datetime.now(timezone.utc).isoformat()))


async def cancel(client, account_id, order_id, why: str) -> OrderResponse:
    """Cancel one order at FYERS. One attempt; the caller checks what became
    of it (find), as a lost answer may still have cancelled it."""
    if not await _is_our_order(client, account_id, order_id):
        logger.error("Cancel of %s NOT sent: it is not one of our orders", order_id)
        return OrderResponse(order_id=str(order_id), status="not_sent",
                             message="not sent: it is not one of our orders")
    try:
        _journal_call(_CANCEL, order_id)
    except OSError as exc:
        logger.error("Cancel of %s NOT sent: the order journal can't be written (%s)",
                     order_id, exc)
        return OrderResponse(order_id=str(order_id), status="not_sent",
                             message=f"not sent: the order journal can't be written ({exc})")
    logger.warning("Cancelling order %s (account %s): %s", order_id, account_id, why)
    gate = _gate_open()
    try:
        return await client.cancel_order(str(order_id))
    except Exception as exc:
        return OrderResponse(order_id=str(order_id), status="unknown", message=str(exc),
                             unknown=True)
    finally:
        _gate_close(gate)


@dataclass(frozen=True)
class StopChange(OrderResponse):
    """modify_stop's answer. ``trigger``: the stop-loss's trigger at FYERS as
    far as is known now (FYERS showed it, or accepted it), else None."""
    trigger: float | None = None


def tighter(intent: Intent, a: float, b: float) -> bool:
    """Is trigger ``a`` more protective than ``b`` for this stop-loss? A sell
    stop (protecting a long) protects more the higher it is; a buy stop less."""
    return a > b if int((intent.payload or {}).get("side") or 0) < 0 else a < b


def _shown_trigger(client, order_id) -> float | str | None:
    """The trigger FYERS shows for this working order; ABSENT if FYERS shows it
    ended (not working: nothing to move); None if it can't be told."""
    try:
        book = client._fyers_model.orderbook()
        if not isinstance(book, dict) or book.get("s") != "ok":
            return None
        for o in book.get("orderBook") or []:
            if str(o.get("id")) != str(order_id):
                continue
            if o.get("status") not in ORDER_LIVE:
                return ABSENT
            price = float(o.get("stopPrice") or 0)
            return price if price > 0 else None
    except Exception as exc:
        logger.warning("Order book unreadable: %s", exc)
    return None


shown_trigger = _shown_trigger     # for the live test order: read-only


SL_MARKET, SL_LIMIT = 3, 4         # FYERS order types: stop (SL-M), stop-limit (SL-L)


@dataclass(frozen=True)
class StopRow:
    """A stop-loss order as FYERS' order book shows it. We send SL-M with no
    limit; FYERS may hold it as a stop-limit with a limit below the trigger."""
    id: str
    status: int | None
    type: int
    side: int
    quantity: int
    filled: int
    trigger: float
    limit: float

    @property
    def working(self) -> bool:
        return self.status in ORDER_LIVE and self.filled < self.quantity

    def describe(self) -> str:
        if self.type == SL_LIMIT:
            return f"stop-limit, limit ₹{self.limit:g}"
        return "SL-M" if self.type == SL_MARKET else f"type {self.type}"


def stop_row(client, order_id) -> StopRow | str:
    """This stop-loss's order-book row, ABSENT (FYERS doesn't list it) or
    UNREADABLE. Read only; a row with a missing field is UNREADABLE, never a guess."""
    try:
        book = client._fyers_model.orderbook()
        if not isinstance(book, dict) or book.get("s") != "ok":
            return UNREADABLE
        for o in book.get("orderBook") or []:
            if str(o.get("id")) == str(order_id):
                return _stop_row(o)
        return ABSENT
    except Exception as exc:
        logger.warning("Order book unreadable (stop-loss %s): %s", order_id, exc)
        return UNREADABLE


def _stop_row(o: dict) -> StopRow:
    return StopRow(
        id=str(o["id"]), status=o.get("status"), type=int(o["type"]), side=int(o["side"]),
        quantity=int(o["qty"]), filled=int(o.get("filledQty") or 0),
        trigger=float(o.get("stopPrice") or 0), limit=float(o.get("limitPrice") or 0))


def working_orders_in(client, symbol: str) -> int | None:
    """How many orders of any kind are working in this symbol at FYERS; None if the
    order book can't be read. Read only."""
    try:
        book = client._fyers_model.orderbook()
        if not isinstance(book, dict) or book.get("s") != "ok":
            return None
        rows = book.get("orderBook") or []
        return sum(1 for o in rows if o.get("symbol") == symbol
                   and o.get("status") in ORDER_LIVE
                   and int(o.get("filledQty") or 0) < int(o.get("qty") or 0))
    except Exception as exc:
        logger.warning("Order book unreadable (orders in %s): %s", symbol, exc)
        return None


def working_stops_in(client, symbol: str) -> list[StopRow] | None:
    """Every working stop order (SL-M or stop-limit) the order book shows in this symbol,
    ours or not; None if it can't be read. Read only."""
    try:
        book = client._fyers_model.orderbook()
        if not isinstance(book, dict) or book.get("s") != "ok":
            return None
        return [row for row in (_stop_row(o) for o in book.get("orderBook") or []
                                if o.get("symbol") == symbol and o.get("type") in (3, 4))
                if row.working]
    except Exception as exc:
        logger.warning("Order book unreadable (stops in %s): %s", symbol, exc)
        return None


def working_stop_book(client) -> list[tuple[StopRow, dict]] | None:
    """Every working stop order (SL-M or stop-limit) in FYERS' order book, any symbol, ours
    or not, with its raw row; None if the order book can't be read. Read only."""
    try:
        book = client._fyers_model.orderbook()
        if not isinstance(book, dict) or book.get("s") != "ok":
            return None
        out = []
        for o in book.get("orderBook") or []:
            if o.get("type") in (3, 4):
                row = _stop_row(o)
                if row.working:
                    out.append((row, o))
        return out
    except Exception as exc:
        logger.warning("Order book unreadable (working stops): %s", exc)
        return None


def traded_quantities(client, order_ids) -> dict[str, int] | None:
    """Shares FYERS' trade book shows filled under each of these order numbers; None if
    the trade book can't be read. Read only."""
    wanted = {str(i) for i in order_ids}
    try:
        trades = client._fyers_model.tradebook()
        if not isinstance(trades, dict) or trades.get("s") != "ok":
            return None
        found = {i: 0 for i in wanted}
        for t in trades.get("tradeBook") or []:
            number = str(t.get("orderNumber"))
            if number in wanted:
                found[number] += int(t.get("tradedQty") or 0)
        return found
    except Exception as exc:
        logger.warning("Trade book unreadable: %s", exc)
        return None


def traded_net_by_symbol(client) -> dict[str, int] | None:
    """What FYERS' trade book shows bought less sold today, per symbol (it updates before
    the positions do). A symbol with no trade is not in it. None if the trade book or the
    order book can't be read, or a trade can't be given its symbol and side. Read only."""
    try:
        trades = client._fyers_model.tradebook()
        book = client._fyers_model.orderbook()
        if not isinstance(trades, dict) or trades.get("s") != "ok" \
                or not isinstance(book, dict) or book.get("s") != "ok":
            return None
        by_id = {str(o.get("id")): o for o in book.get("orderBook") or []}
        net: dict[str, int] = {}
        for t in trades.get("tradeBook") or []:
            o = by_id.get(str(t.get("orderNumber")), {})
            symbol = t.get("symbol") or o.get("symbol")
            side = int(t.get("side") or o.get("side") or 0)
            if not symbol or side not in (1, -1):
                return None
            net[symbol] = net.get(symbol, 0) + side * int(t.get("tradedQty") or 0)
        return net
    except Exception as exc:
        logger.warning("Trade book unreadable (net by symbol): %s", exc)
        return None


def positions_net(client) -> dict[str, int] | None:
    """What FYERS' positions show held per symbol, the rows of different products for one
    symbol added up (the snapshot and the cross-check compare it with the trade book, which
    has no product); None if it can't be read. Nothing is ever sized from this: an order
    still takes its quantity from `order_recovery.broker_positions`. Read only."""
    try:
        resp = client._fyers_model.positions()
        if not isinstance(resp, dict) or resp.get("s") != "ok":
            return None
        net: dict[str, int] = {}
        for p in resp.get("netPositions") or []:
            if p.get("symbol"):
                net[p["symbol"]] = net.get(p["symbol"], 0) + int(p.get("netQty", p.get("qty", 0)))
        return net
    except Exception as exc:
        logger.warning("Broker positions unreadable (net): %s", exc)
        return None


# --- What is held ------------------------------------------------------------
#
# FYERS' positions can trail its trade book after a fill (or a partial exit), in either
# direction. So what is held is worked out from what is known exactly: what the account
# carried into the day (a snapshot, `ensure_snapshot`) plus today's net fills from the trade
# book. The positions row is only a cross-check (`cross_check`): when it disagrees in two
# sweep cycles in a row, a CRITICAL alert goes out and the smaller of the two is used.
BOOKS = "books"                 # the snapshot plus the trade book
POSITIONS = "positions"         # the trade book is down: the smaller of the positions row and
#                                 the last held that the books gave
NO_SNAPSHOT = "no-snapshot"     # no snapshot exists yet: the positions row, else the trade book
HELD_UNKNOWN = "held-unknown"   # (not the order status UNKNOWN)
DISAGREE_CYCLES = 2             # sweep cycles in a row the positions row must differ

_last_good: dict[tuple[str, str, str], int] = {}        # (account, day, symbol) -> held (books)
_disagree: dict[tuple[str, str, str], int] = {}         # ... -> cycles in a row it differed


def _day() -> str:
    return datetime.now(IST).date().isoformat()


def _smaller(a: int, b: int) -> int:
    """Of two signed quantities the one with less in it; 0 if they point opposite ways."""
    if a * b <= 0:
        return 0
    return a if abs(a) <= abs(b) else b


def judge_held(symbol: str, positions: dict[str, int] | None, traded: dict[str, int] | None,
               carried: dict[str, int] | None, *, last_good: int | None = None,
               disagree: bool = False) -> tuple[int | None, str]:
    """(signed shares held, which way it was told). Pure.

    With today's snapshot and the trade book: snapshot + today's net fills (BOOKS); if
    ``disagree`` (the positions row has differed for two cycles) the smaller of that and the
    row. Trade book down: the positions row, with the smaller of it and ``last_good`` if
    there is one (POSITIONS). No snapshot yet: the positions row, else the trade book
    (NO_SNAPSHOT). None: can't be told."""
    row = None if positions is None else positions.get(symbol)
    if carried is None:
        if row is not None:
            return row, NO_SNAPSHOT
        if traded is not None and symbol in traded:
            return traded[symbol], NO_SNAPSHOT
        if positions is not None and traded is not None:
            return 0, NO_SNAPSHOT
        return None, HELD_UNKNOWN
    if traded is not None:
        books = carried.get(symbol, 0) + traded.get(symbol, 0)
        if disagree and row is not None:
            return _smaller(books, row), BOOKS
        return books, BOOKS
    if row is None:
        return None, HELD_UNKNOWN
    return (row if last_good is None else _smaller(row, last_good)), POSITIONS


def held_judgement(account_id, symbol: str, positions, traded, carried
                   ) -> tuple[int | None, str]:
    """`judge_held` with this process's memory: the last held the books gave, and whether the
    positions row has differed for `DISAGREE_CYCLES` cycles in a row."""
    key = (str(account_id), _day(), symbol)
    held, basis = judge_held(symbol, positions, traded, carried,
                             last_good=_last_good.get(key),
                             disagree=_disagree.get(key, 0) >= DISAGREE_CYCLES)
    if basis == BOOKS:
        _last_good[key] = carried.get(symbol, 0) + traded.get(symbol, 0)
    return held, basis


async def cross_check(account_id, positions, traded, carried) -> None:
    """Once per sweep cycle: for each symbol, does FYERS' positions row say what the
    snapshot and the trade book say? Two cycles in a row it does not: CRITICAL alert, and
    from then on the smaller of the two is used (until they agree again). A missing row, an
    unreadable book or no snapshot says nothing."""
    if positions is None or traded is None or carried is None:
        return
    day = _day()
    for symbol in set(positions) | set(traded) | set(carried):
        key = (str(account_id), day, symbol)
        row = positions.get(symbol)
        if row is None:
            _disagree.pop(key, None)
            continue
        books = carried.get(symbol, 0) + traded.get(symbol, 0)
        if row == books:
            _disagree.pop(key, None)
            continue
        _disagree[key] = _disagree.get(key, 0) + 1
        if _disagree[key] == DISAGREE_CYCLES:
            await send_critical_alert(
                f"held-disagrees:{account_id}:{symbol}",
                f"{symbol} (account {account_id}): FYERS' positions show {row} but the "
                f"carried-in position ({carried.get(symbol, 0)}) and today's trades "
                f"({traded.get(symbol, 0)}) make {books}, two checks in a row. The smaller is "
                f"used for stop-losses until they agree. Check FYERS.")


async def carried_in(account_id) -> dict[str, int] | None:
    """What the account carried into today (IST): {symbol: signed net}, {} if it was flat.
    The database first, else the order journal; None if neither has today's snapshot."""
    day = _day()
    try:
        async with get_async_session() as s:
            row = (await s.execute(
                text("SELECT positions, taken_at FROM carried_in_snapshots "
                     "WHERE account_id = :a AND trade_date = :d"),
                {"a": str(account_id), "d": datetime.fromisoformat(day).date()})).first()
        if row is not None and _row_is_current(row[1]):
            raw = row[0]
            return {k: int(v) for k, v in (json.loads(raw) if isinstance(raw, str)
                                           else raw).items()}
    except Exception as exc:
        logger.warning("Carried-in snapshot not readable from the database: %s", exc)
    return journal_carried(account_id, day)


def _journal_begun() -> tuple[bool, datetime | None]:
    """(can the journal's start be told, when the journal in use began)."""
    try:
        contents = _journaled()
    except OSError:
        return False, None
    if contents.begun is None:
        # (no journal at all is told: it began never; a damaged one can't be told)
        return not contents.damaged, None
    return True, contents.begun


def _row_is_current(taken_at: datetime) -> bool:
    """A snapshot row in the database is this journal's own only if it was taken after the
    journal in use began (the journal has its line, or the line could not be written). A row
    from before it is not vouched for, and the journal's own CARRIED line (here or in
    today's archive) is looked for instead. A journal that can't be read leaves the
    database's word standing."""
    told, begun = _journal_begun()
    if not told:
        return True
    return begun is not None and taken_at >= begun


SNAPSHOT_FROM = time(9, 15)         # IST: when the monitor takes the day's snapshot
_late_pending: dict[str, tuple[str, dict[str, int]]] = {}   # account -> (day, a late attempt)


async def ensure_snapshot(client, account_id) -> bool:
    """Today's snapshot of what the account carried in exists (taken now if it did not).
    carried = FYERS' positions less today's net fills, per symbol, from one pass over both
    (at the open there are no fills, so it is the positions; after a restart in the day the
    fills are taken off). Both books must be readable, and a symbol with fills but no
    positions row (it can trail) waits. Written to the journal, then the database. False:
    no snapshot, and no new entry for the account until there is one."""
    account_id = str(account_id)
    if await carried_in(account_id) is not None:
        return True
    positions, traded = positions_net(client), traded_net_by_symbol(client)
    if positions is None or traded is None:
        logger.warning("Carried-in snapshot for account %s not taken: FYERS' %s can't be "
                       "read", account_id, "positions" if positions is None else "trade book")
        return False
    carried = {}
    for symbol in set(positions) | set(traded):
        fills = traded.get(symbol, 0)
        if symbol not in positions:
            if fills:
                logger.warning("Carried-in snapshot for account %s waits: %s has fills but "
                               "no positions row yet", account_id, symbol)
                return False
            continue
        if positions[symbol] - fills:
            carried[symbol] = positions[symbol] - fills
    late = bool(traded)
    day = _day()
    if late:
        # Trading has begun, and the positions can trail the trade book (low or high): a
        # wrong figure saved now would hold for the whole day. Two attempts, a cycle apart,
        # must compute the same carried-in before it is saved.
        if _late_pending.get(account_id) != (day, carried):
            _late_pending[account_id] = (day, dict(carried))
            logger.warning("Carried-in snapshot for account %s taken late: %s, saved when the "
                           "next attempt agrees", account_id, carried or "nothing carried")
            return False
    saved = True
    try:
        _journal_carried(account_id, day, late, carried)
    except OSError as exc:
        saved = False
        logger.error("Order journal: could not record the carried-in snapshot: %s", exc)
    try:
        # (A row from before the journal in use began is not current: replaced.)
        _, begun = _journal_begun()
        async with get_async_session() as s:
            await s.execute(
                text("INSERT INTO carried_in_snapshots (account_id, trade_date, positions, late) "
                     "VALUES (:a, :d, CAST(:p AS jsonb), :l) "
                     "ON CONFLICT (account_id, trade_date) DO UPDATE SET "
                     "positions = EXCLUDED.positions, late = EXCLUDED.late, taken_at = NOW() "
                     "WHERE carried_in_snapshots.taken_at < :begun"),
                {"a": account_id, "d": datetime.fromisoformat(day).date(),
                 "p": json.dumps(carried), "l": late,
                 "begun": begun or datetime.min.replace(tzinfo=timezone.utc)})
            await s.commit()
        saved = True
    except Exception as exc:
        logger.error("Carried-in snapshot not saved in the database: %s", exc)
    if not saved:
        return False
    if late:
        logger.warning("Account %s: today's carried-in snapshot was taken after trading had "
                       "begun, as FYERS' positions less today's fills (%s)",
                       account_id, carried or "nothing carried")
    return True


async def held_from_fyers(client, account_id, symbol: str) -> int | None:
    """Signed shares held (`judge_held`), read now. Read only."""
    carried = await carried_in(account_id)
    held, _ = held_judgement(account_id, symbol, positions_net(client),
                             traded_net_by_symbol(client), carried)
    return held


# send's and modify_stop's refusal of a stop-loss that FYERS does not show room for.
# Not a rejection by FYERS: nothing was sent.
NO_ROOM = "no_room"


# One stop-loss decision at a time per account and symbol: the room check, the send (or the
# change) and the wait for FYERS to show it. Without that, two callers can both see the same
# free room before either stop appears in the order book. A Postgres advisory lock covers
# several processes; this process's own lock covers the case that the database can't be
# reached. Taken after `_position_lock` where both are needed, never before it.
STOP_LOCK_WAIT_SECONDS = 15.0
_STOP_LOCK_SPACE = 61017            # the first key of the advisory lock's pair
_stop_locks: dict[tuple, asyncio.Lock] = {}
_stop_locks_held: contextvars.ContextVar[frozenset] = contextvars.ContextVar(
    "stop_locks_held", default=frozenset())


class StopLockBusy(Exception):
    """Another stop-loss decision for this symbol did not finish in time."""


@asynccontextmanager
async def _advisory_lock(key: tuple[str, str]):
    """A Postgres transaction-level advisory lock for the key, held while its session is
    open. The database not being reachable is logged and goes on without it."""
    from contextlib import AsyncExitStack
    stack = AsyncExitStack()
    locked = False
    try:
        session = await stack.enter_async_context(get_async_session())
        deadline = clock.monotonic() + STOP_LOCK_WAIT_SECONDS
        while not (await session.execute(
                text("SELECT pg_try_advisory_xact_lock(:space, hashtext(:key))"),
                {"space": _STOP_LOCK_SPACE, "key": "|".join(key)})).scalar():
            if clock.monotonic() >= deadline:
                await stack.aclose()
                raise StopLockBusy(f"another stop-loss change for {key[1]} did not finish "
                                   f"in {STOP_LOCK_WAIT_SECONDS:.0f}s")
            await asyncio.sleep(0.1)
        locked = True
    except StopLockBusy:
        raise
    except Exception as exc:
        logger.error("Stop-loss lock for %s: the database can't be reached (%s); using "
                     "this process's lock alone", key[1], exc)
        try:
            await stack.aclose()
        except Exception:
            pass
    try:
        yield
    finally:
        if locked:
            await stack.aclose()


@asynccontextmanager
async def stop_lock(account_id, symbol: str):
    """Hold the stop-loss lock for this account and symbol. Re-entrant for the task that
    already holds it (a replacement placed from inside a cancel)."""
    key = (str(account_id), symbol)
    if key in _stop_locks_held.get():
        yield
        return
    # (A lock belongs to one event loop; tests and restarts make new ones.)
    lock = _stop_locks.setdefault((id(asyncio.get_running_loop()), *key), asyncio.Lock())
    try:
        await asyncio.wait_for(lock.acquire(), STOP_LOCK_WAIT_SECONDS)
    except asyncio.TimeoutError:
        raise StopLockBusy(f"another stop-loss change for {symbol} did not finish in "
                           f"{STOP_LOCK_WAIT_SECONDS:.0f}s") from None
    try:
        async with _advisory_lock(key):
            token = _stop_locks_held.set(_stop_locks_held.get() | {key})
            try:
                yield
            finally:
                _stop_locks_held.reset(token)
    finally:
        lock.release()


async def stop_room(client, account_id, symbol: str, side: int, quantity: int) -> str | None:
    """Why ``quantity`` more shares of stop-loss on ``side`` may not be put at FYERS:
    with every working stop there on that side (ours or the user's) they must not exceed
    what is held (`judge_held`). None if they don't. ``quantity`` 0: the stops as they are
    (for a change)."""
    held = await held_from_fyers(client, account_id, symbol)
    if held is None:
        return ("what FYERS holds can't be read (its trade book and positions, with today's "
                "carried-in snapshot)")
    stops = working_stops_in(client, symbol)
    if stops is None:
        return "FYERS' order book can't be read, so its working stops can't be counted"
    existing = sum(r.quantity - r.filled for r in stops if r.side == side)
    room = max(-side * held, 0)         # a sell stop needs shares held long
    if existing + int(quantity) > room:
        return (f"working stop-losses would cover {existing + int(quantity)} "
                f"({existing} already at FYERS) but FYERS shows only {room} to protect")
    return None


async def wait_until_held(client, account_id, symbol: str, side: int, quantity: int,
                          polls: int = 6, pause: float = 0.5) -> None:
    """Give a market entry a moment to show in the trade book, before its stop-loss is
    checked against it. ``side``: the entry's (1 bought, -1 sold)."""
    for attempt in range(polls):
        held = await held_from_fyers(client, account_id, symbol)
        if held is not None and held * side >= quantity:
            return
        if attempt < polls - 1:
            await asyncio.sleep(pause)


def stop_protects(row: StopRow, trigger: float, quantity: int, side: int,
                  tolerance: float = 0.005) -> tuple[bool, str]:
    """Is this order a working stop-loss that does its job? Yes if FYERS shows SL-M, or
    a stop-limit with the same trigger and quantity whose limit is on the protective
    side (a sell: limit at or below the trigger; a buy: at or above). ``side`` is the
    stop order's own side (-1 sell, 1 buy). ``tolerance``: how far the trigger FYERS shows
    may be from ``trigger`` (tick rounding)."""
    if not row.working:
        return False, f"FYERS shows it not working (status {row.status}, filled {row.filled})"
    if row.side != side:
        return False, f"FYERS shows side {row.side}, not {side}"
    if row.quantity != quantity:
        return False, f"FYERS shows quantity {row.quantity}, not {quantity}"
    if abs(row.trigger - trigger) >= tolerance:
        return False, f"FYERS shows trigger {row.trigger:g}, not {trigger:g}"
    if row.type == SL_MARKET:
        return True, "SL-M"
    if row.type != SL_LIMIT:
        return False, f"FYERS shows order type {row.type}"
    if row.limit <= 0:
        return False, "FYERS shows a stop-limit with no limit price"
    protective = row.limit <= trigger if side < 0 else row.limit >= trigger
    if not protective:
        return False, (f"the stop-limit's limit {row.limit:g} is on the wrong side of "
                       f"its trigger {trigger:g}")
    return True, f"stop-limit, limit ₹{row.limit:g}"


def limit_breached(row: StopRow, price: float) -> bool:
    """Has the market gone through this unfilled stop-limit's LIMIT price (a sell
    stop: below it; a buy stop: above it)? An SL-M has no limit to go through."""
    if row.type != SL_LIMIT or row.limit <= 0:
        return False
    return price < row.limit if row.side < 0 else price > row.limit


def order_by_id(client, order_id, quantity: int | None = None) -> dict | str:
    """This order as FYERS shows it, ABSENT, or UNREADABLE: its order-book
    row; else, if the trade book has all of ``quantity`` filled under that
    order number, a filled row."""
    try:
        book = client._fyers_model.orderbook()
        if not isinstance(book, dict) or book.get("s") != "ok":
            return UNREADABLE
        for o in book.get("orderBook") or []:
            if str(o.get("id")) == str(order_id):
                return {"id": str(o.get("id")), "status": o.get("status"),
                        "filled": int(o.get("filledQty") or 0),
                        "price": float(o.get("tradedPrice") or 0),
                        "stop": float(o.get("stopPrice") or 0),
                        "message": str(o.get("message") or "")}
        if not quantity:
            return ABSENT
        trades = client._fyers_model.tradebook()
        if not isinstance(trades, dict) or trades.get("s") != "ok":
            return UNREADABLE
        fills = [t for t in trades.get("tradeBook") or []
                 if str(t.get("orderNumber")) == str(order_id)]
        filled = sum(int(t.get("tradedQty") or 0) for t in fills)
        if filled >= quantity:
            return {"id": str(order_id), "status": ORDER_FILLED, "filled": filled,
                    "price": float(fills[0].get("tradePrice") or 0), "stop": 0.0,
                    "message": "in the trade book"}
        return ABSENT
    except Exception as exc:
        logger.warning("Order book unreadable: %s", exc)
        return UNREADABLE


def has_ended(found) -> bool:
    """FYERS itself shows that order CANCELLED, REJECTED, EXPIRED or FILLED."""
    return isinstance(found, dict) and (
        found["status"] in ORDER_DEAD or found["status"] == ORDER_FILLED)


async def cancel_and_confirm(client, account_id, order_id, why: str, *,
                             quantity: int | None = None) -> dict | None:
    """Cancel an order, then wait for FYERS to show that it ended.

    Returns its row once FYERS POSITIVELY shows it cancelled, rejected,
    expired or filled ("filled": how much; a stop can fill while the cancel is
    in flight). Looks in the order book, and the trade book (for ``quantity``),
    for up to settings.order_cancel_confirm_seconds. None if FYERS doesn't
    show that: an acknowledged cancel, or an order missing from the books,
    proves nothing, and the order must be taken as possibly still working.
    Nothing may take its place then.
    """
    found = order_by_id(client, order_id, quantity)
    if has_ended(found):
        return found
    resp = await cancel(client, account_id, order_id, why)
    if not resp.success:
        logger.warning("Cancel of %s: %s", order_id, resp.message)
    wait = float(get_settings().order_cancel_confirm_seconds)
    started = clock.monotonic()
    while True:
        found = order_by_id(client, order_id, quantity)
        if has_ended(found):
            return found
        if clock.monotonic() - started >= wait:
            break
        await asyncio.sleep(_CANCEL_POLL_SECONDS)
    logger.error("Order %s: FYERS doesn't show it ended %.0fs after the cancel (%s)",
                 order_id, wait, found["status"] if isinstance(found, dict) else found)
    return None


async def modify_stop(client, account_id, order_id, stop_price: float) -> StopChange:
    """Tighten a working stop-loss's trigger. Never loosens it. One attempt.

    Only a stop-loss of ours that FYERS accepted: never a close, an entry, or
    an order in doubt. The new trigger must be more protective than every
    trigger it ever had or was sent: the one FYERS last confirmed, every one
    attempted (answered or not), and the one FYERS shows now. Each attempt is
    saved and journaled, with its price, before it is sent. If its answer is
    lost, the trigger is unknown: nothing more is sent until FYERS shows it.
    """
    def refuse(why: str, trigger: float | None = None) -> StopChange:
        logger.warning("Stop-loss %s not moved: %s", order_id, why)
        return StopChange(order_id=str(order_id), status="not_sent",
                          message=f"not sent: {why}", trigger=trigger)

    intent = await store.by_order_id(account_id, order_id)
    if intent is None or intent.purpose != STOP_LOSS or intent.status != ACCEPTED \
            or in_doubt(intent):
        return refuse("it isn't one of our stop-losses"
                      if intent is None or intent.purpose != STOP_LOSS
                      else "it is in doubt: FYERS hasn't shown what became of it"
                      if in_doubt(intent) else f"it is {intent.status}")
    stop_price = float(stop_price)
    shown = _shown_trigger(client, order_id)
    if shown == ABSENT:
        return refuse("FYERS shows it is no longer working")
    synced = None
    if intent.trigger_unknown:
        if shown is None:
            return refuse("an earlier change to it got no answer, and FYERS doesn't show "
                          "its trigger now")
        await store.trigger_known(intent.tag, shown)
        logger.warning("Stop-loss %s (%s): FYERS shows trigger %.2f after a lost answer",
                       order_id, intent.symbol, shown)
        synced = shown

    known = [p for p in (intent.trigger_price,
                         float((intent.payload or {}).get("stopPrice") or 0) or None,
                         intent.trigger_attempted, shown if isinstance(shown, float) else None)
             if p is not None]
    floor = known[0] if known else None
    for p in known[1:]:
        if tighter(intent, p, floor):
            floor = p
    if floor is None or not tighter(intent, stop_price, floor):
        return refuse(f"{stop_price:.2f} would not be tighter than {floor}", synced)

    try:
        # The room check and the change under the symbol's stop lock (see send_stop).
        async with stop_lock(account_id, intent.symbol):
            why = await stop_room(client, account_id, intent.symbol,
                                  int((intent.payload or {}).get("side") or 0), 0)
            if why is not None:
                await send_critical_alert(
                    f"stop-not-moved:{account_id}:{intent.symbol}",
                    f"{intent.symbol} (account {account_id}): its stop-loss {order_id} was NOT "
                    f"changed: {why}. Check FYERS.")
                return refuse(why, synced)

            try:
                await store.trigger_sending(intent.tag, stop_price)     # tighter than all before
                _journal_call(_MODIFY, order_id, f"{stop_price:.4f}")
            except Exception as exc:
                return refuse(f"it can't be recorded first ({exc})", synced)
            logger.info("Moving stop-loss %s (%s) to %.2f", order_id, intent.symbol, stop_price)
            gate = _gate_open()
            try:
                resp = await client.modify_order(
                    {"id": str(order_id), "type": 3, "stopPrice": stop_price})
            except Exception as exc:
                resp = OrderResponse(order_id=str(order_id), status="unknown", message=str(exc),
                                     unknown=True)
            finally:
                _gate_close(gate)
    except StopLockBusy as exc:
        return refuse(str(exc), synced)
    if is_unknown(resp):
        logger.error("Stop-loss %s (%s): no answer to the change to %.2f; nothing more is "
                     "sent until FYERS shows its trigger", order_id, intent.symbol, stop_price)
        return StopChange(order_id=resp.order_id, status=resp.status, message=resp.message,
                          unknown=True, trigger=synced)
    try:
        await store.trigger_known(intent.tag, stop_price if resp.success else None)
    except Exception as exc:
        logger.error("Stop-loss %s: FYERS' answer not saved (%s); it stays in doubt",
                     order_id, exc)
    return StopChange(order_id=resp.order_id, status=resp.status, message=resp.message,
                      success=resp.success, trigger=stop_price if resp.success else synced)


# Only these three open the gate to FYERS' order endpoints: their own code,
# so replacing them (as tests do, to count calls) doesn't move the gate.
_admit(send, cancel, modify_stop, builder=connect_sdk)
