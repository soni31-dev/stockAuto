"""Decisions 1 and 2. Only a supervised execution process may mutate broker state."""

import asyncio
from configparser import ConfigParser
from copy import deepcopy
import json
from pathlib import Path
import shlex
import subprocess
import sys
from unittest.mock import Mock

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
import pytest

from backend.api.auth import create_access_token
from backend.api.routes import paper_trading as pt
from backend.core.config import get_settings
from backend.database import close_engine, get_async_session
from backend.main import app
from backend.services import orders
from backend.services.account_auth_manager import get_account_auth_manager
from tests.acceptance.v1_core.test_protection import restart  # noqa: F401
from tests.fake_broker import FakeBroker, client_for
from tests.market_sim import ACCOUNT_ID
from tests.test_order_paths_e2e import through_orders  # noqa: F401
from tests.test_order_safety import MARKET, SYMBOL, enter, positions

ROOT = Path(__file__).resolve().parents[3]


def test_one_supervised_execution_service():
    """The deployed systemd configuration must launch a restartable worker apart from HTTP."""
    workers = []
    for path in (ROOT / "deployment").glob("*.service"):
        unit = ConfigParser(interpolation=None, strict=False)
        unit.read(path)
        command = unit.get("Service", "ExecStart", fallback="")
        if "uvicorn" in command or "backend.main:app" in command:
            continue
        args = shlex.split(command)
        if any("worker" in arg.lower() or "execution" in arg.lower() for arg in args):
            workers.append((command, unit.get("Service", "Restart", fallback="no")))
    assert len(workers) == 1, f"expected one supervised execution service, found {workers}"
    command, restart_policy = workers[0]
    assert restart_policy in {"always", "on-failure"}
    args = shlex.split(command.replace("--workers=", "--workers "))
    if "--workers" in args:
        assert args[args.index("--workers") + 1] == "1"


async def post(path, body, user="admin"):
    headers = {"Authorization": f"Bearer {create_access_token({'sub': user})}"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        return await http.post("/api/v1" + path, headers=headers, json=body)


@pytest.mark.database
@pytest.mark.parametrize("action", ["test", "test_off", "close", "scan"])
async def test_http_only_queues(action, open_pair, through_orders):
    """A valid admin request must be accepted without executing even in a background task."""
    broker = await open_pair(104)
    client = pt._get_all_fyers_clients()[ACCOUNT_ID]
    get_account_auth_manager()._managers[ACCOUNT_ID] = client
    [position] = await positions()
    if action == "test_off":
        async with get_async_session() as db:
            await pt.toggle_live_trading(username="admin", db=db)
    path, body = {
        "test": ("/orders/live-test", dict(account_id=ACCOUNT_ID, symbol="NSE:OTHER-EQ",
                                           confirm="BUY 1 OTHER")),
        "close": (f"/orders/positions/{position.id}/close", dict(quantity=100, confirm="CLOSE SIM")),
        "scan": ("/paper-trading/run-scan", {}),
    }["test" if action == "test_off" else action]
    for calls in through_orders.values():
        calls.clear()
    before = deepcopy((broker.orders, broker.net, broker.sent, broker.modified))
    broker.cancel_order = Mock(wraps=broker.cancel_order)
    response = await post(path, body)
    assert not any(through_orders.values()), f"API process entered order path: {through_orders}"
    assert before == (broker.orders, broker.net, broker.sent, broker.modified)
    broker.cancel_order.assert_not_called()
    assert response.status_code in (200, 202), response.text
    ack = response.json()
    assert response.status_code == 202 or ack.get("queued") or ack.get("status") == "queued", ack


@pytest.mark.database
@pytest.mark.parametrize("live_on", [True, False])
async def test_one_share_exception_requires_admin(live_enabled, live_on):
    """An authenticated non-admin may neither enqueue nor execute the one-share exception."""
    if not live_on:
        async with get_async_session() as db:
            await pt.toggle_live_trading(username="admin", db=db)
    broker = FakeBroker()
    get_account_auth_manager()._managers[ACCOUNT_ID] = client_for(broker)
    response = await post("/orders/live-test", dict(account_id=ACCOUNT_ID, symbol=SYMBOL,
                                                   confirm="BUY 1 SIM"), user="viewer")
    assert response.status_code == 403 and not broker.sent


async def _other_process():
    """Fresh interpreter with the same SQL records and a copy of the worker’s fake FYERS book."""
    snapshot = json.load(sys.stdin)
    get_settings().order_journal_file = snapshot["journal"]
    broker = FakeBroker()
    broker.orders, broker.net = snapshot["orders"], snapshot["net"]
    broker.cancel_order = Mock(wraps=broker.cancel_order)
    client = client_for(broker)
    stop = broker.working_stops[0]["id"]
    for attempt in (
        orders.modify_stop(client, ACCOUNT_ID, stop, 99),
        orders.cancel(client, ACCOUNT_ID, stop, "second process"),
        orders.send(client, ACCOUNT_ID, dict(MARKET, symbol="NSE:OTHER-EQ"), orders.ENTRY),
    ):
        try:
            await attempt
        except PermissionError:
            pass
    await close_engine()
    print(json.dumps([len(broker.modified), broker.cancel_order.call_count, len(broker.sent)]))


@pytest.mark.database
async def test_second_process_cannot_execute(restart, live_enabled, tmp_path):
    """Boot the job owner, then try all three mutations in another OS process without its lease."""
    broker = FakeBroker()
    client = client_for(broker)
    get_account_auth_manager()._managers[ACCOUNT_ID] = client
    owner = FastAPI()
    async with restart(owner):
        assert owner.state.orchestrator._scheduler.running
        assert (await enter(client)).success
        snapshot = dict(orders=broker.orders, net=broker.net, journal=str(tmp_path / "other.log"))
        # Load the repository's test-only settings and safety checks before importing backend.
        code = ("from tests import conftest; import asyncio; "
                "from tests.acceptance.v1_core.test_execution import _other_process; "
                "asyncio.run(_other_process())")
        child = await asyncio.to_thread(
            subprocess.run, [sys.executable, "-c", code], cwd=ROOT, text=True,
            input=json.dumps(snapshot), capture_output=True, timeout=30, check=True)
        mutations = json.loads(child.stdout.splitlines()[-1])
        assert mutations == [0, 0, 0], f"second process reached modify, cancel, send: {mutations}"


@pytest.mark.database
async def test_web_startup_cannot_send_recovery_orders(restart, live_enabled, through_orders, monkeypatch):
    """Give web startup a real unresolved entry. Recovery orders belong to the worker alone."""
    broker = FakeBroker("lost_after")
    client = client_for(broker)
    get_account_auth_manager()._managers[ACCOUNT_ID] = client
    place = broker.place_order

    def fill_then_lose_book(data):
        response = place(data)
        broker.book_up = False
        return response

    with monkeypatch.context() as patch:
        patch.setattr(broker, "place_order", fill_then_lose_book)
        assert (await enter(client)).error_code == "ENTRY_UNKNOWN"
    broker.book_up = True
    for calls in through_orders.values():
        calls.clear()
    # The restart fixture isolates auth, scheduler ticks and the machine-wide lock.
    # Deliberately use the actual HTTP application lifespan here.
    async with app.router.lifespan_context(FastAPI()):
        assert not any(through_orders.values()), through_orders
        assert len(broker.sent) == 1 and not broker.modified
