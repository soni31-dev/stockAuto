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
        assert kinds() == ["BEGIN", "HOLD", "HOLD", "RELEASE_PENDING", "RELEASE_CONFIRMED"]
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


class TestAReleaseIsTwoLines:
    """RELEASE_PENDING, then the database row, then RELEASE_CONFIRMED. A HOLD with only a
    PENDING after it is still held."""

    async def held(self, state=orders.NO_STOP):
        await orders.set_hold(ACCOUNT_ID, SYMBOL, state, "x", held_quantity=5)

    async def test_pending_is_written_before_the_database_row_goes(self, world, monkeypatch):
        await self.held()
        order = []
        from sqlalchemy.ext.asyncio import AsyncSession
        real_execute = AsyncSession.execute

        async def execute(self, statement, *a, **k):
            if "DELETE FROM symbol_holds" in str(statement):
                order.append(("database", kinds()[-1]))
            return await real_execute(self, statement, *a, **k)
        monkeypatch.setattr(AsyncSession, "execute", execute)
        await orders.release_hold(ACCOUNT_ID, SYMBOL)
        assert order == [("database", "RELEASE_PENDING")]
        assert kinds()[-2:] == ["RELEASE_PENDING", "RELEASE_CONFIRMED"]
        assert orders.journal_hold_state(ACCOUNT_ID, SYMBOL) is None
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is None
        for line in journal_lines()[-2:]:
            fields = line.split(" ")
            assert fields[-1] == orders._checksum(" ".join(fields[:-1]))

    async def test_a_failure_of_the_database_step_keeps_the_hold_everywhere(
            self, world, monkeypatch):
        await self.held()
        sent = []

        async def alert(key, message):
            sent.append(message)
        monkeypatch.setattr(orders, "send_critical_alert", alert)
        from sqlalchemy.ext.asyncio import AsyncSession
        real_execute = AsyncSession.execute
        fail = [True]

        async def execute(self, statement, *a, **k):
            if fail[0] and "DELETE FROM symbol_holds" in str(statement):
                raise OSError("connection lost")
            return await real_execute(self, statement, *a, **k)
        monkeypatch.setattr(AsyncSession, "execute", execute)
        with pytest.raises(orders.HoldReleaseFailed):
            await orders.release_hold(ACCOUNT_ID, SYMBOL)
        fail[0] = False
        assert kinds()[-1] == "RELEASE_PENDING"                 # and no CONFIRMED
        assert any("FAILED at the database" in m for m in sent)
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is not None
        # a fresh process, the database still down: the journal says held
        monkeypatch.setattr(orders, "_hold_seen", {})
        database_down(monkeypatch)
        assert orders.journal_hold_state(ACCOUNT_ID, SYMBOL) == orders.NO_STOP
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        for purpose in (orders.CLOSE, orders.STOP_LOSS, orders.ENTRY):
            why, from_journal = await orders.symbol_in_doubt(
                ACCOUNT_ID, SYMBOL, None, purpose, 5)
            assert why is not None and from_journal and "on hold" in why

    async def test_a_crash_between_the_commit_and_confirmed(self, world, monkeypatch):
        """The row is gone, the journal says PENDING: held while the database can't be read,
        and the next startup writes CONFIRMED."""
        await self.held()
        real = orders._journal_hold

        def crash(account, symbol, state):
            if state is None:
                raise OSError("killed")
            return real(account, symbol, state)
        monkeypatch.setattr(orders, "_journal_hold", crash)
        await orders.release_hold(ACCOUNT_ID, SYMBOL)           # alerts, does not raise
        monkeypatch.setattr(orders, "_journal_hold", real)
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is None
        assert kinds()[-1] == "RELEASE_PENDING"
        monkeypatch.setattr(orders, "_hold_seen", {})
        real_get = orders.get_hold
        database_down(monkeypatch)
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)      # only PENDING: still held
        monkeypatch.setattr(orders, "get_hold", real_get)
        await orders.reconcile_pending_releases()               # the database is up again
        assert kinds()[-1] == "RELEASE_CONFIRMED"
        assert orders.journal_hold_state(ACCOUNT_ID, SYMBOL) is None
        monkeypatch.setattr(orders, "_hold_seen", {})
        database_down(monkeypatch)
        assert not await orders.is_blocked(ACCOUNT_ID, SYMBOL)

    async def test_a_pending_whose_row_is_still_there_stays_held(self, world, monkeypatch):
        await self.held()
        orders._journal_release_pending(ACCOUNT_ID, SYMBOL)
        await orders.reconcile_pending_releases()
        assert kinds()[-1] == "RELEASE_PENDING"
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is not None
        assert orders.journal_hold_state(ACCOUNT_ID, SYMBOL) == orders.NO_STOP

    async def test_reconcile_waits_while_the_database_is_down(self, world, monkeypatch):
        await self.held()
        orders._journal_release_pending(ACCOUNT_ID, SYMBOL)
        database_down(monkeypatch)
        await orders.reconcile_pending_releases()
        assert kinds()[-1] == "RELEASE_PENDING"

    async def test_the_sweep_reconciles_and_does_not_import_a_pending_hold_again(
            self, world, monkeypatch):
        from backend.services import stop_watchdog
        await self.held()
        real = orders._journal_hold
        monkeypatch.setattr(orders, "_journal_hold", lambda *a: (_ for _ in ()).throw(
            OSError("killed")) if a[2] is None else real(*a))
        await orders.release_hold(ACCOUNT_ID, SYMBOL)
        monkeypatch.setattr(orders, "_journal_hold", real)
        await stop_watchdog.sweep_holds({})
        assert kinds()[-1] == "RELEASE_CONFIRMED"
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is None

    async def test_rotation_carries_a_pending_without_a_confirmed(self, world):
        yesterday_journal(("HOLD", ACCOUNT_ID, SYMBOL, "NO_STOP", "{at}"),
                          ("RELEASE_PENDING", ACCOUNT_ID, SYMBOL, "{at}"),
                          ("HOLD", ACCOUNT_ID, OTHER, "REVERSED", "{at}"),
                          ("RELEASE_PENDING", ACCOUNT_ID, OTHER, "{at}"),
                          ("RELEASE_CONFIRMED", ACCOUNT_ID, OTHER, "{at}"))
        assert await orders.rotate_journal()
        assert kinds() == ["BEGIN", "HOLD", "RELEASE_PENDING"]
        assert f" {SYMBOL} NO_STOP " in journal_lines()[1]
        assert orders.journal_pending_releases() == {(ACCOUNT_ID, SYMBOL)}
        assert orders.journal_hold_state(ACCOUNT_ID, SYMBOL) == orders.NO_STOP
        assert orders.journal_hold_state(ACCOUNT_ID, OTHER) is None

    async def test_a_new_hold_after_a_pending_is_not_pending(self, world):
        yesterday_journal(("HOLD", ACCOUNT_ID, SYMBOL, "NO_STOP", "{at}"),
                          ("RELEASE_PENDING", ACCOUNT_ID, SYMBOL, "{at}"),
                          ("HOLD", ACCOUNT_ID, SYMBOL, "REVERSED", "{at}"))
        assert orders.journal_pending_releases() == set()
        assert orders.journal_hold_state(ACCOUNT_ID, SYMBOL) == "REVERSED"


