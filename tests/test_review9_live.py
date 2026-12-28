"""Adversarial checks for REVIEW 9's lost-order and cancel-in-doubt paths.

Every broker is FakeBroker. Expected failures are kept as executable evidence
when the implementation violates the stated live-safety rule.
"""

from datetime import datetime, timedelta
import asyncio

import pytest
from sqlalchemy import text

from backend.api.routes import paper_trading as pt
from backend.core import live_executor
from backend.core.config import get_settings
from backend.database import close_engine
from backend.database import get_async_session
from backend.services import critical_alert, order_recovery, orders
from tests import test_review8_never_arrived as review8
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID, reset_db
from tests.test_order_safety import (
    MARKET, SYMBOL, add_position, close, enter, positions, recover, user_resolves,
)

pytestmark = [pytest.mark.database, pytest.mark.usefixtures("holdings_are_ours")]


@pytest.fixture
def alerts(monkeypatch):
    messages = []

    async def alert(key, message):
        messages.append(message)

    for module in (pt, orders, order_recovery, critical_alert, live_executor):
        monkeypatch.setattr(module, "send_critical_alert", alert)
    monkeypatch.setattr(pt, "_CLOSE_FILL_POLL_SECONDS", 0)
    return messages


@pytest.fixture
async def world(alerts, monkeypatch):
    await reset_db()
    monkeypatch.setattr(get_settings(), "order_reconcile_seconds", 0)
    yield alerts
    await reset_db()
    await close_engine()


async def age_lost_intents(minutes: float) -> None:
    async with get_async_session() as session:
        await session.execute(text(
            "UPDATE order_intents SET created_at = NOW() - make_interval(mins => :m) "
            "WHERE quarantined OR lost_watch"), {"m": minutes})
        await session.commit()


async def unconfirmed_cancel():
    broker = FakeBroker()
    client = client_for(broker)
    await enter(client)
    [stop] = broker.working_stops
    broker.cancel_order = lambda data: {"s": "ok", "message": "accepted"}
    assert await close(client) is False
    intent = await orders.store.by_order_id(ACCOUNT_ID, stop["id"])
    assert intent is not None and intent.cancel_unconfirmed
    return broker, client, stop, intent


