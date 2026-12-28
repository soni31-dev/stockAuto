"""REVIEW_6: the journal is append-only evidence, Resolve is the user's decision
alone, positions without a stop-loss are shouted about, and live trading needs
both switches, working alerts, and can be halted at once.

The real order code and FYERS client, against a fake broker.
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import text

from backend.api.routes import paper_trading as pt
from backend.database import get_async_session
from backend.services import live_test_order, order_recovery, orders
from tests.fake_broker import FakeBroker, client_for
from tests import test_order_safety
from tests.market_sim import ACCOUNT_ID
from tests.market_sim import switch_live_on
from tests.test_order_safety import (  # noqa: F401  (fixtures)
    MARKET, SYMBOL, alerts, close, enter, positions, protected_once, recover,
    user_resolves, world,
)


@pytest.fixture
def every_alert(alerts, monkeypatch):
    async def alert(key, message):
        alerts.append(message)
    monkeypatch.setattr(live_test_order, "send_critical_alert", alert)
    return alerts


async def api(method, path, user="admin", client=None, **body):
    from httpx import ASGITransport, AsyncClient
    from backend.api.auth import create_access_token
    from backend.main import app
    if path == "/orders/live-test":
        await switch_live_on()          # the test order is a live entry
    auth = SimpleNamespace(_managers={ACCOUNT_ID: client})
    headers = {"Authorization": f"Bearer {create_access_token({'sub': user})}"}
    with patch("backend.api.routes.orders.get_account_auth_manager", lambda: auth):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as ac:
            return await ac.request(method, f"/api/v1{path}", headers=headers,
                                    json=body or None)


async def lost_close():
    """An open position whose close reached FYERS but isn't shown: no stop-loss."""
    broker, client = await test_order_safety.TestClose()._open()
    broker.pending_market = True
    broker.answers = ["lost_after"]
    books = broker.orderbook, broker.tradebook
    # The stop must first be visible as cancelled during close's confirmation
    # poll. Then let the books lag only the newly submitted close.
    visible_ids = {str(row["id"]) for row in broker.orderbook()["orderBook"]}
    broker.orderbook = lambda data=None: {"s": "ok", "orderBook": [
        row for row in books[0](data)["orderBook"] if str(row["id"]) in visible_ids]}
    broker.tradebook = lambda data=None: {"s": "ok", "tradeBook": [
        row for row in books[1](data)["tradeBook"] if str(row["orderNumber"]) in visible_ids]}
    assert await close(client) is False
    return broker, client, books


def working_closes(broker):
    return [o for o in broker.of_type(2) if o["status"] in orders.ORDER_LIVE]


# --- 1. The journal: append-only evidence -----------------------------------------


