"""REVIEW_13: symbol holds are in the order journal (HOLD / RELEASE), so that with the
database down a restarted process still refuses to send in a held symbol, and a journal
rotation carries every hold that is not released."""

from datetime import datetime, timedelta, timezone

import pytest

from backend.services import orders
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID
from tests.test_order_safety import alerts, world  # noqa: F401 (fixtures)

pytestmark = pytest.mark.database

SYMBOL = "NSE:HJ-EQ"
OTHER = "NSE:HK-EQ"


@pytest.fixture(autouse=True)
async def clean(monkeypatch):
    from sqlalchemy import text

    from backend.database import get_async_session
    monkeypatch.setattr(orders, "_hold_seen", {})

    async def wipe():
        async with get_async_session() as s:
            await s.execute(text("DELETE FROM symbol_holds"))
            await s.commit()
    await wipe()
    yield
    await wipe()
    from backend.database import close_engine
    await close_engine()


def journal_lines():
    return orders._journal_file().read_text().splitlines()


def kinds():
    return [line.split(" ")[0] for line in journal_lines()]


def doubt(symbol=SYMBOL):
    return orders.journal_in_doubt(ACCOUNT_ID, symbol)


def database_down(monkeypatch):
    async def down(*args, **kwargs):
        raise OSError("database down")
    monkeypatch.setattr(orders, "get_hold", down)
    monkeypatch.setattr(orders.store, "in_doubt", down)


class TestTheJournalRecordsHolds:
    async def test_a_hold_and_its_release_are_lines(self, world):
        await orders.set_hold(ACCOUNT_ID, SYMBOL, orders.NO_STOP, "x", held_quantity=5)
        await orders.set_hold(ACCOUNT_ID, SYMBOL, orders.NO_STOP, "x", held_quantity=4)
        assert kinds() == ["BEGIN", "HOLD"]         # the same state again adds nothing
        await orders.set_hold(ACCOUNT_ID, SYMBOL, orders.REVERSED, "y")
        await orders.release_hold(ACCOUNT_ID, SYMBOL)
        assert kinds() == ["BEGIN", "HOLD", "HOLD", "RELEASE"]
        hold = journal_lines()[1].split(" ")
        assert hold[1:4] == [ACCOUNT_ID, SYMBOL, "NO_STOP"]
        assert hold[-1] == orders._checksum(" ".join(hold[:-1]))        # checksummed

    async def test_it_is_written_before_the_database_row(self, world, monkeypatch):
        order = []
        real = orders._journal_hold
        monkeypatch.setattr(orders, "_journal_hold", lambda *a: (order.append("journal"),
                                                                 real(*a))[1])
        from sqlalchemy.ext.asyncio import AsyncSession
        real_execute = AsyncSession.execute

        async def execute(self, statement, *a, **k):
            if "INSERT INTO symbol_holds" in str(statement):
                order.append("database")
            return await real_execute(self, statement, *a, **k)
        monkeypatch.setattr(AsyncSession, "execute", execute)
        await orders.set_hold(ACCOUNT_ID, SYMBOL, orders.OVERSIZED, "x")
        assert order == ["journal", "database"]

    async def test_a_journal_that_cannot_be_written_does_not_lose_the_hold(
            self, world, monkeypatch):
        def broken(*a):
            raise OSError("disk full")
        monkeypatch.setattr(orders, "_journal_hold", broken)
        await orders.set_hold(ACCOUNT_ID, SYMBOL, orders.NO_STOP, "x", held_quantity=5)
        assert (await orders.get_hold(ACCOUNT_ID, SYMBOL)).state == orders.NO_STOP

    async def test_a_hold_line_that_cannot_be_written_is_alerted(self, world, monkeypatch):
        def broken(*a):
            raise OSError("disk full")
        monkeypatch.setattr(orders, "_journal_hold", broken)
        sent = []

        async def alert(key, message):
            sent.append(message)
        monkeypatch.setattr(orders, "send_critical_alert", alert)
        await orders.set_hold(ACCOUNT_ID, SYMBOL, orders.NO_STOP, "x", held_quantity=5)
        assert any("can't be written" in m for m in sent)

    async def test_the_fallback_sees_a_hold_until_its_release(self, world):
        await orders.set_hold(ACCOUNT_ID, SYMBOL, orders.NO_STOP, "x", held_quantity=5)
        assert "on hold (NO_STOP)" in doubt()
        assert doubt(OTHER) is None                  # another symbol
        assert orders.journal_in_doubt("someone-else", SYMBOL) is None
        await orders.release_hold(ACCOUNT_ID, SYMBOL)
        assert doubt() is None

    async def test_a_damaged_hold_line_is_not_read_as_a_release(self, world):
        await orders.set_hold(ACCOUNT_ID, SYMBOL, orders.NO_STOP, "x", held_quantity=5)
        path = orders._journal_file()
        with path.open("ab") as f:
            f.write(b"RELEASE " + ACCOUNT_ID.encode() + b" " + SYMBOL.encode() + b" 2026 bad\n")
        assert doubt() is not None


