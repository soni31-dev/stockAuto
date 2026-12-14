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