class TestJournalEvidence:
    async def test_each_entry_has_its_own_checksum(self, alerts, order_store):
        orders._journal("T1")
        path = orders._journal_file()
        lines = path.read_bytes().splitlines()
        assert [line.split()[0] for line in lines] == [b"BEGIN", b"SEND"]
        # One changed letter: that entry is damage, not a different order.
        path.write_bytes(path.read_bytes().replace(b"SEND T1", b"SEND T7"))
        journal = orders._journaled()
        assert journal.damaged and "T7" not in journal

    async def test_a_flipped_byte_means_possibly_sent(self, alerts, order_store):
        tag = await orders.prepare(ACCOUNT_ID, MARKET, orders.CLOSE)
        assert orders.never_sent(order_store.rows[tag])
        orders._journal("OTHER")
        path = orders._journal_file()
        data = bytearray(path.read_bytes())
        data[-5] ^= 1
        path.write_bytes(bytes(data))
        assert not orders.never_sent(order_store.rows[tag])

    async def test_a_torn_last_line_does_not_swallow_the_next_entry(self, alerts, order_store):
        orders._journal("T1")
        with orders._journal_file().open("ab") as f:
            f.write(b"SEND T2 2026-12-14T0")         # the crash came mid-write
        orders._journal("T3")
        journal = orders._journaled()
        assert {"T1", "T3"} <= journal and journal.damaged

    async def test_damage_threatens_only_orders_from_before_it(self, alerts, order_store):
        """A crash mid-line can't be the SEND of an order created after the next
        intact entry: those are still known unsent. Earlier ones are not."""
        before = await orders.prepare(ACCOUNT_ID, MARKET, orders.STOP_LOSS)
        with orders._journal_file().open("ab") as f:
            f.write(b"SEND SAtorn 2026-12-1")          # torn, at the end
        assert not orders.never_sent(order_store.rows[before])
        after = await orders.prepare(ACCOUNT_ID, MARKET, orders.STOP_LOSS)   # writes a MARK
        assert orders._journal_file().read_bytes().splitlines()[-1].startswith(b"MARK")
        assert orders.never_sent(order_store.rows[after])
        assert not orders.never_sent(order_store.rows[before])
        await orders.withdraw(after, before)
        assert order_store.rows[after].status == orders.CANCELLED
        assert order_store.rows[before].status == orders.CREATED     # still in doubt

    async def test_a_mark_does_not_vouch_for_an_order_whose_send_was_torn(
            self, alerts, order_store):
        tag = await orders.prepare(ACCOUNT_ID, MARKET, orders.STOP_LOSS)
        line = orders._entry("SEND", tag, datetime.now(timezone.utc).isoformat())
        with orders._journal_file().open("ab") as f:
            f.write(line[:-9])                          # its own SEND, torn
        await orders.prepare(ACCOUNT_ID, MARKET, orders.STOP_LOSS)
        assert not orders.never_sent(order_store.rows[tag])

    async def test_written_and_fsynced_for_every_order_even_with_the_database_up(
            self, alerts, order_store, monkeypatch):
        synced = []
        real = orders.os.fsync
        monkeypatch.setattr(orders.os, "fsync", lambda fd: (synced.append(fd), real(fd))[1])
        broker = FakeBroker()
        real_place = broker.place_order

        def place(data):
            assert data["orderTag"] in orders._journaled() and len(synced) >= 2
            return real_place(data)
        broker.place_order = place
        resp = await orders.send(client_for(broker), ACCOUNT_ID, MARKET, orders.ENTRY)
        assert resp.success

    async def test_no_journal_no_order(self, alerts, order_store, monkeypatch):
        monkeypatch.setattr(orders, "_journal", lambda tag: (_ for _ in ()).throw(
            OSError("disk full")))
        broker = FakeBroker()
        resp = await orders.send(client_for(broker), ACCOUNT_ID, MARKET, orders.ENTRY)
        assert broker.sent == [] and not resp.success
        assert any("journal can't be written" in a for a in alerts)

    async def test_it_only_ever_grows(self, alerts, order_store):
        before = b""
        for _ in range(3):
            await orders.send(client_for(FakeBroker()), ACCOUNT_ID, MARKET, orders.ENTRY)
            await orders.replay_journal()
            now = orders._journal_file().read_bytes()
            assert now.startswith(before) and len(now) > len(before)
            before = now

    async def test_a_journal_started_after_the_order_vouches_for_nothing(
            self, alerts, order_store):
        tag = await orders.prepare(ACCOUNT_ID, MARKET, orders.CLOSE)
        orders._journal_file().unlink()      # lost...
        orders._ensure_journal()             # ...and a new one started
        assert not orders.never_sent(order_store.rows[tag])

    async def test_replay_only_moves_forward(self, alerts, order_store):
        resp = await orders.send(client_for(FakeBroker()), ACCOUNT_ID, MARKET, orders.ENTRY)
        [tag] = order_store.rows
        assert resp.success and order_store.rows[tag].status == orders.ACCEPTED
        await orders.replay_journal()
        assert order_store.rows[tag].status == orders.ACCEPTED

    @pytest.mark.database
    async def test_damage_makes_recovery_lock_the_stock(self, world):
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        tag = await orders.prepare(ACCOUNT_ID, {**MARKET, "side": -1}, orders.CLOSE)
        with orders._journal_file().open("ab") as f:
            f.write(b"\xffSEND ???\n")
        await recover(client)
        assert (await orders.store.get(tag)).status == orders.UNKNOWN
        assert await orders.is_blocked(ACCOUNT_ID, SYMBOL)
        assert any("journal" in a and "damaged" in a for a in world)
        assert len(broker.sent) == 2                 # entry and its stop only