@pytest.mark.parametrize("state", [orders.OVERSIZED, orders.NO_STOP, orders.REVERSED])
class TestARestartWithTheDatabaseDown:
    async def test_the_close_path_touches_nothing(self, world, monkeypatch, state):
        """Its stop is not cancelled (it could not be replaced) and nothing is sent."""
        from backend.api.routes import paper_trading as pt
        from tests.test_stop_limit import only_position, opened
        broker, client = await opened(monkeypatch)
        await orders.set_hold(ACCOUNT_ID, SYMBOL, state, "x", held_quantity=5)
        monkeypatch.setattr(orders, "_hold_seen", {})
        database_down(monkeypatch)
        sent, stop = len(broker.sent), broker.stop()["status"]
        closed, _ = await pt.close_live_positions("TEST", account_id=ACCOUNT_ID, symbol=SYMBOL)
        assert closed == 0 and len(broker.sent) == sent and broker.stop()["status"] == stop
        assert (await only_position()).sl_order_id

    async def test_a_hold_is_known_from_the_journal(self, world, monkeypatch, state):
        await orders.set_hold(ACCOUNT_ID, SYMBOL, state, "x", held_quantity=5)
        monkeypatch.setattr(orders, "_hold_seen", {})
        database_down(monkeypatch)
        hold = await orders.known_hold(ACCOUNT_ID, SYMBOL)
        assert hold.state == state and hold.held_quantity is None
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)


    async def test_the_journalled_hold_blocks_closes_and_stops(self, world, monkeypatch, state):
        await orders.set_hold(ACCOUNT_ID, SYMBOL, state, "x", held_quantity=5)
        monkeypatch.setattr(orders, "_hold_seen", {})       # a fresh process knows nothing
        database_down(monkeypatch)
        for purpose in (orders.CLOSE, orders.STOP_LOSS, orders.ENTRY):
            why, from_journal = await orders.symbol_in_doubt(
                ACCOUNT_ID, SYMBOL, None, purpose, 5)
            assert why is not None and from_journal and "on hold" in why
        assert (await orders.symbol_in_doubt(ACCOUNT_ID, OTHER, None, orders.CLOSE, 5))[0] is None

    async def test_nothing_goes_to_the_broker(self, world, monkeypatch, state):
        await orders.set_hold(ACCOUNT_ID, SYMBOL, state, "x", held_quantity=5)
        broker = FakeBroker(price=100.0)
        client = client_for(broker)
        monkeypatch.setattr(orders, "_hold_seen", {})
        database_down(monkeypatch)
        order = {"symbol": SYMBOL, "qty": 5, "type": 3, "side": -1, "stopPrice": 98.0}
        for purpose in (orders.STOP_LOSS, orders.CLOSE):
            resp = await orders.send(client, ACCOUNT_ID, order, purpose)
            assert resp.status == "not_sent"
        assert broker.sent == []

    async def test_a_released_hold_does_not(self, world, monkeypatch, state):
        await orders.set_hold(ACCOUNT_ID, SYMBOL, state, "x", held_quantity=5)
        await orders.release_hold(ACCOUNT_ID, SYMBOL)
        monkeypatch.setattr(orders, "_hold_seen", {})
        database_down(monkeypatch)
        why, from_journal = await orders.symbol_in_doubt(
            ACCOUNT_ID, SYMBOL, None, orders.CLOSE, 5)
        assert why is None and from_journal


def yesterday_journal(*lines):
    at = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    path = orders._journal_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(orders._entry("BEGIN", at) + b"".join(
        orders._entry(*(f.replace("{at}", at) for f in line)) for line in lines))


class TestRotationCarriesHolds:
    async def test_an_active_hold_goes_into_the_new_journal(self, world):
        yesterday_journal(("HOLD", ACCOUNT_ID, SYMBOL, "NO_STOP", "{at}"),
                          ("HOLD", ACCOUNT_ID, OTHER, "REVERSED", "{at}"),
                          ("RELEASE", ACCOUNT_ID, OTHER, "{at}"))
        await orders.set_hold(ACCOUNT_ID, SYMBOL, orders.NO_STOP, "x", held_quantity=5)
        # (the journal above is the file now: set_hold appended nothing, the state was new
        # to the database but the journal line is the one written first, and kept)
        assert await orders.rotate_journal()
        begin = datetime.fromisoformat(journal_lines()[0].split(" ")[1])
        assert datetime.now(timezone.utc) - begin < timedelta(minutes=1)    # dated at rotation
        assert kinds()[0] == "BEGIN" and kinds().count("HOLD") == 1
        assert f" {SYMBOL} NO_STOP " in journal_lines()[1]
        assert "on hold (NO_STOP)" in doubt()               # the fallback, reading the new file
        assert doubt(OTHER) is None                         # a released one is not carried
        assert len(orders._archives()) == 1                 # and the old one is archived, kept

    async def test_a_release_after_the_rotation_ends_it(self, world):
        yesterday_journal(("HOLD", ACCOUNT_ID, SYMBOL, "NO_STOP", "{at}"))
        await orders.set_hold(ACCOUNT_ID, SYMBOL, orders.NO_STOP, "x", held_quantity=5)
        assert await orders.rotate_journal()
        await orders.release_hold(ACCOUNT_ID, SYMBOL)
        assert doubt() is None

    async def test_a_hold_only_the_database_knows_is_carried_too(self, world):
        """Its journal line was damaged: the database row still goes into the new journal."""
        yesterday_journal()
        with orders._journal_file().open("ab") as f:
            f.write(b"HOLD garbage\n")
        from sqlalchemy import text

        from backend.database import get_async_session
        async with get_async_session() as s:
            await s.execute(text(
                "INSERT INTO symbol_holds (account_id, symbol, state, why) "
                "VALUES (:a, :s, 'NO_STOP', 'x')"), {"a": ACCOUNT_ID, "s": SYMBOL})
            await s.commit()
        assert await orders.rotate_journal()
        # (the damaged archive makes the fallback refuse anyway; the new file has the hold)
        assert orders._unreleased_holds(orders._journaled().events) == {
            (ACCOUNT_ID, SYMBOL): "NO_STOP"}
