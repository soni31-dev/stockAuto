"""When the database can't be read, "is anything in doubt?" falls back on the
journal, and on nothing else (REVIEW_9 decision).

  * the journal POSITIVELY shows no order in doubt for that account + symbol:
    a stop-loss or close may go, as before;
  * it shows one, or can't be read, or is damaged where a symbol's entry could
    hide: NOTHING is sent (CRITICAL alert; stops at the broker stay);
  * a new ENTRY is never sent while the database is down.
"""

from datetime import datetime, timedelta, timezone

import pytest

from backend.services import orders
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID
from tests.test_order_safety import (  # noqa: F401  (fixtures)
    MARKET, SYMBOL, DatabaseDown, alerts, close, enter, positions, protected_once, world,
)
from tests.test_review9_live import unconfirmed_cancel

pytestmark = [pytest.mark.database, pytest.mark.usefixtures("long_shares_are_held")]

STOP = {"symbol": SYMBOL, "qty": 10, "type": 3, "side": -1, "stopPrice": 98.0,
        "productType": "INTRADAY"}
NOW = datetime.now(timezone.utc).isoformat()
OTHER = "11111111-1111-4111-8111-999999999999"


async def ready_close(client):
    [p] = [p for p in await positions() if p.status == "OPEN"]
    payload = {**MARKET, "side": -1}
    tag = await orders.prepare(ACCOUNT_ID, payload, orders.CLOSE, position_id=p.id)
    return payload, tag


async def refused(world, broker, response, before):
    assert response.status == "not_sent" and len(broker.sent) == before
    assert any("NOT sent" in m for m in world)       # the CRITICAL alert
    assert len(broker.working_stops) <= 1            # nothing was cancelled


class TestDatabaseDownJournalDecides:
    async def test_clean_journal_close_goes_out(self, world, monkeypatch):
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        payload, tag = await ready_close(client)
        DatabaseDown(monkeypatch)
        before = len(broker.sent)
        resp = await orders.send(client, ACCOUNT_ID, payload, orders.CLOSE, tag=tag,
                                 prepared=True)
        assert resp.success and len(broker.sent) == before + 1
        assert broker.sent[-1]["type"] == 2

    async def test_clean_journal_stop_goes_out(self, world, monkeypatch):
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        tag = await orders.prepare(ACCOUNT_ID, STOP, orders.STOP_LOSS)
        DatabaseDown(monkeypatch)
        before = len(broker.sent)
        resp = await orders.send(client, ACCOUNT_ID, STOP, orders.STOP_LOSS, tag=tag,
                                 prepared=True)
        assert resp.success and len(broker.sent) == before + 1

    async def test_journal_shows_a_close_in_doubt_sends_nothing(self, world, monkeypatch):
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        broker.answers = ["lost_before"]
        assert await close(client) is False          # the close's answer was lost
        broker.answers = []
        tag = await orders.prepare(ACCOUNT_ID, STOP, orders.STOP_LOSS)
        DatabaseDown(monkeypatch)
        before = len(broker.sent)
        resp = await orders.send(client, ACCOUNT_ID, STOP, orders.STOP_LOSS, tag=tag,
                                 prepared=True)
        await refused(world, broker, resp, before)
        assert "journal shows order" in resp.message

    async def test_journal_shows_an_unconfirmed_cancel_sends_nothing(
            self, world, monkeypatch):
        broker, client, stop, _intent = await unconfirmed_cancel()
        tag = await orders.prepare(ACCOUNT_ID, STOP, orders.STOP_LOSS)
        DatabaseDown(monkeypatch)
        before = len(broker.sent)
        resp = await orders.send(client, ACCOUNT_ID, STOP, orders.STOP_LOSS, tag=tag,
                                 prepared=True)
        await refused(world, broker, resp, before)
        assert [o["id"] for o in broker.working_stops] == [stop["id"]]    # still there

    async def test_unreadable_journal_sends_nothing(self, world, monkeypatch):
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        payload, tag = await ready_close(client)
        DatabaseDown(monkeypatch)

        def denied():
            raise PermissionError("denied")
        monkeypatch.setattr(orders, "_journaled", denied)
        before = len(broker.sent)
        resp = await orders.send(client, ACCOUNT_ID, payload, orders.CLOSE, tag=tag,
                                 prepared=True)
        await refused(world, broker, resp, before)
        assert "journal can't be read" in resp.message

    async def test_missing_journal_sends_nothing(self, world, monkeypatch):
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        payload, tag = await ready_close(client)
        DatabaseDown(monkeypatch)
        orders._journal_file().unlink()
        before = len(broker.sent)
        resp = await orders.send(client, ACCOUNT_ID, payload, orders.CLOSE, tag=tag,
                                 prepared=True)
        await refused(world, broker, resp, before)

    @pytest.mark.parametrize("garbage_at", ["before", "last"])
    async def test_damaged_journal_sends_nothing(self, world, monkeypatch, garbage_at):
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        payload, tag = await ready_close(client)
        path = orders._journal_file()
        lines = path.read_bytes().splitlines(keepends=True)
        if garbage_at == "before":       # inside the entry's own lines
            lines.insert(len(lines) - 1, b"SEND torn-by-a-crash\n")
            path.write_bytes(b"".join(lines))
        else:
            path.write_bytes(path.read_bytes() + b"SEND SAtorn")
        DatabaseDown(monkeypatch)
        before = len(broker.sent)
        resp = await orders.send(client, ACCOUNT_ID, payload, orders.CLOSE, tag=tag,
                                 prepared=True)
        await refused(world, broker, resp, before)
        assert "damaged" in resp.message

    async def test_no_new_entry_while_the_database_is_down(self, world, monkeypatch):
        broker = FakeBroker()
        client = client_for(broker)
        payload = {**MARKET, "side": 1}
        tag = await orders.prepare(ACCOUNT_ID, payload, orders.ENTRY)
        DatabaseDown(monkeypatch)
        resp = await orders.send(client, ACCOUNT_ID, payload, orders.ENTRY, tag=tag,
                                 prepared=True)
        assert resp.status == "not_sent" and broker.sent == []
        assert "no new position" in resp.message


