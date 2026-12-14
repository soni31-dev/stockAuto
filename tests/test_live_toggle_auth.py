"""Turning live trading on needs the admin user and an explicit confirmation."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import ASGITransport, AsyncClient

from backend.api.auth import create_access_token
from backend.api.dependencies import get_db
from backend.main import app
from backend.services.critical_alert import deliver as real_deliver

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


@pytest.fixture(autouse=True)
def telegram(monkeypatch):
    """Telegram answers; tests of the gate make it fail."""
    from backend.services import critical_alert
    deliver = AsyncMock(return_value=True)
    monkeypatch.setattr(critical_alert, "deliver", deliver)
    return deliver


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


# --- Both switches, and alerts that arrive --------------------------------------


async def test_master_switch_off_means_live_cannot_be_enabled(db, monkeypatch, telegram):
    from backend.core.config import get_settings
    monkeypatch.setattr(get_settings(), "allow_live_trading", False)
    r = await _post("admin", CONFIRM)
    assert r.status_code == 409 and "ALLOW_LIVE_TRADING" in r.json()["detail"]
    db.commit.assert_not_called()
    telegram.assert_not_called()


async def test_no_telegram_means_live_cannot_be_enabled(db, telegram):
    telegram.return_value = False
    r = await _post("admin", CONFIRM)
    assert r.status_code == 409 and "Telegram" in r.json()["detail"]
    db.commit.assert_not_called()


async def test_enabling_sends_a_telegram_message_first(db, telegram):
    assert (await _post("admin", CONFIRM)).status_code == 200
    assert "switched ON by admin" in telegram.call_args.args[0]


@pytest.mark.parametrize("delivered", [True, False])
async def test_send_test_alert_button(delivered, telegram):
    telegram.return_value = delivered
    r = await _post("admin", url="/api/v1/system/alerts/test")
    assert r.status_code == 200 and r.json() == {"delivered": delivered}
    assert (await _post("viewer", url="/api/v1/system/alerts/test")).status_code == 403


async def test_test_alert_reports_a_telegram_failure(monkeypatch):
    """deliver() itself: True only if Telegram took the message."""
    from types import SimpleNamespace

    class Telegram:
        def __init__(self, *a):
            pass

        async def send_alert(self, m):
            if fail:
                raise RuntimeError("Unauthorized")

    monkeypatch.setattr("backend.core.config.get_settings", lambda: SimpleNamespace(
        telegram_bot_token="t", telegram_chat_id="c", discord_webhook_url=None))
    monkeypatch.setattr("backend.services.notification.TelegramAlerter", Telegram)
    fail = True
    assert await real_deliver("x") is False
    fail = False
    assert await real_deliver("x") is True
    monkeypatch.setattr("backend.core.config.get_settings", lambda: SimpleNamespace(
        telegram_bot_token="", telegram_chat_id="", discord_webhook_url=None))
    assert await real_deliver("x") is False


async def test_preflight_refuses_without_the_master_switch(monkeypatch):
    from backend.core.config import get_settings
    from backend.core.live_preflight import PreflightConfig, evaluate_preflight
    monkeypatch.setattr(get_settings(), "allow_live_trading", False)
    result = await evaluate_preflight(
        None, "acct", 99, 1.0, True, False,
        config=PreflightConfig.defaults().__class__(**{
            **PreflightConfig.defaults().__dict__, "enabled": True}))
    assert not result.allowed and result.failed_check == "LIVE_TRADING_NOT_ALLOWED"
