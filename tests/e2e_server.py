"""The real API on a throwaway test database with FYERS mocked, for browser tests.

    TEST_DATABASE_URL=postgresql://.../x_test python -m tests.e2e_server

Started by frontend/playwright.smoke.config.ts. Safe by construction:
tests.conftest refuses anything but a local *_test database, FYERS is a mock
whose order methods raise, and startup (broker login, scheduler) is skipped.
"""

import tests.conftest  # noqa: F401  (first: forces the test environment)

import os
from datetime import datetime, timedelta, timezone

from passlib.context import CryptContext

USERNAME, PASSWORD = "admin", "e2e-password"
os.environ["ADMIN_USERNAME"] = USERNAME
os.environ["ADMIN_PASSWORD_HASH"] = CryptContext(schemes=["bcrypt"]).hash(PASSWORD)

from sqlalchemy import text  # noqa: E402

from backend.api.auth import create_access_token  # noqa: E402
from backend.database import get_async_session  # noqa: E402
from backend.main import app  # noqa: E402
from backend.models.paper_position import PaperPosition  # noqa: E402
from backend.models.position import Position  # noqa: E402
from backend.core.kill_switch import get_kill_switch_manager  # noqa: E402
from backend.services import account_auth_manager, critical_alert, loss_limit  # noqa: E402
from tests.market_sim import ACCOUNT_ID, SETTINGS, reset_db  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
PORT = 8123


class MockFyers:
    """Read-only market and account data."""

    quotes_up = True
    held: dict[str, int] = {}

    def funds(self):
        return {"s": "ok", "fund_limit": [
            {"id": 1, "equityAmount": 60000}, {"id": 2, "equityAmount": 10000},
            {"id": 10, "equityAmount": 50000}]}

    def quotes(self, data):
        if not MockFyers.quotes_up:
            return {"s": "error", "message": "down"}
        return {"s": "ok", "d": [{"n": s, "v": {"lp": 101.0}} for s in data["symbols"].split(",")]}

    def positions(self):
        return {"s": "ok", "netPositions": [
            {"symbol": s, "netQty": n} for s, n in MockFyers.held.items()]}

    def orderbook(self):
        return {"s": "ok", "orderBook": []}

    def tradebook(self):
        return {"s": "ok", "tradeBook": []}

    def history(self, data):
        return {"s": "ok", "candles": []}

    def __getattr__(self, name):
        raise AssertionError(f"FYERS.{name} called in a browser test")


class MockManager:
    _fyers_model = MockFyers()


async def _seed(settings: dict | None, loss: float = 0.0) -> None:
    await reset_db(settings)
    loss_limit._marks.clear()
    account_auth_manager.get_account_auth_manager()._managers = {ACCOUNT_ID: MockManager()}
    now = datetime.now(IST)

    def paper(symbol, entry, exit_price=None, **kw):
        closed = exit_price is not None
        return PaperPosition(
            owner_account_id=ACCOUNT_ID, symbol=symbol, timeframe="15M", direction="LONG",
            quantity=50, entry_price=entry, current_price=exit_price or entry * 1.01,
            stop_loss=entry * 0.98, target_price=entry * 1.04, confidence_score=78,
            pattern_name="Hammer (15M)", status="CLOSED" if closed else "OPEN",
            entry_time=now - timedelta(minutes=1), exit_time=now if closed else None,
            exit_price=exit_price, pnl=((exit_price or entry * 1.01) - entry) * 50, **kw)

    async with get_async_session() as s:
        await s.execute(text("UPDATE accounts SET is_active = TRUE, auth_status = 'connected'"))
        await s.execute(text(  # the Account Config page lists what system_config has
            "INSERT INTO system_config (parameter_name, parameter_value, data_type, category, "
            "default_value, description) VALUES ('trailing_sl_lock_pct', '50', 'float', "
            "'risk', '50', '') ON CONFLICT (parameter_name) DO NOTHING"))
        s.add(paper("NSE:SBIN-EQ", 100.0))
        s.add(paper("NSE:TCS-EQ", 100.0, 104.0, exit_reason="TARGET_2R"))
        s.add(paper("NSE:INFY-EQ", 100.0, 98.0, exit_reason="STOP_LOSS"))
        if loss:
            s.add(paper("NSE:WIPRO-EQ", 100.0, 100 - loss / 50, exit_reason="STOP_LOSS"))
        s.add(Position(  # Trade History lists live trades
            account_id=ACCOUNT_ID, symbol="NSE:IDEA-EQ", timeframe="15M", direction="LONG",
            entry_price=100, quantity=10, sl_price=98, status="CLOSED", exit_price=104, pnl=40,
            exit_reason="TARGET_2R", opened_at=now - timedelta(hours=1),
            closed_at=now, exit_time=now))
        await s.commit()


# A Telegram stand-in: what was "sent", and whether it "arrives".
TELEGRAM: dict = {"sent": [], "works": True}


