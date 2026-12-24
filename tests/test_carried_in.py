"""What each live account carried into the day (REVIEW_17 round 2).

Held is the day's opening snapshot of FYERS' positions plus today's net fills from the trade
book; the positions row is only a cross-check. This file covers the snapshot: when it is
taken, what it contains (also when taken late), the entry that waits for it, where it is
kept (database and journal), and that its journal line does not damage the journal.
"""

import json
from datetime import datetime, time, timezone

import pytest
from sqlalchemy import text

from backend.database import close_engine, get_async_session
from backend.services import orders, stop_watchdog
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID, switch_live_on
from tests.test_order_safety import SYMBOL, alerts, world  # noqa: F401 (fixtures)

pytestmark = pytest.mark.database

OTHER = "NSE:OTHER-EQ"


@pytest.fixture(autouse=True)
async def clean(monkeypatch):
    monkeypatch.setattr(orders, "_last_good", {})
    monkeypatch.setattr(orders, "_disagree", {})
    monkeypatch.setattr(orders, "_late_pending", {})

    async def wipe():
        async with get_async_session() as s:
            await s.execute(text("DELETE FROM carried_in_snapshots"))
            await s.commit()
    await wipe()
    yield
    await wipe()
    await close_engine()


def bought(broker, symbol, quantity, side=1):
    broker._accept({"symbol": symbol, "qty": quantity, "type": 2, "side": side,
                    "stopPrice": 0})


async def rows():
    async with get_async_session() as s:
        return (await s.execute(text(
            "SELECT positions, late FROM carried_in_snapshots WHERE account_id = :a"),
            {"a": ACCOUNT_ID})).all()


class TestTheSnapshot:
    async def test_at_the_open_it_is_what_fyers_shows(self, world):
        broker = FakeBroker()
        broker.net = {SYMBOL: 10, OTHER: -5}
        assert await orders.carried_in(ACCOUNT_ID) is None
        assert await orders.ensure_snapshot(client_for(broker), ACCOUNT_ID)
        assert await orders.carried_in(ACCOUNT_ID) == {SYMBOL: 10, OTHER: -5}
        assert [r[1] for r in await rows()] == [False] and not world

    async def test_a_flat_account_has_a_snapshot_too(self, world):
        assert await orders.ensure_snapshot(client_for(FakeBroker()), ACCOUNT_ID)
        assert await orders.carried_in(ACCOUNT_ID) == {}            # taken, nothing carried

    async def test_it_is_taken_once(self, world):
        broker = FakeBroker()
        broker.net = {SYMBOL: 10}
        client = client_for(broker)
        assert await orders.ensure_snapshot(client, ACCOUNT_ID)
        broker.net = {SYMBOL: 3}                                    # whatever happens later
        assert await orders.ensure_snapshot(client, ACCOUNT_ID)
        assert await orders.carried_in(ACCOUNT_ID) == {SYMBOL: 10}

    async def test_taken_late_it_is_the_positions_less_todays_fills(self, world):
        """Restarted at 11:00: 6 carried in, 4 bought today. The positions show 10, and copying
        them would count today's 4 twice."""
        broker = FakeBroker()
        broker.net = {SYMBOL: 6}
        bought(broker, SYMBOL, 4)
        bought(broker, OTHER, 5)
        bought(broker, OTHER, 5, side=-1)                           # in and out today
        assert broker.net == {SYMBOL: 10, OTHER: 0}
        client = client_for(broker)
        assert not await orders.ensure_snapshot(client, ACCOUNT_ID)  # a first look only
        assert await orders.carried_in(ACCOUNT_ID) is None
        assert await orders.ensure_snapshot(client, ACCOUNT_ID)      # the second agrees
        assert await orders.carried_in(ACCOUNT_ID) == {SYMBOL: 6}
        assert [r[1] for r in await rows()] == [True]

    async def test_taken_late_a_row_that_trails_is_not_saved(self, world):
        """The positions row still lags the fill on the first look: the figure that comes of
        it (-10 carried in) is not saved, and the settled one is."""
        broker = FakeBroker()
        bought(broker, SYMBOL, 10)
        caught_up = broker.net[SYMBOL]
        broker.net[SYMBOL] = 0                                      # not shown yet
        client = client_for(broker)
        assert not await orders.ensure_snapshot(client, ACCOUNT_ID)  # computes -10
        broker.net[SYMBOL] = caught_up                              # now it shows
        assert not await orders.ensure_snapshot(client, ACCOUNT_ID)  # computes 0: differs
        assert await orders.carried_in(ACCOUNT_ID) is None
        assert await orders.ensure_snapshot(client, ACCOUNT_ID)      # agrees with itself
        assert await orders.carried_in(ACCOUNT_ID) == {}

    async def test_a_symbol_with_fills_but_no_row_yet_waits(self, world):
        broker = FakeBroker()
        bought(broker, SYMBOL, 4)
        row = broker.net.pop(SYMBOL)                                # the positions trail
        client = client_for(broker)
        assert not await orders.ensure_snapshot(client, ACCOUNT_ID)
        assert await orders.carried_in(ACCOUNT_ID) is None
        broker.net[SYMBOL] = row
        assert not await orders.ensure_snapshot(client, ACCOUNT_ID)     # (a late one: a look)
        assert await orders.ensure_snapshot(client, ACCOUNT_ID)
        assert await orders.carried_in(ACCOUNT_ID) == {}

    @pytest.mark.parametrize("down", ["positions", "trade book"])
    async def test_an_unreadable_book_takes_none(self, world, down):
        broker = FakeBroker()
        if down == "positions":
            broker.positions_up = False
        else:
            broker.tradebook = lambda data=None: {"s": "error"}
        assert not await orders.ensure_snapshot(client_for(broker), ACCOUNT_ID)
        assert await orders.carried_in(ACCOUNT_ID) is None

    async def test_rows_of_different_products_add_up(self, world):
        broker = FakeBroker()
        broker.positions = lambda: {"s": "ok", "netPositions": [
            {"symbol": SYMBOL, "netQty": 6, "productType": "CNC"},
            {"symbol": SYMBOL, "netQty": 4, "productType": "INTRADAY"}]}
        assert await orders.ensure_snapshot(client_for(broker), ACCOUNT_ID)
        assert await orders.carried_in(ACCOUNT_ID) == {SYMBOL: 10}


