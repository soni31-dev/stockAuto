"""The position is recorded at the price the trade book shows, however late it shows it."""

import pytest

from tests.fake_broker import FakeBroker, client_for
from tests.test_order_safety import alerts, enter, positions, world  # noqa: F401

pytestmark = pytest.mark.database


async def test_a_fill_that_shows_late_is_still_recorded_at_its_price(world):
    broker = FakeBroker(price=101)
    real, sent = broker.tradebook, []
    place = broker.place_order

    def late(data=None):        # empty for the first two reads after the entry
        if sent:
            sent[0] += 1
            if sent[0] <= 2:
                return {"s": "ok", "tradeBook": []}
        return real()

    def placed(data):
        if not sent:
            sent.append(0)
        return place(data)

    broker.tradebook, broker.place_order = late, placed
    assert (await enter(client_for(broker))).success
    [row] = await positions()
    assert (float(row.entry_price), float(row.initial_sl_distance)) == (101, 3)