async def _fake_deliver(message: str) -> bool:
    TELEGRAM["sent"].append(message)
    return TELEGRAM["works"]


critical_alert.deliver = _fake_deliver


@app.post("/__e2e/scenario/{name}")
async def scenario(name: str):
    MockFyers.quotes_up = name != "quotes-down"
    MockFyers.held = ({"NSE:SBIN-EQ": 10} if name == "no-stop" else
                      {"NSE:SBIN-EQ": 10, "NSE:TCS-EQ": 10} if name == "stops" else {})
    get_kill_switch_manager().resume_all()
    from backend.api.routes import positions as positions_route
    positions_route._broker_positions_cache.update(at=0.0, positions=[])   # new FYERS
    TELEGRAM["works"] = name != "telegram-down"
    if name in ("normal", "telegram-down"):
        await _seed(SETTINGS)
    elif name == "no-settings":
        await _seed(None)
    elif name == "loss-limit":
        await _seed(SETTINGS, loss=1400.0)
        await loss_limit.check_loss_limits()   # the real enforcement
    elif name == "unknown-order":
        await _seed(SETTINGS)
        async with get_async_session() as s:
            for tag, symbol, age in (("SAold", "NSE:SBIN-EQ", 90), ("SAnew", "NSE:TCS-EQ", 5)):
                await s.execute(text(
                    "INSERT INTO order_intents (tag, account_id, symbol, purpose, status, "
                    "payload, created_at) VALUES (:t, :a, :s, 'ENTRY', 'UNKNOWN', "
                    "'{\"qty\": 10, \"side\": 1}', NOW() - :age * INTERVAL '1 second')"),
                    {"t": tag, "a": ACCOUNT_ID, "s": symbol, "age": age})
            await s.commit()
    elif name == "no-stop":
        # A live SBIN position whose close FYERS never confirmed: no stop-loss.
        await _seed(SETTINGS)
        async with get_async_session() as s:
            s.add(Position(account_id=ACCOUNT_ID, symbol="NSE:SBIN-EQ", timeframe="15M",
                           direction="LONG", entry_price=800, quantity=10, sl_price=790,
                           status="OPEN", initial_sl_distance=10,
                           opened_at=datetime.now(timezone.utc) - timedelta(hours=1)))
            await s.execute(text(
                "INSERT INTO order_intents (tag, account_id, symbol, purpose, status, "
                "payload, created_at) VALUES ('SAclose', :a, 'NSE:SBIN-EQ', 'CLOSE', "
                "'UNKNOWN', '{\"qty\": 10, \"side\": -1}', NOW() - INTERVAL '90 seconds')"),
                {"a": ACCOUNT_ID})
            await s.commit()
    elif name == "stops":
        # Two live positions: SBIN's stop-loss FYERS accepted, TCS's in doubt.
        await _seed(SETTINGS)
        async with get_async_session() as s:
            for symbol, order_id, status in (("NSE:SBIN-EQ", "O-SBIN-SL", "ACCEPTED"),
                                             ("NSE:TCS-EQ", "O-TCS-SL", "UNKNOWN")):
                s.add(Position(account_id=ACCOUNT_ID, symbol=symbol, timeframe="15M",
                               direction="LONG", entry_price=800, quantity=10, sl_price=790,
                               sl_order_id=order_id, status="OPEN", initial_sl_distance=10,
                               opened_at=datetime.now(timezone.utc) - timedelta(hours=1)))
                await s.execute(text(
                    "INSERT INTO order_intents (tag, account_id, symbol, purpose, status, "
                    "order_id, payload, created_at) VALUES (:t, :a, :s, 'STOP_LOSS', :st, :o, "
                    "'{\"qty\": 10, \"side\": -1}', NOW() - INTERVAL '10 minutes')"),
                    {"t": "SA" + order_id.replace("-", ""), "a": ACCOUNT_ID, "s": symbol,
                     "st": status, "o": order_id})
            await s.commit()
    elif name == "quotes-down":
        await _seed(SETTINGS)
        await loss_limit.check_loss_limits()
    else:
        raise ValueError(name)
    return {"account_id": ACCOUNT_ID}


@app.get("/__e2e/token/{user}")
async def token(user: str):
    return {"token": create_access_token({"sub": user})}


if __name__ == "__main__":
    import uvicorn
    from unittest.mock import MagicMock
    # Not while a pytest run is using this database (and none starts during it).
    tests.conftest.hold_test_database()
    # Browsing every page back to back exceeds the API's 100 requests a minute.
    import backend.api.middleware.rate_limit as rate_limit
    rate_limit.get_rate_limiter = lambda: MagicMock(
        is_allowed=lambda ip: True, get_remaining=lambda ip: 99, max_requests=100)
    uvicorn.run(app, host="127.0.0.1", port=PORT, lifespan="off", log_level="warning")