@pytest.mark.database
class TestJournalArchive:
    def _yesterdays_journal(self, *tags):
        begun = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        path = orders._journal_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(orders._entry("BEGIN", begun)
                         + b"".join(orders._entry("SEND", t, begun) for t in tags))
        return path.read_bytes()

    async def test_archived_whole_once_every_order_in_it_is_finished(self, world):
        await put_status("T1", orders.FILLED)
        old = self._yesterdays_journal("T1")
        assert await orders.rotate_journal()
        [archived] = list((orders._journal_file().parent / "archive").iterdir())
        assert archived.read_bytes() == old         # moved, not rewritten or deleted
        fresh = orders._journaled()
        assert fresh.begun is not None and not fresh and not fresh.damaged

    @pytest.mark.parametrize("status", [orders.SENDING, orders.UNKNOWN, orders.ACCEPTED])
    async def test_kept_while_any_order_is_unfinished(self, world, status):
        await put_status("T1", status)
        old = self._yesterdays_journal("T1")
        assert not await orders.rotate_journal()
        assert orders._journal_file().read_bytes() == old

    async def test_todays_journal_is_kept(self, world):
        orders._journal("T1")
        assert not await orders.rotate_journal()


async def put_status(tag, status, purpose=orders.CLOSE):
    await orders.store.record(tag, ACCOUNT_ID, SYMBOL, purpose, {}, None, None)
    async with get_async_session() as s:
        await s.execute(text("UPDATE order_intents SET status = :s WHERE tag = :t"),
                        {"s": status, "t": tag})
        await s.commit()


# --- 2. Resolve: the user's decision, and nothing else ------------------------------


@pytest.mark.database
class TestResolveDecidesNothingItself:
    async def test_late_close_after_resolve(self, world):
        """Codex's test_late_broker_visibility_after_resolve_cannot_allow_another_close,
        with "Resolve places a stop" replaced by "Resolve sends nothing"."""
        broker, client, books = await lost_close()
        assert len(working_closes(broker)) == 1
        sent = len(broker.sent)
        assert (await user_resolves(client, "never_arrived")).status_code == 200
        assert len(broker.sent) == sent and broker.working_stops == []

        broker.orderbook, broker.tradebook = books      # the old close turns up
        await recover(client)
        await close(client)       # e.g. 3:20 square-off retries the open position
        assert len(working_closes(broker)) == 1, "Resolve allowed another close"
        assert any("resolved as NOT FILLED is at FYERS after all" in a for a in world)

    @pytest.mark.parametrize("outcome", ["filled", "not_filled"])
    @pytest.mark.parametrize("book", ["empty", "unreadable", "shows_it"])
    async def test_sends_nothing_and_fyers_does_not_decide(self, world, outcome, book):
        broker, client, books = await lost_close()
        if book == "unreadable":
            broker.book_up = False
        elif book == "shows_it":
            broker.orderbook, broker.tradebook = books
        sent = len(broker.sent)
        assert (await user_resolves(client, outcome)).status_code == 200
        assert len(broker.sent) == sent

    async def test_did_not_fill_keeps_the_close_slot(self, world):
        _, client, _ = await lost_close()
        await user_resolves(client, "not_filled")
        [p] = await positions()
        with pytest.raises(orders.ActiveCloseExists):
            await orders.prepare(ACCOUNT_ID, {**MARKET, "side": -1}, orders.CLOSE,
                                 position_id=p.id)

    async def test_the_slot_is_freed_only_by_fyers_cancelling_it(self, world):
        broker, client, books = await lost_close()
        await user_resolves(client, "not_filled")
        [tag] = [i.tag for i in await orders.store.quarantined()]
        for _ in range(2):
            await recover(client)                    # still not shown: kept
        assert [i.tag for i in await orders.store.quarantined()] == [tag]
        broker.orderbook, broker.tradebook = books
        working_closes(broker)[0]["status"] = 1      # FYERS cancelled it
        await recover(client)
        assert await orders.store.quarantined() == []

    async def test_the_slot_is_freed_when_its_day_is_over(self, world):
        _, client, _ = await lost_close()
        await user_resolves(client, "not_filled")
        async with get_async_session() as s:
            await s.execute(text(
                "UPDATE order_intents SET created_at = NOW() - INTERVAL '2 days'"))
            await s.commit()
        await recover(client)
        async with get_async_session() as s:
            assert not (await s.execute(text(
                "SELECT bool_or(quarantined) FROM order_intents"))).scalar()

    async def test_filled_close_closes_the_position_in_our_records_only(self, world):
        broker, client, _ = await lost_close()
        sent = len(broker.sent)
        r = await api("POST", "/orders/" + (await api("GET", "/orders/unresolved")).json()[
            "orders"][0]["tag"] + "/resolve", client=client, outcome="filled",
            confirm="I CHECKED FYERS", fill_price=101.0)
        assert r.status_code == 200 and len(broker.sent) == sent
        [p] = await positions()
        assert (p.status, float(p.exit_price)) == ("CLOSED", 101.0)