class TestTheJournalAlone:
    """journal_in_doubt on journals written by hand."""

    @pytest.fixture(autouse=True)
    def journal(self, tmp_path, monkeypatch):
        from backend.core.config import get_settings
        self.path = tmp_path / "journal.txt"
        monkeypatch.setattr(get_settings(), "order_journal_file", str(self.path))
        with orders._locked_journal() as (fd, path):
            orders._append(fd, path)                 # BEGIN
        global NOW
        NOW = datetime.now(timezone.utc).isoformat()     # (after the BEGIN)

    def add(self, *entries):
        with orders._locked_journal() as (fd, path):
            orders._append(fd, path, *[orders._entry(*e) for e in entries])

    def test_nothing_sent(self):
        assert orders.journal_in_doubt(ACCOUNT_ID, SYMBOL) is None

    def test_sent_and_never_answered(self):
        self.add(("SEND", "SAa", NOW, ACCOUNT_ID, SYMBOL))
        assert "never answered" in orders.journal_in_doubt(ACCOUNT_ID, SYMBOL)

    def test_the_order_being_sent_is_not_its_own_doubt(self):
        self.add(("SEND", "SAa", NOW, ACCOUNT_ID, SYMBOL))
        assert orders.journal_in_doubt(ACCOUNT_ID, SYMBOL, "SAa") is None

    def test_cleared(self):
        self.add(("SEND", "SAa", NOW, ACCOUNT_ID, SYMBOL), ("CLEAR", "SAa", NOW))
        assert orders.journal_in_doubt(ACCOUNT_ID, SYMBOL) is None

    def test_doubted_again_after_its_clear(self):
        self.add(("SEND", "SAa", NOW, ACCOUNT_ID, SYMBOL), ("CLEAR", "SAa", NOW),
                 ("DOUBT", "SAa", NOW))
        assert orders.journal_in_doubt(ACCOUNT_ID, SYMBOL)
        self.add(("CLEAR", "SAa", NOW))
        assert orders.journal_in_doubt(ACCOUNT_ID, SYMBOL) is None

    def test_another_symbol_or_account_does_not_count(self):
        self.add(("SEND", "SAa", NOW, ACCOUNT_ID, "NSE:OTHER-EQ"),
                 ("SEND", "SAb", NOW, OTHER, SYMBOL))
        assert orders.journal_in_doubt(ACCOUNT_ID, SYMBOL) is None

    def test_an_old_send_without_a_symbol_counts_for_every_symbol(self):
        self.add(("SEND", "SAold", NOW))
        assert orders.journal_in_doubt(ACCOUNT_ID, SYMBOL)

    def test_a_send_dated_before_the_line_above_it_is_damage(self):
        # the clock was set back: no time on that line can be trusted
        self.add(("SEND", "SAa", "2020-01-01T10:00:00+00:00", ACCOUNT_ID, SYMBOL),
                 ("CLEAR", "SAa", NOW))
        assert "damaged" in orders.journal_in_doubt(ACCOUNT_ID, SYMBOL)
        assert orders._journaled().damaged_lines == (2,)

    def test_a_later_date_changes_nothing_the_journal_is_the_day(self):
        # no clock is read: an order dated days ahead in this journal still counts
        later = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
        self.add(("SEND", "SAa", later, ACCOUNT_ID, SYMBOL))
        assert "never answered" in orders.journal_in_doubt(ACCOUNT_ID, SYMBOL)

    def test_the_wall_clock_is_never_read(self, monkeypatch):
        self.add(("SEND", "SAa", NOW, ACCOUNT_ID, SYMBOL))

        class Broken(datetime):
            @classmethod
            def now(cls, tz=None):
                raise AssertionError("the journal fallback read the clock")
        monkeypatch.setattr(orders, "datetime", Broken)
        assert "never answered" in orders.journal_in_doubt(ACCOUNT_ID, SYMBOL)

    def test_a_restart_changes_nothing(self):
        self.add(("SEND", "SAa", NOW, ACCOUNT_ID, SYMBOL))
        orders._scope.clear()           # what a new process starts with
        assert "never answered" in orders.journal_in_doubt(ACCOUNT_ID, SYMBOL)

    def test_damage_after_the_symbols_last_entry_and_not_last_is_not_its_business(self):
        self.add(("SEND", "SAa", NOW, ACCOUNT_ID, SYMBOL), ("CLEAR", "SAa", NOW))
        with self.path.open("ab") as f:
            f.write(b"garbage line\n")
        self.add(("SEND", "SAb", NOW, ACCOUNT_ID, "NSE:OTHER-EQ"))
        assert orders.journal_in_doubt(ACCOUNT_ID, SYMBOL) is None

    def test_damage_before_the_symbols_last_entry(self):
        with self.path.open("ab") as f:
            f.write(b"garbage line\n")
        self.add(("SEND", "SAa", NOW, ACCOUNT_ID, SYMBOL), ("CLEAR", "SAa", NOW))
        assert "damaged" in orders.journal_in_doubt(ACCOUNT_ID, SYMBOL)

    def test_damage_with_no_entry_for_the_symbol(self):
        with self.path.open("ab") as f:
            f.write(b"garbage line\n")
        self.add(("SEND", "SAb", NOW, ACCOUNT_ID, "NSE:OTHER-EQ"))
        assert "damaged" in orders.journal_in_doubt(ACCOUNT_ID, SYMBOL)

    def test_a_damaged_last_line(self):
        self.add(("SEND", "SAa", NOW, ACCOUNT_ID, SYMBOL), ("CLEAR", "SAa", NOW))
        with self.path.open("ab") as f:
            f.write(b"SEND SAtorn")
        assert "damaged" in orders.journal_in_doubt(ACCOUNT_ID, SYMBOL)

    def test_no_begin(self):
        self.path.write_bytes(orders._entry("SEND", "SAa", NOW, ACCOUNT_ID, SYMBOL))
        assert "doesn't begin" in orders.journal_in_doubt(ACCOUNT_ID, SYMBOL)

    def test_unreadable_and_missing(self, monkeypatch):
        self.path.unlink()
        assert "missing" in orders.journal_in_doubt(ACCOUNT_ID, SYMBOL)

        def denied():
            raise PermissionError("denied")
        monkeypatch.setattr(orders, "_journaled", denied)
        assert "can't be read" in orders.journal_in_doubt(ACCOUNT_ID, SYMBOL)