class TestNoNewEntryWithoutIt:
    async def test_the_scan_leaves_the_account_out_until_it_has_one(self, world):
        """No new entry for the account until the snapshot exists; the scan takes it when it
        can, and an account whose FYERS can't be read is left out with an alert."""
        from backend.api.routes import paper_trading as pt
        from backend.services.trading_account import save_settings
        from tests.market_sim import SETTINGS
        async with get_async_session() as s:
            await save_settings(s, ACCOUNT_ID, "LIVE", SETTINGS, "sim")
        broker = FakeBroker()
        client = client_for(broker)
        real = broker.tradebook
        broker.tradebook = lambda data=None: {"s": "error"}
        result = {"errors": []}
        assert await pt._load_books("LIVE", {ACCOUNT_ID: client}, result) == {}
        assert await orders.carried_in(ACCOUNT_ID) is None
        assert any("carried in" in a for a in world) and result["errors"]
        broker.tradebook = real                                    # FYERS can be read again
        assert list(await pt._load_books("LIVE", {ACCOUNT_ID: client}, result)) == [ACCOUNT_ID]
        assert await orders.carried_in(ACCOUNT_ID) == {}

    async def test_a_stop_for_an_open_position_does_not_wait_for_it(self, world):
        """No snapshot yet: the positions row says what is held, as before."""
        broker = FakeBroker()
        broker.net = {SYMBOL: 10}
        client = client_for(broker)
        assert await orders.held_from_fyers(client, ACCOUNT_ID, SYMBOL) == 10
        assert await orders.carried_in(ACCOUNT_ID) is None

    async def test_the_monitor_takes_it_from_the_open(self, world, monkeypatch):
        broker = FakeBroker()
        broker.net = {SYMBOL: 10}
        clients = {ACCOUNT_ID: client_for(broker)}
        monkeypatch.setattr(orders, "SNAPSHOT_FROM", time(23, 59, 59))
        await stop_watchdog.take_snapshots(clients)
        assert await orders.carried_in(ACCOUNT_ID) is None          # not yet 09:15
        monkeypatch.setattr(orders, "SNAPSHOT_FROM", time(0, 0))
        await stop_watchdog.take_snapshots(clients)
        assert await orders.carried_in(ACCOUNT_ID) == {SYMBOL: 10}

    async def test_the_monitor_retries_until_fyers_can_be_read(self, world, monkeypatch):
        """A flat account too (nothing for the loss monitor to look at)."""
        monkeypatch.setattr(orders, "SNAPSHOT_FROM", time(0, 0))
        broker = FakeBroker()
        clients = {ACCOUNT_ID: client_for(broker), "other": None}
        broker.positions_up = False
        await stop_watchdog.take_snapshots(clients)
        assert await orders.carried_in(ACCOUNT_ID) is None
        broker.positions_up = True
        await stop_watchdog.take_snapshots(clients)
        assert await orders.carried_in(ACCOUNT_ID) == {}

    async def test_the_loss_monitor_takes_it_before_judging_anything(
            self, world, monkeypatch):
        from backend.api.routes import paper_trading as pt
        from backend.services import loss_limit
        monkeypatch.setattr(orders, "SNAPSHOT_FROM", time(0, 0))
        broker = FakeBroker()
        broker.net = {SYMBOL: 10}
        monkeypatch.setattr(pt, "_get_all_fyers_clients",
                            lambda: {ACCOUNT_ID: client_for(broker)})
        await loss_limit.check_loss_limits()
        assert await orders.carried_in(ACCOUNT_ID) == {SYMBOL: 10}

    async def test_the_live_test_order_waits_for_it_too(self, world):
        from backend.services import live_test_order
        broker = FakeBroker()
        broker.tradebook = lambda data=None: {"s": "error"}
        await switch_live_on()
        with pytest.raises(live_test_order.TestOrderRefused, match="snapshot"):
            await live_test_order.run(client_for(broker), ACCOUNT_ID, SYMBOL, "admin")
        assert broker.sent == []