@pytest.mark.database
class TestManualClose:
    async def _preview(self, client):
        [p] = [p for p in await positions() if p.status == "OPEN"]
        return p, (await api("GET", f"/orders/positions/{p.id}/manual", client=client)).json()

    async def test_needs_admin_the_phrase_and_fyers_unchanged(self, world):
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        p, plan = await self._preview(client)
        assert (plan["quantity"], plan["close_confirm"], plan["problem"]) == (
            10, "CLOSE SIM", None)
        assert "can lag" in plan["fyers"]["note"]
        url = f"/orders/positions/{p.id}/close"
        assert (await api("POST", url, "viewer", client, confirm="CLOSE SIM",
                          quantity=10)).status_code == 403
        assert (await api("POST", url, client=client, confirm="CLOSE",
                          quantity=10)).status_code == 400
        assert (await api("POST", url, client=client, confirm="CLOSE SIM",
                          quantity=7)).status_code == 409
        assert len(working_closes(broker)) == 0 and broker.net == {SYMBOL: 10}

        r = await api("POST", url, client=client, confirm="CLOSE SIM", quantity=10)
        assert r.status_code == 200 and r.json()["closed"] is True
        assert broker.net == {SYMBOL: 0} and len(broker.of_type(2)) == 2
        async with get_async_session() as s:
            [row] = (await s.execute(text(
                "SELECT action, choice, username, fyers_shown FROM order_decisions"))).all()
        assert row[:3] == ("MANUAL_CLOSE", "close 10", "admin")
        assert row[3]["position"] == 10

    async def test_still_one_close_at_a_time(self, world):
        broker, client, _ = await lost_close()       # its close is UNKNOWN
        p, plan = await self._preview(client)
        r = await api("POST", f"/orders/positions/{p.id}/close", client=client,
                      confirm="CLOSE SIM", quantity=plan["quantity"])
        assert r.status_code == 409 and len(working_closes(broker)) == 1

    async def test_refused_if_fyers_now_shows_the_did_not_fill_close(self, world):
        broker, client, books = await lost_close()
        await user_resolves(client, "not_filled")
        broker.orderbook, broker.tradebook = books   # it is there after all
        p, plan = await self._preview(client)
        r = await api("POST", f"/orders/positions/{p.id}/close", client=client,
                      confirm="CLOSE SIM", quantity=plan["quantity"])
        assert r.status_code == 409 and len(working_closes(broker)) == 1

    async def test_manual_close_does_not_release_quarantined_close_on_stale_absence(self, world):
        """A cancel acknowledgement plus empty book is not proof it is gone."""
        broker, client, _ = await lost_close()
        await user_resolves(client, "not_filled")
        [p] = [p for p in await positions() if p.status == "OPEN"]
        plan = (await api("GET", f"/orders/positions/{p.id}/manual", client=client)).json()
        # Simulate FYERS acknowledging the cancel request while its working order
        # is still present but omitted from the lagging order book.
        broker.cancel_order = lambda data: {"s": "ok", "message": "cancel accepted"}
        sent = len(broker.sent)
        r = await api("POST", f"/orders/positions/{p.id}/close", client=client,
                      confirm=plan["close_confirm"], quantity=plan["quantity"])
        broker.orderbook, broker.tradebook = _
        assert (r.status_code, len(broker.sent), len(working_closes(broker))) == (409, sent, 1)


# --- 3. No stop-loss: banner and Telegram --------------------------------------------


