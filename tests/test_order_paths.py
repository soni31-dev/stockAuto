"""The order paths that aren't orders.send: cancels and stop-loss moves, and
the trailing stop that uses them. See tests/ORDER_PATH_MAP.md.
"""

import pytest
from sqlalchemy import select

from backend.api.routes import paper_trading as pt
from backend.database import get_async_session
from backend.models.position import Position
from backend.services import orders
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID
from tests.test_order_safety import (  # noqa: F401  (fixtures)
    MARKET, alerts, close, enter, positions, world,
)

pytestmark = pytest.mark.usefixtures("holdings_are_ours")


class TestCancel:
    async def test_journaled_before_it_goes(self, alerts, order_store):
        broker = FakeBroker()
        broker._accept({**MARKET, "type": 3, "orderTag": "SAx"})
        seen = []
        real = broker.cancel_order

        def cancel(data):
            seen.append(b"CANCEL O1 " in orders._journal_file().read_bytes())
            return real(data)
        broker.cancel_order = cancel
        resp = await orders.cancel(client_for(broker), ACCOUNT_ID, "O1", "test")
        assert resp.success and seen == [True] and broker.orders[0]["status"] == 1
        assert not orders._journaled().damaged       # a CANCEL entry is a valid entry

    async def test_no_journal_no_cancel(self, alerts, order_store, monkeypatch):
        monkeypatch.setattr(orders, "_journal_call", lambda *a: (_ for _ in ()).throw(
            OSError("disk full")))
        broker = FakeBroker()
        broker._accept({**MARKET, "type": 3, "orderTag": "SAx"})
        resp = await orders.cancel(client_for(broker), ACCOUNT_ID, "O1", "test")
        assert not resp.success and broker.orders[0]["status"] == 6

    async def test_tried_once_and_a_lost_answer_is_unknown(self, alerts, order_store):
        calls = []

        class Client:
            async def cancel_order(self, order_id):
                calls.append(order_id)
                raise TimeoutError("read timed out")
        resp = await orders.cancel(Client(), ACCOUNT_ID, "O1", "test")
        assert calls == ["O1"] and resp.unknown and not resp.success

    async def test_not_stopped_by_the_kill_switch_or_the_master_switch(
            self, alerts, order_store, monkeypatch):
        """Cancelling is how closes protect: it must work when all else is off."""
        from backend.core.config import get_settings
        from backend.core.kill_switch import get_kill_switch_manager
        monkeypatch.setattr(get_settings(), "allow_live_trading", False)
        get_kill_switch_manager().stop_all()
        broker = FakeBroker()
        broker._accept({**MARKET, "type": 3, "orderTag": "SAx"})
        assert (await orders.cancel(client_for(broker), ACCOUNT_ID, "O1", "t")).success


@pytest.mark.database
class TestTrailingStop:
    async def _open(self):
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)                     # long 10 at 100, stop 98
        return broker, client

    async def _trail(self, client, low=99.0, high=101.0):
        async with get_async_session() as s:
            [p] = (await s.execute(select(Position))).scalars().all()
            moved = await pt._trail_live_stop(client, p, [0, 100, high, low, 100, 0])
            await s.commit()
        return moved

    async def test_moves_the_accepted_stop_and_then_records_it(self, world):
        broker, client = await self._open()
        assert await self._trail(client, low=99.0)
        [stop] = broker.working_stops
        assert stop["stopPrice"] == 99.0
        [p] = await positions()
        assert float(p.sl_price) == 99.0
        assert b"MODIFY " + stop["id"].encode() in orders._journal_file().read_bytes()

    async def test_never_lowered(self, world):
        broker, client = await self._open()
        assert not await self._trail(client, low=97.0)
        assert broker.modified == []

    async def test_refused_by_fyers_records_nothing(self, world):
        broker, client = await self._open()
        broker.update_order = lambda data: {"s": "error", "message": "RMS"}
        assert not await self._trail(client, low=99.0)
        [p] = await positions()
        assert float(p.sl_price) == 98.0

    async def test_tried_once_when_the_answer_is_lost(self, world):
        broker, client = await self._open()
        calls = []

        def lost(data):
            calls.append(data)
            raise TimeoutError("read timed out")
        broker.update_order = lost
        assert not await self._trail(client, low=99.0)
        assert len(calls) == 1
        [p] = await positions()
        assert float(p.sl_price) == 98.0

    async def test_lost_modify_answer_cannot_be_retried_at_a_weaker_price(self, world):
        broker, client = await self._open()
        calls = []
        apply = broker.update_order

        def accepted_then_lost(data):
            calls.append(data["stopPrice"])
            result = apply(data)             # FYERS applied 99; its answer was lost
            if len(calls) == 1:
                raise TimeoutError("read timed out")
            return result

        broker.update_order = accepted_then_lost
        first = await self._trail(client, low=99.0)
        # The database still says 98, so a later candle proposes 98.50. If the
        # first modification took effect, that would loosen the live stop at 99.
        second = await self._trail(client, low=98.5)
        [stop] = broker.working_stops
        assert (first, second, calls, stop["stopPrice"]) == (False, False, [99.0], 99.0)

    async def test_never_turns_a_working_close_into_a_stop(self, world):
        """sl_order_id can be a close FYERS hasn't finished (the standing exit)."""
        broker, client = await self._open()
        broker.pending_market = True
        assert await close(client) is False      # the close is pending: standing exit
        [p] = await positions()
        assert p.sl_order_id == broker.of_type(2)[-1]["id"]
        assert not await self._trail(client, low=99.0)
        assert broker.modified == [] and broker.of_type(2)[-1]["type"] == 2

    async def test_never_moves_a_stop_in_doubt(self, world):
        broker, client = await self._open()
        [stop] = broker.working_stops
        async with get_async_session() as s:
            from sqlalchemy import text
            await s.execute(text("UPDATE order_intents SET status = 'UNKNOWN' "
                                 "WHERE purpose = 'STOP_LOSS'"))
            await s.commit()
        assert not await self._trail(client, low=99.0)
        assert broker.modified == []

    async def test_the_scan_trails_through_it(self):
        """The live scan's trailing step calls the guarded helper, nothing else."""
        import inspect
        source = inspect.getsource(pt._execute_paper_scan)
        assert "await _trail_live_stop(" in source
        assert "modify_order" not in source and "modify_stop" not in source


def test_map_is_current():
    """ORDER_PATH_MAP.md names every function that sends, cancels or modifies."""
    from pathlib import Path
    text = (Path(__file__).parent / "ORDER_PATH_MAP.md").read_text()
    for name in ("orders.send", "orders.cancel", "orders.modify_stop", "_close_live",
                 "_replace_protective_sl", "execute_live_trade", "protect_entry",
                 "_emergency_exit", "live_test_order", "_trail_live_stop",
                 "_cancel_leftover_stop", "_finish_partial_exit", "settle_exit"):
        assert name in text, name
