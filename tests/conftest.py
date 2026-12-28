"""
Pytest configuration and shared fixtures.

The suite never reads config/.env. Settings come from config/.env.test
(dummy values, local *_test database), applied here at import time — before
any backend module is imported — and override whatever the shell exports.
Set TEST_DATABASE_URL to use a different local test database.
"""

import os
import socket
import sys
from pathlib import Path

# Plain `pytest` (unlike `python -m pytest`) doesn't put the repo root on the path.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import asyncpg
import pytest
import pytest_asyncio
from dotenv import dotenv_values

from tests.safety import UnsafeTestEnvironment, check_safe, env_from_url

_ENV_TEST = Path(__file__).resolve().parents[1] / "config" / ".env.test"


def _apply_test_environment() -> None:
    if not _ENV_TEST.exists():
        pytest.exit(f"{_ENV_TEST} is missing; refusing to run", returncode=3)
    os.environ["APP_ENV_FILE"] = str(_ENV_TEST)
    os.environ.update({k: v or "" for k, v in dotenv_values(_ENV_TEST).items()})
    if os.environ.get("TEST_DATABASE_URL"):
        os.environ.update(env_from_url(os.environ["TEST_DATABASE_URL"]))
    try:
        check_safe(os.environ)
    except UnsafeTestEnvironment as exc:
        pytest.exit(f"Refusing to run tests against real settings: {exc}", returncode=3)


_apply_test_environment()


def _test_database_reachable() -> bool:
    try:
        with socket.create_connection(
            (os.environ["DB_HOST"], int(os.environ["DB_PORT"])), timeout=1
        ):
            pass
    except OSError:
        return False

    import asyncio

    async def probe():
        conn = await asyncpg.connect(
            host=os.environ["DB_HOST"], port=int(os.environ["DB_PORT"]),
            database=os.environ["DB_NAME"], user=os.environ["DB_USER"],
            password=os.environ["DB_PASSWORD"], timeout=3,
        )
        try:
            return await conn.fetchval("SELECT to_regclass('system_config')") is not None
        finally:
            await conn.close()

    try:
        return asyncio.run(probe())
    except Exception:
        return False


def pytest_collection_modifyitems(items):
    """Skip database tests when the local test database isn't there."""
    db_items = [i for i in items if i.get_closest_marker("database")]
    if db_items and not _test_database_reachable():
        skip = pytest.mark.skip(
            reason="test database not available (see scripts/create_test_db.sh)")
        for item in db_items:
            item.add_marker(skip)
    elif db_items:
        hold_test_database()


# One test run per database at a time. The tests empty and refill its tables
# (reset_db), so a second run on the same database — another pytest, or the
# smoke server — makes both fail at random: one run's reset deletes the other's
# positions mid-test. Held until the process ends.
_db_holder: tuple | None = None


def hold_test_database() -> None:
    """Take the database for this process, or stop with a clear message."""
    global _db_holder
    if _db_holder is not None:
        return
    import asyncio
    loop = asyncio.new_event_loop()

    async def take():
        conn = await asyncpg.connect(
            host=os.environ["DB_HOST"], port=int(os.environ["DB_PORT"]),
            database=os.environ["DB_NAME"], user=os.environ["DB_USER"],
            password=os.environ.get("DB_PASSWORD") or None, timeout=5)
        got = await conn.fetchval(
            "SELECT pg_try_advisory_lock(hashtext('stock-automation-tests:' "
            "|| current_database()))")
        if not got:
            await conn.close()
            return None
        return conn

    conn = loop.run_until_complete(take())
    if conn is None:
        loop.close()
        pytest.exit(
            f"Another test run (pytest or the smoke server) is using the test database "
            f"{os.environ['DB_NAME']}. Wait for it to finish, or give this run its own "
            f"database with TEST_DATABASE_URL.", returncode=3)
    _db_holder = (loop, conn)


def pytest_unconfigure(config):
    global _db_holder
    if _db_holder is not None:
        loop, conn = _db_holder
        _db_holder = None
        loop.run_until_complete(conn.close())
        loop.close()