class TestTheJournalIsKept:
    """The database path writes what the fallback needs."""

    async def test_an_answered_order_is_cleared(self, world):
        broker = FakeBroker()
        await enter(client_for(broker))
        assert orders.journal_in_doubt(ACCOUNT_ID, SYMBOL) is None
        text = orders._journal_file().read_text()
        assert text.count("\nSEND ") == 2 and text.count("\nCLEAR ") >= 2
        assert f" {ACCOUNT_ID} {SYMBOL} " in text

    async def test_a_lost_answer_stays_in_doubt(self, world):
        broker = FakeBroker("lost_before")
        await enter(client_for(broker))
        assert "never answered" in orders.journal_in_doubt(ACCOUNT_ID, SYMBOL)

    async def test_an_unconfirmed_cancel_is_in_doubt_and_settling_it_clears_it(self, world):
        broker, client, stop, intent = await unconfirmed_cancel()
        assert orders.journal_in_doubt(ACCOUNT_ID, SYMBOL)
        await orders.store.cancel_unconfirmed(ACCOUNT_ID, stop["id"], False)
        assert orders.journal_in_doubt(ACCOUNT_ID, SYMBOL) is None

    async def test_a_lost_answer_is_cleared_when_the_order_is_settled(self, world):
        payload = {"symbol": "NSE:SETTLE-EQ", "qty": 1, "type": 3, "side": -1,
                   "stopPrice": 98.0, "productType": "INTRADAY"}
        broker = FakeBroker("lost_after")
        tag = await orders.prepare(ACCOUNT_ID, payload, orders.STOP_LOSS)
        broker.book_up = False
        first = await orders.send(client_for(broker), ACCOUNT_ID, payload, orders.STOP_LOSS,
                                  tag=tag, prepared=True)
        assert first.unknown
        assert orders.journal_in_doubt(ACCOUNT_ID, "NSE:SETTLE-EQ")
        await orders.store.mark(tag, orders.ACCEPTED)
        assert orders.journal_in_doubt(ACCOUNT_ID, "NSE:SETTLE-EQ") is None