class TestAPendingReleaseIsHeldWithTheDatabaseUp:
    """REVIEW_15: the row is gone and only RELEASE_PENDING follows the HOLD (the CONFIRMED
    write failed): still held at every gate, until the sweep writes CONFIRMED."""

    async def pending_only(self, monkeypatch):
        await orders.set_hold(ACCOUNT_ID, SYMBOL, orders.NO_STOP, "x", held_quantity=5)
        real = orders._journal_hold
        monkeypatch.setattr(orders, "_journal_hold", lambda *a: (_ for _ in ()).throw(
            OSError("disk full")) if a[2] is None else real(*a))
        await orders.release_hold(ACCOUNT_ID, SYMBOL)          # alerts; does not raise
        monkeypatch.setattr(orders, "_journal_hold", real)
        monkeypatch.setattr(orders, "_hold_seen", {})
        assert await orders.get_hold(ACCOUNT_ID, SYMBOL) is None      # the row is gone
        assert kinds()[-1] == "RELEASE_PENDING"

    async def test_every_gate_holds_until_the_sweep_confirms(self, world, monkeypatch):
        from backend.services import stop_watchdog
        await self.pending_only(monkeypatch)
        hold = await orders.known_hold(ACCOUNT_ID, SYMBOL)
        assert hold is not None and hold.state == orders.NO_STOP
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        for purpose in (orders.CLOSE, orders.STOP_LOSS, orders.ENTRY):
            why, _ = await orders.symbol_in_doubt(ACCOUNT_ID, SYMBOL, None, purpose, 5)
            assert why is not None and "on hold" in why
        broker = FakeBroker(price=100.0)
        order = {"symbol": SYMBOL, "qty": 5, "type": 3, "side": -1, "stopPrice": 98.0}
        for purpose in (orders.STOP_LOSS, orders.CLOSE):
            assert (await orders.send(client_for(broker), ACCOUNT_ID, order,
                                      purpose)).status == "not_sent"
        assert broker.sent == []
        await stop_watchdog.sweep_holds({})                     # the row is gone: CONFIRMED
        assert kinds()[-1] == "RELEASE_CONFIRMED"
        assert await orders.known_hold(ACCOUNT_ID, SYMBOL) is None
        assert not await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        assert (await orders.symbol_in_doubt(ACCOUNT_ID, SYMBOL, None, orders.CLOSE, 5))[0] is None

    async def test_a_pending_for_another_symbol_blocks_nothing_else(self, world, monkeypatch):
        await self.pending_only(monkeypatch)
        assert await orders.known_hold(ACCOUNT_ID, OTHER) is None
        assert not await orders.is_blocked(ACCOUNT_ID, OTHER)
