"""An accepted stop whose cancel FYERS never confirmed is in doubt like an UNKNOWN
order: the manual order route and the close's settling must not treat it as the
position's healthy standing stop (REVIEW_9)."""

import pytest

from backend.database import get_async_session
from backend.services import order_recovery, orders
from tests.market_sim import ACCOUNT_ID
from tests.test_order_safety import positions, world  # noqa: F401  (fixture)
from tests.test_review8_never_arrived import api
from tests.test_review9_live import alerts, unconfirmed_cancel  # noqa: F401

pytestmark = pytest.mark.database


@pytest.mark.parametrize("word", ["close", "stop"])
async def test_manual_order_is_refused_beside_an_in_doubt_standing_stop(world, word):
    broker, client, stop, _intent = await unconfirmed_cancel()
    [p] = [p for p in await positions() if p.status == "OPEN"]
    before = len(broker.sent)
    r = await api("POST", f"/orders/positions/{p.id}/{word}", client=client,
                  confirm=f"{word.upper()} SIM", quantity=10)
    assert r.status_code == 409 and len(broker.sent) == before
    assert "aren't finished" in r.json()["detail"]


async def test_closing_settles_an_in_doubt_standing_stop_instead_of_trusting_it(world):
    broker, client, stop, intent = await unconfirmed_cancel()
    [p] = [p for p in await positions() if p.status == "OPEN"]
    assert p.sl_order_id == stop["id"]
    async with get_async_session() as session:
        await order_recovery.settle_position_exits(client, p, session)
        await session.commit()
    # FYERS shows the stop working after all: the doubt is settled, by looking.
    again = await orders.store.by_order_id(ACCOUNT_ID, stop["id"])
    assert not again.in_doubt