@pytest.fixture(scope="session", autouse=True)
def refuse_real_settings():
    """Re-check once backend is imported: the resolved Settings are what count."""
    from backend.core.config import get_settings
    s = get_settings()
    check_safe({
        "ENVIRONMENT": s.environment, "DB_HOST": s.db_host, "DB_NAME": s.db_name,
        "FYERS_SECRET_KEY": s.fyers_secret_key,
        "ZERODHA_API_SECRET": s.zerodha_api_secret,
        "TELEGRAM_BOT_TOKEN": s.telegram_bot_token,
        "DISCORD_WEBHOOK_URL": s.discord_webhook_url,
    })


@pytest.fixture(autouse=True)
def clean_process_state(monkeypatch, tmp_path):
    """Every test starts like a new process: nothing left from the one before.

    In particular the API's 100-requests-a-minute limiter, which counts all
    the tests' requests as one client's and used to refuse the later ones.
    """
    from backend import database
    from backend.core import kill_switch, security, tick_size
    from backend.core.config import get_settings
    from backend.services import (
        account_auth_manager, critical_alert, fyers_rate_limiter, loss_limit, order_recovery,
        orders)

    monkeypatch.setattr(security, "_rate_limiter", security.RateLimiter(
        max_requests=security._rate_limiter.max_requests,
        window_seconds=security._rate_limiter.window_seconds))
    monkeypatch.setattr(fyers_rate_limiter, "_limiters", {})
    monkeypatch.setattr(critical_alert, "_last_sent", {})
    monkeypatch.setattr(loss_limit, "_marks", {})
    monkeypatch.setattr(loss_limit, "_outside_read", {})
    monkeypatch.setattr(orders, "_sent", set())
    monkeypatch.setattr(orders, "_in_progress", set())
    monkeypatch.setattr(orders, "_journal_damage_reported", False)
    monkeypatch.setattr(order_recovery, "_unprotected_alerted", {})
    monkeypatch.setattr(get_settings(), "order_journal_file", str(tmp_path / "journal.txt"))
    monkeypatch.setattr(kill_switch, "_kill_switch_instance", None)
    monkeypatch.setattr(account_auth_manager, "_account_auth_manager", None)
    # So do asyncio locks, once contended: one left bound to an earlier test's
    # loop fails the next test that has to wait for it.
    import asyncio
    from backend.api.routes import paper_trading
    monkeypatch.setattr(paper_trading, "_position_lock", asyncio.Lock())
    monkeypatch.setattr(paper_trading, "_scan_lock", asyncio.Lock())
    # A database engine belongs to the event loop (i.e. the test) that made it.
    monkeypatch.setattr(database, "_engine", None)
    monkeypatch.setattr(database, "_async_session_factory", None)
    yield
    if database._engine is not None:
        database._engine.sync_engine.dispose(close=False)
    if "backend.main" in sys.modules:
        sys.modules["backend.main"].app.dependency_overrides.clear()
    tick_size.set_ticks({})


@pytest.fixture(autouse=True)
def order_store(request, monkeypatch, clean_process_state):
    """Order tracking without a database, and without waiting."""
    from backend.services import orders
    monkeypatch.setattr(orders, "_LOOK_UP_DELAYS", (0, 0, 0))
    monkeypatch.setattr(orders, "_CANCEL_POLL_SECONDS", 0)
    from backend.core.config import get_settings
    monkeypatch.setattr(get_settings(), "order_cancel_confirm_seconds", 0)
    monkeypatch.setattr(orders, "_POLL_SECONDS", 0.001)
    monkeypatch.setattr(orders, "_LOOK_UP_SECONDS", 0.02)

    class Everyone(set):        # every account has been reconciled
        def __contains__(self, account_id):
            return True

    monkeypatch.setattr(orders, "_ready", Everyone())
    if request.node.get_closest_marker("database"):
        return orders.store
    from tests.memory_orders import MemoryIntentStore
    store = MemoryIntentStore()
    monkeypatch.setattr(orders, "store", store)
    # With no database there are no saved switches to read: the kill switches are
    # this process's, and the dashboard's live switch stands in as on.
    from unittest.mock import AsyncMock
    from backend.core import kill_switch
    from backend.services import trading_account
    monkeypatch.setattr(kill_switch, "refresh_switches", AsyncMock())
    monkeypatch.setattr(trading_account, "is_live_mode", AsyncMock(return_value=True))
    return store