class TestAClockThatJumps:
    """The app clock is set back or forward while a send is in doubt."""

    async def _lost_send(self, monkeypatch, jump):
        payload = {"symbol": "NSE:JUMP-EQ", "qty": 1, "type": 3, "side": -1,
                   "stopPrice": 98.0, "productType": "INTRADAY"}
        broker = FakeBroker("lost_after")
        client = client_for(broker)
        tag = await orders.prepare(ACCOUNT_ID, payload, orders.STOP_LOSS)
        broker.book_up = False
        real = orders.datetime

        class Jumped(real):
            @classmethod
            def now(cls, tz=None):
                return real.now(tz) + jump

        monkeypatch.setattr(orders, "datetime", Jumped)
        first = await orders.send(client, ACCOUNT_ID, payload, orders.STOP_LOSS, tag=tag,
                                  prepared=True)
        monkeypatch.setattr(orders, "datetime", real)
        assert first.unknown and len(broker.working_stops) == 1
        second_tag = await orders.prepare(ACCOUNT_ID, payload, orders.STOP_LOSS)
        DatabaseDown(monkeypatch)
        second = await orders.send(client, ACCOUNT_ID, payload, orders.STOP_LOSS,
                                   tag=second_tag, prepared=True)
        return broker, second

    async def test_clock_set_back_a_day(self, world, monkeypatch):
        broker, second = await self._lost_send(monkeypatch, timedelta(days=-1))
        assert not second.success and len(broker.working_stops) == 1

    async def test_clock_set_back_across_midnight(self, world, monkeypatch):
        broker, second = await self._lost_send(monkeypatch, timedelta(hours=-6))
        assert not second.success and len(broker.working_stops) == 1

    async def test_clock_set_forward_a_day(self, world, monkeypatch):
        broker, second = await self._lost_send(monkeypatch, timedelta(days=1))
        assert not second.success and len(broker.working_stops) == 1

    async def test_across_a_restart(self, world, monkeypatch):
        payload = {"symbol": "NSE:JUMP-EQ", "qty": 1, "type": 3, "side": -1,
                   "stopPrice": 98.0, "productType": "INTRADAY"}
        broker = FakeBroker("lost_after")
        client = client_for(broker)
        tag = await orders.prepare(ACCOUNT_ID, payload, orders.STOP_LOSS)
        broker.book_up = False
        first = await orders.send(client, ACCOUNT_ID, payload, orders.STOP_LOSS, tag=tag,
                                  prepared=True)
        assert first.unknown
        orders._scope.clear()
        orders._sent.clear()            # a new process knows nothing in memory
        second_tag = await orders.prepare(ACCOUNT_ID, payload, orders.STOP_LOSS)
        DatabaseDown(monkeypatch)
        second = await orders.send(client, ACCOUNT_ID, payload, orders.STOP_LOSS,
                                   tag=second_tag, prepared=True)
        assert not second.success and len(broker.working_stops) == 1


class TestArchiveNamesAreNeverReused:
    """A clock set back must not make one archive replace another."""

    async def test_two_archives_in_the_same_second(self, world, monkeypatch):
        from tests.test_review6 import put_status
        real = orders.datetime

        class Frozen(real):
            @classmethod
            def now(cls, tz=None):
                return real(2030, 1, 1, 12, 0, 0, tzinfo=tz)

        old = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        kept = []
        for tag in ("T1", "T2"):
            await put_status(tag, orders.FILLED)
            orders._journal_file().write_bytes(orders._entry("BEGIN", old)
                                               + orders._entry("SEND", tag, old))
            kept.append(orders._journal_file().read_bytes())
            monkeypatch.setattr(orders, "datetime", Frozen)
            assert await orders.rotate_journal()
            monkeypatch.setattr(orders, "datetime", real)
        archived = sorted(f.read_bytes() for f in
                          (orders._journal_file().parent / "archive").iterdir())
        assert archived == sorted(kept)