@pytest.mark.database
class TestNoStopLossWarning:
    async def test_listed_for_the_banner(self, world):
        await lost_close()
        [w] = (await api("GET", "/orders/unprotected")).json()["positions"]
        assert w["warning"] == ("⚠ SIM has NO STOP-LOSS — unresolved order. "
                                "Check FYERS and press Resolve.")

    async def test_protected_positions_are_not(self, world):
        await enter(client_for(FakeBroker()))
        assert (await api("GET", "/orders/unprotected")).json()["positions"] == []

    async def test_telegram_at_once_then_every_5_minutes(self, world, monkeypatch):
        await lost_close()
        clock = [1000.0]
        monkeypatch.setattr("time.monotonic", lambda: clock[0])
        world.clear()

        async def alerts_after(seconds):
            clock[0] += seconds
            await order_recovery.alert_unprotected("Test")
            return sum("NO STOP-LOSS" in a for a in world)

        assert await alerts_after(0) == 1           # at once
        assert await alerts_after(60) == 1
        assert await alerts_after(239) == 1
        assert await alerts_after(1) == 2           # 5 minutes on
        assert await alerts_after(300) == 3

    async def test_until_it_is_resolved(self, world, monkeypatch):
        broker, client, _ = await lost_close()
        await user_resolves(client, "filled")       # the close did fill: closed
        world.clear()
        await order_recovery.alert_unprotected("Test")
        assert not any("NO STOP-LOSS" in a for a in world)


# --- 4. Live readiness --------------------------------------------------------------


@pytest.mark.database
class TestKillSwitch:
    async def test_stops_new_orders_and_closes_nothing(self, world, monkeypatch):
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        # Anything that tried to close it could.
        monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: client})
        r = await api("POST", "/trading/killall")
        assert r.status_code == 200
        [p] = await positions()
        assert p.status == "OPEN" and len(broker.sent) == 2 and broker.net == {SYMBOL: 10}
        protected_once(broker)

        resp = await orders.send(client, ACCOUNT_ID, {**MARKET, "symbol": "NSE:B-EQ"},
                                 orders.ENTRY)
        assert not resp.success and "KILL SWITCH" in resp.message
        assert len(broker.sent) == 2
        # Closing is still the user's to do.
        assert await close(client) is True and broker.net == {SYMBOL: 0}

    async def test_status_says_what_is_open(self, world):
        await enter(client_for(FakeBroker()))
        await api("POST", "/trading/killall")
        status = (await api("GET", "/system/status")).json()
        assert status["kill_switch_active"] and status["open_positions_count"] == 1


@pytest.mark.database
class TestMasterSwitch:
    async def test_off_means_no_new_position_whatever_the_database_says(
            self, world, monkeypatch):
        from backend.core.config import get_settings
        monkeypatch.setattr(get_settings(), "allow_live_trading", False)
        broker = FakeBroker()
        resp = await orders.send(client_for(broker), ACCOUNT_ID, MARKET, orders.ENTRY)
        assert broker.sent == [] and "ALLOW_LIVE_TRADING" in resp.message

    async def test_off_still_lets_open_positions_be_protected_and_closed(
            self, world, monkeypatch):
        from backend.core.config import get_settings
        broker = FakeBroker()
        client = client_for(broker)
        await enter(client)
        monkeypatch.setattr(get_settings(), "allow_live_trading", False)
        assert await close(client) is True and broker.net == {SYMBOL: 0}


