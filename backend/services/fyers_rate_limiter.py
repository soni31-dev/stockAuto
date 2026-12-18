"""Per-account FYERS API budget.

FYERS caps API traffic per user — the Standard plan answers with code -360
("You've reached the Standard plan limit of 50 requests/minute") once a
minute's budget is spent. A single paper/live scan used to fire 220+ history
calls in ~30s, so ~80% of the symbol universe silently returned no candles
and was dropped from every scan, and the same exhausted budget would also
starve a protective stop-loss order.

``RateLimitedFyersModel`` wraps the SDK's ``FyersModel`` so that every call
an account makes is counted in one sliding one-minute window:

* **Order calls never wait.** They are counted (so data calls back off) but
  pass straight through — a stop-loss or an emergency exit must not queue
  behind market-data reads. Data calls are held to ``data_limit`` per minute,
  which leaves the rest of the plan's budget as headroom for orders.
* **Never block the event loop.** Called from a worker thread (e.g. via
  ``asyncio.to_thread``) a data call sleeps until a slot frees up, and stops
  short of the full budget (``EVENT_LOOP_RESERVE_PER_MINUTE``) so bulk work
  can't starve the event loop. Called on the event-loop thread it does not
  sleep: if the budget is spent it returns a FYERS-shaped error dict
  immediately, which every caller already treats as a failed response.
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
import os
import threading
import time
from collections import deque
from contextlib import contextmanager
from typing import Any, Callable

logger = logging.getLogger(__name__)

# Data calls per rolling minute. The Standard plan allows 50 total; 40 keeps
# 10/min free for orders, cancels and auth checks. Raise it on FYERS Prime.
DEFAULT_DATA_CALLS_PER_MINUTE = int(os.getenv("FYERS_DATA_CALLS_PER_MINUTE", "40"))

# Of the data budget, this many calls/min are kept free of bulk work: calls
# that wait in worker threads (scan candle fetches, stock selection) stop at
# data_limit - reserve, so quick calls on the event loop (position checks,
# square-off quotes) still find a slot while a scan is running.
EVENT_LOOP_RESERVE_PER_MINUTE = 10

# Longest a worker thread waits for a data slot before giving up.
MAX_WAIT_SECONDS = 90.0

# Calls that must never be delayed by the data budget.
ORDER_METHODS = frozenset({
    "place_order", "place_basket_orders", "modify_order", "update_order",
    "modify_basket_orders", "cancel_order", "cancel_basket_orders",
    "exit_positions", "convert_position", "get_profile", "generate_token",
    # Reads, but safety-critical: a close order is only sent once these confirm
    # what is really open, so they must not be refused by the data budget.
    "orderbook", "tradebook", "positions",
})

RATE_LIMITED_RESPONSE_CODE = -429

_priority: contextvars.ContextVar[bool] = contextvars.ContextVar("fyers_priority", default=False)


@contextmanager
def priority_calls():
    """Never refuse these, like order calls.

    For the safety monitor: a price it was refused by our own budget would
    look like a price feed that is down, and positions would be closed.
    """
    token = _priority.set(True)
    try:
        yield
    finally:
        _priority.reset(token)


class SlidingWindowLimiter:
    """Thread-safe sliding one-minute window of call timestamps."""

    def __init__(self, data_limit: int, period: float = 60.0,
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):
        self.data_limit = data_limit
        self.period = period
        self._clock = clock
        self._sleep = sleep
        self._calls: deque[float] = deque()
        self._lock = threading.Lock()

    def _prune(self, now: float) -> None:
        while self._calls and now - self._calls[0] >= self.period:
            self._calls.popleft()

    def record(self) -> None:
        """Count a call that does not wait (orders)."""
        with self._lock:
            now = self._clock()
            self._prune(now)
            self._calls.append(now)

    def try_acquire(self, limit: int | None = None) -> float:
        """Take a data slot if fewer than ``limit`` (default data_limit) calls
        are in the window. Returns 0 on success, else seconds to wait."""
        limit = self.data_limit if limit is None else max(1, limit)
        with self._lock:
            now = self._clock()
            self._prune(now)
            if len(self._calls) < limit:
                self._calls.append(now)
                return 0.0
            # Wait until enough old calls age out to get back under the limit.
            idx = len(self._calls) - limit
            return max(0.01, self.period - (now - self._calls[idx]))

    def acquire(self, max_wait: float, limit: int | None = None) -> bool:
        """Block (in the calling thread) until a data slot is free, up to max_wait."""
        waited = 0.0
        while True:
            wait = self.try_acquire(limit)
            if wait == 0.0:
                return True
            if waited + wait > max_wait:
                return False
            self._sleep(wait)
            waited += wait


def _on_event_loop_thread() -> bool:
    try:
        asyncio.get_running_loop()
        return True
    except RuntimeError:
        return False


class RateLimitedFyersModel:
    """Transparent proxy over ``fyersModel.FyersModel`` that enforces the budget."""

    def __init__(self, model: Any, limiter: SlidingWindowLimiter):
        object.__setattr__(self, "_model", model)
        object.__setattr__(self, "_limiter", limiter)

    @property
    def wrapped(self) -> Any:
        return self._model

    def __getattr__(self, name: str) -> Any:
        attr = getattr(self._model, name)
        if not callable(attr) or name.startswith("_"):
            return attr

        return _LimitedMethod(name, attr, self._limiter)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(self._model, name, value)


class _LimitedMethod:
    """A budgeted SDK method. Attribute reads/writes go to the real method,
    so the wrapper is transparent (e.g. to mocks configured via
    ``client._fyers_model.cancel_order.return_value = ...``)."""

    def __init__(self, name: str, method: Callable[..., Any], limiter: SlidingWindowLimiter):
        object.__setattr__(self, "_name", name)
        object.__setattr__(self, "_method", method)
        object.__setattr__(self, "_limiter", limiter)

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        limiter = self._limiter
        if self._name in ORDER_METHODS or _priority.get():
            limiter.record()
            return self._method(*args, **kwargs)

        if _on_event_loop_thread():
            ok = limiter.try_acquire() == 0.0
        else:
            ok = limiter.acquire(
                MAX_WAIT_SECONDS,
                limit=limiter.data_limit - EVENT_LOOP_RESERVE_PER_MINUTE,
            )
        if not ok:
            logger.warning("FYERS %s skipped: local data budget (%d/min) exhausted",
                           self._name, limiter.data_limit)
            return {
                "s": "error",
                "code": RATE_LIMITED_RESPONSE_CODE,
                "message": "local FYERS data budget exhausted — call skipped",
            }
        return self._method(*args, **kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._method, name)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(self._method, name, value)


_limiters: dict[str, SlidingWindowLimiter] = {}
_limiters_lock = threading.Lock()


def get_limiter(key: str) -> SlidingWindowLimiter:
    """One shared limiter per FYERS app (one app per account/user here).

    Keyed by app rather than by FyersAuthManager instance so a reconnect,
    which builds a fresh manager, does not hand out a fresh budget.
    """
    with _limiters_lock:
        limiter = _limiters.get(key)
        if limiter is None:
            limiter = SlidingWindowLimiter(DEFAULT_DATA_CALLS_PER_MINUTE)
            _limiters[key] = limiter
        return limiter


def wrap_fyers_model(model: Any, limiter: SlidingWindowLimiter) -> Any:
    """Wrap a FyersModel (idempotent; None passes through)."""
    if model is None or isinstance(model, RateLimitedFyersModel):
        return model
    return RateLimitedFyersModel(model, limiter)
