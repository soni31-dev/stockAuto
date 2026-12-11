"""Turning live trading on needs the admin user and an explicit confirmation."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import ASGITransport, AsyncClient

from backend.api.auth import create_access_token
from backend.api.dependencies import get_db
from backend.main import app

URL = "/api/v1/paper-trading/toggle-live"
CONFIRM = {"confirm": "ENABLE LIVE TRADING"}


@pytest.fixture
def db():
    session = MagicMock()
    session.execute = AsyncMock(return_value=MagicMock(scalar=lambda: "false"))
    session.commit = AsyncMock()

    async def override():
        yield session

    app.dependency_overrides[get_db] = override
    yield session
    app.dependency_overrides.clear()


async def _post(user, json=None, url=URL, method="POST"):
    headers = {"Authorization": f"Bearer {create_access_token({'sub': user})}"} if user else {}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as ac:
        return await ac.request(method, url, json=json, headers=headers)


async def test_anonymous_refused(db):
    assert (await _post(None, CONFIRM)).status_code in (401, 403)


async def test_non_admin_refused(db):
    assert (await _post("viewer", CONFIRM)).status_code == 403
    db.commit.assert_not_called()


@pytest.mark.parametrize("body", [None, {}, {"confirm": "yes"}])
async def test_enable_needs_confirmation(db, body):
    assert (await _post("admin", body)).status_code == 400
    db.commit.assert_not_called()


async def test_admin_with_confirmation_enables_and_is_audited(db):
    r = await _post("admin", CONFIRM)
    assert r.status_code == 200 and r.json()["live_trading_enabled"] is True
    entry = db.add.call_args.args[0]
    assert entry.event_type == "LIVE_TRADING_TOGGLED" and "admin" in entry.decision_reasoning


async def test_disabling_needs_no_confirmation(db):
    db.execute.return_value = MagicMock(scalar=lambda: "true")
    r = await _post("admin")
    assert r.status_code == 200 and r.json()["live_trading_enabled"] is False


async def test_generic_config_route_cannot_enable_live(db):
    param = MagicMock(parameter_name="live_trading_enabled", data_type="bool",
                      is_editable=True, parameter_value="false")
    db.execute.return_value = MagicMock(scalar_one_or_none=lambda: param)
    r = await _post("admin", {"parameters": [
        {"parameter_name": "live_trading_enabled", "parameter_value": "true"}]},
        url="/api/v1/config", method="PUT")
    assert r.status_code == 403
    assert param.parameter_value == "false"
