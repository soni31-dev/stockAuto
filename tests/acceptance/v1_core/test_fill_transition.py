"""Decision 3. One fill transition must preserve the actual execution and the exit profile."""

from collections import Counter
from contextlib import contextmanager
from dataclasses import is_dataclass
import sys

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.api.routes import paper_trading as pt
from backend.database import get_async_session
from backend.models.paper_position import PaperPosition
from backend.models.position import Position
from backend.services.trading_account import save_settings
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID, SETTINGS, paper_rows, reset_db
from tests.test_order_safety import SYMBOL, enter, positions, recover

pytestmark = pytest.mark.database


async def test_position_uses_confirmed_fill_price(live_enabled):
    """A reference of 100 filled at 101 against a 98 stop risks 3 per share."""
    broker = FakeBroker(price=101)
    assert (await enter(client_for(broker))).success
    [fill] = broker.tradebook()["tradeBook"]
    [row] = await positions()
    assert fill["tradePrice"] == 101
    assert (row.entry_price, row.initial_sl_distance) == (101, 3)


async def test_post_fill_settings_failure_cannot_change_profile(open_pair, monkeypatch):
    """After execution a reread can fail. The already authorized 3R/off profile must survive."""
    execute = Session.execute
    failed = []

    def fail_after_buy(session, statement, *args, **kwargs):
        if not failed and "from trading_settings" in str(statement).lower():
            broker = pt._get_fyers_client()
            if broker and getattr(broker, "net", {}).get(SYMBOL):
                failed.append(True)
                raise ConnectionError("post-fill settings read")
        return execute(session, statement, *args, **kwargs)

    monkeypatch.setattr(Session, "execute", fail_after_buy)
    await open_pair(102, target_r=3, trailing_enabled=False, partial=True)
    [row] = await positions()
    assert (row.target_r, row.trailing_enabled, row.partial_exit_1r) == (3, False, True)


async def test_executor_preserves_saved_partial(live_enabled):
    """An app entry outside the scan must not inherit a request default of partial-off."""
    async with get_async_session() as db:
        await save_settings(db, ACCOUNT_ID, "LIVE", dict(SETTINGS, partial_exit_1r=True), "test")
    assert (await enter(client_for(FakeBroker()))).success
    [row] = await positions()
    assert row.partial_exit_1r


async def _delay_partial(broker, monkeypatch):
    """Lose the sell reply and hide just that fill until the next reconciliation."""
    broker.answers = ["lost_after"]
    book, trades = broker.orderbook, broker.tradebook
    visible = {o["id"] for o in broker.orders}

    def orders_before_sale(data=None):
        return {"s": "ok", "orderBook": [o for o in book()["orderBook"] if o["id"] in visible]}

    def trades_before_sale(data=None):
        return {"s": "ok", "tradeBook": [t for t in trades()["tradeBook"]
                                         if t["orderNumber"] in visible]}

    with monkeypatch.context() as patch:
        patch.setattr(broker, "orderbook", orders_before_sale)
        patch.setattr(broker, "tradebook", trades_before_sale)
        await pt._execute_paper_scan()
    assert broker.net[SYMBOL] == 50 and not broker.working_stops


async def test_recovered_partial_restores_breakeven(open_pair, monkeypatch):
    """A 1R sale confirmed later must book once and protect the same remainder as paper."""
    broker = await open_pair(102, partial=True, trailing_enabled=False)
    await _delay_partial(broker, monkeypatch)
    client = client_for(broker)
    await recover(client)
    await recover(client)
    [paper, *_] = await paper_rows()
    [live] = await positions()
    [stop] = broker.working_stops
    assert paper.quantity == live.quantity == live.partial_exit_qty == stop["qty"] == 50
    assert [o["qty"] for o in broker.of_type(2) if o["side"] == -1] == [50]
    assert paper.stop_loss == live.sl_price == stop["stopPrice"] == 100


@contextmanager
def _transitions():
    """Observe functions changing a full position into a protected, booked half.

    Accept an in-place update or a returned state. Ignore mere decisions, SQL saves
    and wrappers that receive a position already changed by their caller.
    """
    started, completed = set(), Counter()

    def fields(obj):
        # Reading attributes on a broker proxy can itself be an API call.
        if isinstance(obj, dict):
            return obj
        if isinstance(obj, (Position, PaperPosition)):
            return vars(obj)
        if is_dataclass(obj) and not isinstance(obj, type):
            # __init__ can be observed before the fields have been populated.
            return {key: getattr(obj, key, None) for key in
                    ("quantity", "stop", "stop_loss", "sl_price", "partial_exit_qty",
                     "earlier_exits", "partial_done", "exit_fills")}
        return {}

    def observe(frame, event, result):
        if event not in ("call", "return"):
            return
        if not frame.f_globals.get("__name__", "").startswith("backend."):
            return
        code = frame.f_code
        names = code.co_varnames[:code.co_argcount + code.co_kwonlyargcount]
        args = [frame.f_locals.get(n) for n in names]
        if event == "call":
            if any(fields(x).get("quantity") == 100 for x in args):
                started.add(frame)
        elif frame in started:
            started.remove(frame)
            for state in map(fields, [result, *args]):
                if (state.get("quantity") == 50
                        and any(state.get(k) == 100 for k in ("stop_loss", "sl_price", "stop"))
                        and any(state.get(k) for k in
                                ("partial_exit_qty", "earlier_exits", "partial_done", "exit_fills"))):
                    completed[code] += 1
                    break

    previous = sys.getprofile()
    try:
        sys.setprofile(observe)
        yield completed
    finally:
        sys.setprofile(previous)


async def test_one_transition_for_paper_live_and_recovery(open_pair, monkeypatch):
    """Require the same function object to perform all three partial-fill transitions."""
    await open_pair(102, partial=True, trailing_enabled=False)
    with _transitions() as immediate:
        await pt._execute_paper_scan()
    assert (await paper_rows())[0].quantity == (await positions())[0].quantity == 50
    await reset_db()
    async with get_async_session() as db:
        await db.execute(text("UPDATE system_config SET parameter_value='true' "
                              "WHERE parameter_name='live_trading_enabled'"))
        await db.commit()
    broker = await open_pair(102, partial=True, trailing_enabled=False)
    await _delay_partial(broker, monkeypatch)
    with _transitions() as late:
        await recover(client_for(broker))
    assert any(immediate[code] == 2 and late[code] == 1 for code in immediate), (
        "no common fill transition for immediate paper, immediate live and recovered live",
        immediate, late)