@pytest.mark.database
class TestLiveTestOrder:
    @pytest.fixture(autouse=True)
    def fast(self, monkeypatch):
        monkeypatch.setattr(live_test_order, "POLL_SECONDS", 0)
        monkeypatch.setattr(orders, "_LOOK_UP_DELAYS", (0, 0, 0))

    async def test_the_whole_cycle(self, world, every_alert):
        broker = FakeBroker()
        client = client_for(broker)
        r = await api("POST", "/orders/live-test", client=client, account_id=ACCOUNT_ID,
                      symbol=SYMBOL, confirm="BUY 1 SIM")
        result = r.json()
        assert r.status_code == 200 and result["passed"], result
        assert [s["step"] for s in result["steps"]] == [
            "buy 1 at market", "buy filled", "stop-loss placed", "stop-loss working",
            "stop-loss tightened by one tick",
            "stop-loss cancelled", "sell 1 at market", "sell filled", "FYERS shows it flat"]
        buy, stop, sell = broker.orders
        assert (buy["side"], buy["qty"], buy["type"]) == (1, 1, 2)
        assert (stop["side"], stop["type"], stop["status"]) == (-1, 3, 1)
        assert stop["stopPrice"] < 100
        assert (sell["side"], sell["qty"], sell["status"]) == (-1, 1, 2)
        assert broker.net == {SYMBOL: 0}
        # Tagged, journaled and finished, every one; nothing left for recovery.
        tags = {o["orderTag"].split(":", 1)[1] for o in broker.orders}
        assert tags <= orders._journaled()
        assert [(i.purpose, i.status) for i in await all_intents()] == [
            ("ENTRY", "FILLED"), ("STOP_LOSS", "CANCELLED"), ("CLOSE", "FILLED"),
            ("STOP_LOSS", "CANCELLED")]     # the restore stop, saved and never needed
        await recover(client)
        [p] = await positions()     # closed like any live position
        assert len(broker.sent) == 3 and p.status == "CLOSED"

    async def test_close_rejection_after_test_stop_cancel_keeps_position_protected(
            self, world, every_alert):
        """The test tool must not leave its one-share buy without a stop."""
        broker = FakeBroker("ok", "ok", "reject")
        client = client_for(broker)
        r = await api("POST", "/orders/live-test", client=client, account_id=ACCOUNT_ID,
                      symbol=SYMBOL, confirm="BUY 1 SIM")
        assert r.status_code == 200 and not r.json()["passed"]
        assert broker.net == {SYMBOL: 1}
        assert len(broker.working_stops) == 1

    @pytest.mark.parametrize("why", ["master", "kill", "viewer", "phrase", "holding"])
    async def test_refused_with_nothing_sent(self, world, every_alert, monkeypatch, why):
        from backend.core.config import get_settings
        broker = FakeBroker()
        client = client_for(broker)
        user, phrase = "admin", "BUY 1 SIM"
        if why == "master":
            monkeypatch.setattr(get_settings(), "allow_live_trading", False)
        elif why == "kill":
            await api("POST", "/trading/killall")
        elif why == "viewer":
            user = "viewer"
        elif why == "phrase":
            phrase = "BUY 1"
        else:
            broker.net[SYMBOL] = 5
        r = await api("POST", "/orders/live-test", user, client, account_id=ACCOUNT_ID,
                      symbol=SYMBOL, confirm=phrase)
        assert r.status_code in (400, 403, 409) and broker.sent == []

    async def test_a_failed_stop_leaves_a_managed_position_flagged(self, world, every_alert):
        broker = FakeBroker("ok", "reject")
        client = client_for(broker)
        r = await api("POST", "/orders/live-test", client=client, account_id=ACCOUNT_ID,
                      symbol=SYMBOL, confirm="BUY 1 SIM")
        assert r.status_code == 200 and not r.json()["passed"]
        [p] = await positions()
        assert (p.status, p.quantity, p.sl_order_id) == ("OPEN", 1, None)
        assert len(broker.sent) == 2                 # nothing else was tried
        assert (await api("GET", "/orders/unprotected")).json()["positions"]


async def all_intents():
    async with get_async_session() as s:
        rows = (await s.execute(text(
            "SELECT purpose, status FROM order_intents ORDER BY created_at"))).all()
    return [SimpleNamespace(purpose=r[0], status=r[1]) for r in rows]


def test_the_kill_switch_has_no_way_to_close_positions():
    from backend.core.kill_switch import KillSwitchManager
    assert not hasattr(KillSwitchManager(), "set_exit_positions")


@pytest.mark.parametrize("condition,key", [
    ("unresolved / UNKNOWN order", "order-unknown:"),
    ("unresolved / UNKNOWN order", "order-unresolved:"),
    ("no stop-loss", "no-stop-loss:"),
    ("loss limit hit", "loss-limit-hit:"),
    ("quote outage", "quotes-down:"),
    ("FYERS auth failure", "auth-failed:"),
    ("square-off failure", "auto-squareoff"),
    ("settings missing", "settings:"),
    ("service restart", "service-restart"),
])
def test_alert_coverage(condition, key):
    """Each condition the user named has a critical (Telegram) alert."""
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "backend"
    code = "\n".join(p.read_text() for p in root.rglob("*.py"))
    assert re.search(r"send_critical_alert\(\s*f?\"" + re.escape(key), code), condition


async def test_a_failed_login_is_alerted(monkeypatch):
    from backend.services import account_auth_manager as aam, critical_alert
    sent = []

    async def alert(key, message):
        sent.append(key)
    monkeypatch.setattr(critical_alert, "send_critical_alert", alert)
    manager = aam.AccountAuthManager()
    monkeypatch.setattr(manager, "_authenticate_account", AsyncMock(
        return_value=SimpleNamespace(success=False, error_message="bad TOTP")))
    await manager.authenticate_account("A1", None)
    assert sent == ["auth-failed:A1"]
