"""Adversarial regressions found while reviewing fe035b1.

Both tests fail on that revision and use only trapped network calls or a fake
broker; neither can reach FYERS.
"""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
import socket

import pytest

from backend.core.config import get_settings
from backend.services import orders
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID

pytestmark = pytest.mark.usefixtures("long_shares_are_held")


URL = "https://api-t1.fyers.in/api/v3/orders/sync"
BODY = {"symbol": "NSE:SIM-EQ", "qty": 10, "type": 1, "side": -1,
        "limitPrice": 100, "stopPrice": 0}


def test_httpcore_direct_order_request_is_refused(monkeypatch):
    """httpcore is installed with httpx, but its direct transport is unsealed."""
    reached = []

    class TrappedNetwork(Exception):
        pass

    def trap_connect(self, address, *args, **kwargs):
        reached.append(address)
        raise TrappedNetwork(address)

    monkeypatch.setattr(socket.socket, "connect", trap_connect)
    monkeypatch.setattr(socket, "create_connection",
                        lambda address, *a, **kw: trap_connect(None, address))
    import httpcore

    try:
        httpcore.request("POST", URL, headers={"Authorization": "x:y"}, content=b"{}")
    except Exception:
        pass

    assert reached == [], f"httpcore reached the network outside orders.send: {reached}"


@pytest.mark.asyncio
async def test_rotation_does_not_archive_a_concurrent_unfinished_close(
        monkeypatch, tmp_path, order_store):
    """A send after the unfinished check must remain visible to DB-down fallback."""
    store = order_store
    settings = get_settings()
    monkeypatch.setattr(settings, "order_journal_file", str(tmp_path / "journal.txt"))
    orders._ready.add(ACCOUNT_ID)
    path = orders._journal_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    old_begin = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    path.write_bytes(orders._entry(orders._BEGIN, old_begin))

    store.in_doubt = store.unresolved
    broker = FakeBroker("lost_after")
    broker.book_up = False
    client = client_for(broker)
    raced = False

    async def check_unfinished_then_race():
        nonlocal raced
        if not raced:
            raced = True
            # The database's unfinished query has already taken its snapshot;
            # this new prepared close and its unknown send arrive afterward.
            first_tag = await orders.prepare(ACCOUNT_ID, BODY, orders.CLOSE,
                                             position_id=1)
            result = await orders.send(client, ACCOUNT_ID, dict(BODY), orders.CLOSE,
                                       tag=first_tag, prepared=True)
            assert result.unknown
        return False

    monkeypatch.setattr(store, "any_unfinished", check_unfinished_then_race)
    assert await orders.rotate_journal()

    # A pending close was archived after rotate_journal took its stale snapshot.
    tag = "prepared-close-after-db-outage"
    first = next(iter(store.rows.values()))
    store.rows[tag] = replace(first, tag=tag, status=orders.CREATED, order_id=None,
                              payload=dict(BODY), position_id=2)

    async def database_down(*args, **kwargs):
        raise OSError("database unavailable")

    monkeypatch.setattr(store, "in_doubt", database_down)
    monkeypatch.setattr(store, "attempted", database_down)
    result = await orders.send(client, ACCOUNT_ID, dict(BODY), orders.CLOSE,
                               tag=tag, prepared=True)

    assert not result.success and len(broker.sent) == 1, (
        "the archived pending close was missed; a second close was sent")