class TestWhereItIsKept:
    async def test_with_the_database_down_the_journal_has_it(self, world, monkeypatch):
        broker = FakeBroker()
        broker.net = {SYMBOL: 10}
        assert await orders.ensure_snapshot(client_for(broker), ACCOUNT_ID)

        def down():
            raise OSError("no database")
        monkeypatch.setattr(orders, "get_async_session", down)
        assert await orders.carried_in(ACCOUNT_ID) == {SYMBOL: 10}
        # ... and held is worked out from it, positions down or not
        broker.net[SYMBOL] = 7
        bought(broker, SYMBOL, 2, side=-1)
        assert await orders.held_from_fyers(client_for(broker), ACCOUNT_ID, SYMBOL) == 8

    async def test_another_days_snapshot_is_not_today_s(self, world):
        async with get_async_session() as s:
            await s.execute(text(
                "INSERT INTO carried_in_snapshots (account_id, trade_date, positions) "
                "VALUES (:a, '2020-01-01', '{}')"), {"a": ACCOUNT_ID})
            await s.commit()
        assert await orders.carried_in(ACCOUNT_ID) is None

    async def test_a_row_from_before_the_journal_in_use_began_is_not_current(self, world):
        """It is not this journal's (and the journal has no line for it): not trusted, and a
        new snapshot replaces it."""
        orders._ensure_journal()
        async with get_async_session() as s:
            await s.execute(text(
                "INSERT INTO carried_in_snapshots (account_id, trade_date, positions, taken_at) "
                "VALUES (:a, :d, CAST(:p AS jsonb), NOW() - INTERVAL '1 hour')"),
                {"a": ACCOUNT_ID, "d": datetime.fromisoformat(orders._day()).date(),
                 "p": json.dumps({SYMBOL: 99})})
            await s.commit()
        assert await orders.carried_in(ACCOUNT_ID) is None
        broker = FakeBroker()
        broker.net = {SYMBOL: 10}
        assert await orders.ensure_snapshot(client_for(broker), ACCOUNT_ID)
        assert await orders.carried_in(ACCOUNT_ID) == {SYMBOL: 10}

    async def test_the_journal_line_keeps_the_first_snapshot_of_the_day(self, world):
        day = orders._day()
        orders._journal_carried(str(ACCOUNT_ID), day, False, {SYMBOL: 10})
        orders._journal_carried(str(ACCOUNT_ID), day, True, {SYMBOL: 3})
        assert orders.journal_carried(ACCOUNT_ID, day) == {SYMBOL: 10}
        assert orders.journal_carried(ACCOUNT_ID, "2020-01-01") is None

    async def test_the_journal_line_does_not_damage_the_journal(self, world):
        """A journal with a snapshot in it still vouches that nothing is in doubt."""
        broker = FakeBroker()
        assert await orders.ensure_snapshot(client_for(broker), ACCOUNT_ID)
        assert any(line.startswith("CARRIED ") for line in
                   orders._journal_file().read_text().splitlines())
        assert orders.journal_in_doubt(ACCOUNT_ID, SYMBOL) is None

    async def test_a_damaged_carried_line_is_damage(self, world):
        with orders._locked_journal() as (fd, path):
            orders._append(fd, path, orders._entry(
                orders._CARRIED, str(ACCOUNT_ID), orders._day(), "0", "garbage",
                datetime.now(timezone.utc).isoformat()))
        assert "damaged" in orders.journal_in_doubt(ACCOUNT_ID, SYMBOL)