@pytest.fixture
def temp_env_file(tmp_path):
    """Create a temporary .env file for testing."""
    env_content = """
DB_HOST=localhost
DB_PORT=5432
DB_NAME=test_db
DB_USER=test_user
DB_PASSWORD=test_pass
FERNET_KEY=test_key_12345678901234567890123456789012
ENVIRONMENT=development
"""
    env_file = tmp_path / ".env"
    env_file.write_text(env_content)
    return env_file


@pytest_asyncio.fixture
async def db_connection():
    """Async database connection fixture for tests."""
    conn = await asyncpg.connect(
        host=os.environ.get("DB_HOST", "localhost"),
        port=int(os.environ.get("DB_PORT", "5432")),
        database=os.environ.get("DB_NAME", "stock_automation"),
        user=os.environ.get("DB_USER", "trading_user"),
        password=os.environ.get("DB_PASSWORD", "test_password_only"),
    )
    yield conn
    await conn.close()

@pytest.fixture
def as_if_through_orders(monkeypatch):
    """For unit tests of FyersAuthManager's own order wrappers (place_order,
    modify_order, cancel_order): run them as orders.send / cancel / modify_stop
    do, with the order gate open. In the app only those three can open it.

    It hands back the stand-in SDK each test assigns to ``_fyers_model``. A
    real SDK is built and kept by orders.connect_sdk and never passes here.
    """
    import weakref
    from backend.services import orders
    held = weakref.WeakKeyDictionary()
    real_hold = orders.hold_sdk

    def hold(owner, model):
        held[owner] = model
        real_hold(owner, model)
    monkeypatch.setattr(orders, "hold_sdk", hold)
    monkeypatch.setattr(orders, "order_sdk", lambda owner: held.get(owner))


@pytest.fixture
def holdings_are_ours(monkeypatch):
    """For tests whose holdings are the app's own but are seeded straight into the fake
    broker, with no tagged fill behind them. What FYERS shows held counts as ours; with
    the trade book unreadable there is still no proof. The real rule (only tagged fills)
    is tested in tests/acceptance/v1_core/test_tagged_fills.py."""
    from backend.services import orders
    real = orders.owned

    async def owned(client, account_id, symbol):
        try:
            trades = client._fyers_model.tradebook()
            readable = isinstance(trades, dict) and trades.get("s") == "ok"
        except Exception:
            readable = False
        if not readable:
            return None
        net = (orders.positions_net(client) or {}).get(symbol)
        return net if net else await real(client, account_id, symbol)

    monkeypatch.setattr(orders, "owned", owned)
    # Likewise a seeded stop with no record behind it is the app's. One FYERS shows as
    # placed by hand is not.
    known = orders._is_our_order

    async def is_our_order(client, account_id, order_id):
        if await known(client, account_id, order_id):
            return True
        try:
            rows = client._fyers_model.orderbook().get("orderBook") or []
        except Exception:
            rows = []
        row = next((o for o in rows if str(o.get("id")) == str(order_id)), {})
        return row.get("orderTag") != "2:Untagged"

    monkeypatch.setattr(orders, "_is_our_order", is_our_order)


@pytest.fixture
def long_shares_are_held(monkeypatch):
    """For tests about the journal and in-doubt orders, whose stops and closes sell shares
    that no test ever bought: the app holds enough, whatever the books show."""
    from backend.services import orders

    async def owned(client, account_id, symbol):
        return 1000

    monkeypatch.setattr(orders, "owned", owned)