class TestNeverArrivedRaces:
    async def test_lost_close_turning_up_while_the_stop_is_sent_is_cleaned_up(
            self, world, monkeypatch):
        broker, client = await review8.lost_close()
        await age_lost_intents(6)
        [(tag, _, _)] = await review8.lost_tags()
        place = broker.place_order

        def place_then_late_close(data):
            answer = place(data)
            if data["type"] == 3:
                # The close appears after the fresh absence check, while the
                # stop request itself is still in flight.
                review8.turns_up(broker, tag)
            return answer

        broker.place_order = place_then_late_close
        r = await review8.place_stop(client)
        assert r.status_code == 200
        [new_stop] = broker.working_stops
        await recover(client)
        assert any("CRITICAL" in msg and tag in msg for msg in world)
        assert new_stop["status"] == 1
        assert broker.working_stops == []
        assert len([o for o in broker.of_type(2) if o["status"] in orders.ORDER_LIVE]) == 1

    async def test_two_admin_confirmations_can_only_create_one_stop(self, world):
        broker, client = await review8.lost_close()
        await age_lost_intents(6)
        phrase = order_recovery.lost_order_phrase(SYMBOL)
        first, second = await asyncio.gather(
            review8.place_stop(client, confirm=phrase),
            review8.place_stop(client, confirm=phrase),
        )
        assert sorted([first.status_code, second.status_code]) == [200, 409]
        assert len(review8.stops_sent(broker)) == 1
        assert len(broker.working_stops) == 1

    async def test_wait_survives_a_process_restart(self, world):
        broker, _old_client = await review8.lost_close()
        await age_lost_intents(2)
        restarted = client_for(broker)
        await order_recovery.resolve_orders({ACCOUNT_ID: restarted}, "restart during wait")
        before = len(broker.sent)
        too_early = await review8.place_stop(restarted)
        assert too_early.status_code == 409 and len(broker.sent) == before
        await age_lost_intents(6)
        allowed = await review8.place_stop(restarted)
        assert allowed.status_code == 200
        assert len(broker.sent) == before + 1

    async def test_partial_position_stop_is_exactly_current_fyers_quantity(self, world):
        broker, client = await review8.lost_close()
        await age_lost_intents(6)
        broker.net[SYMBOL] = 5
        async with get_async_session() as session:
            await session.execute(text(
                "UPDATE positions SET quantity = 5 WHERE status = 'OPEN'"))
            await session.commit()
        r = await review8.place_stop(client, quantity=5)
        assert r.status_code == 200
        [stop] = review8.stops_sent(broker)
        assert (stop["qty"], broker.net[SYMBOL]) == (5, 5)

    async def test_app_clock_jump_does_not_satisfy_the_persisted_wait(
            self, world, monkeypatch):
        broker, client = await review8.lost_close()
        class JumpedDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.now(tz) + timedelta(minutes=10)
        monkeypatch.setattr(orders, "datetime", JumpedDateTime)
        before = len(broker.sent)
        r = await review8.place_stop(client)
        assert r.status_code == 409 and len(broker.sent) == before

    async def test_wait_starts_at_journaled_send_not_intent_creation(self, world):
        broker = FakeBroker("lost_before")
        broker.net[SYMBOL] = 10
        client = client_for(broker)
        await add_position(sl_order_id=None)
        [position] = await positions()
        tag = await orders.prepare(ACCOUNT_ID, {**MARKET, "side": -1}, orders.CLOSE,
                                   position_id=position.id)
        async with get_async_session() as session:
            await session.execute(text(
                "UPDATE order_intents SET created_at = NOW() - INTERVAL '6 minutes' "
                "WHERE tag = :tag"), {"tag": tag})
            await session.commit()
        attempt = await orders.send(client, ACCOUNT_ID, {**MARKET, "side": -1},
                                    orders.CLOSE, tag=tag, prepared=True)
        assert attempt.unknown
        assert (await user_resolves(client, "never_arrived")).status_code == 200
        line = next(line for line in orders._journal_file().read_text().splitlines()
                    if line.startswith(f"SEND {tag} "))
        journal_sent_at = datetime.fromisoformat(line.split()[2])
        intent = await orders.store.get(tag)
        assert intent.created_at < journal_sent_at - timedelta(minutes=5)
        before = len(broker.sent)
        r = await review8.place_stop(client)
        assert r.status_code == 409 and len(broker.sent) == before


class TestCancelUnconfirmedIsUnknownEverywhere:
    async def test_banner_marks_cancel_unconfirmed_as_unresolved(self, world):
        _broker, client, _stop, intent = await unconfirmed_cancel()
        [row] = (await review8.api("GET", "/orders/unprotected", client=client)
                 ).json()["positions"]
        assert "unresolved order" in row["warning"]
        listed = (await review8.api("GET", "/orders/unresolved", client=client)
                  ).json()["orders"]
        assert intent.tag in [item["tag"] for item in listed]

    async def test_resolve_endpoint_accepts_cancel_unconfirmed_like_unknown(self, world):
        _broker, client, _stop, intent = await unconfirmed_cancel()
        response = await review8.api("POST", f"/orders/{intent.tag}/resolve", client=client,
                                     outcome="not_filled", confirm="I CHECKED FYERS")
        assert response.status_code == 200

    async def test_cancel_unconfirmed_blocks_replacement_orders(self, world):
        broker, client, _stop, _intent = await unconfirmed_cancel()
        before = len(broker.sent)
        response = await orders.send(
            client, ACCOUNT_ID,
            {"symbol": SYMBOL, "qty": 10, "type": 3, "side": -1,
             "stopPrice": 98.0, "productType": "INTRADAY"}, orders.STOP_LOSS)
        assert not response.success and len(broker.sent) == before

    async def test_cancel_unconfirmed_stop_cannot_be_modified(self, world):
        broker, client, stop, _intent = await unconfirmed_cancel()
        response = await orders.modify_stop(client, ACCOUNT_ID, stop["id"], 99.0)
        assert not response.success and response.status == "not_sent"
        assert broker.modified == []

