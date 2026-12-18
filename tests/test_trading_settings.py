"""Trading Settings: validation, API rules, separation and the audit log."""

import uuid
from decimal import Decimal as D
from unittest.mock import MagicMock

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from backend.api.auth import create_access_token
from backend.api.routes import trading_settings as routes
from backend.core.trading_settings import ALL_NAMES, FIELD_NAMES, InvalidSettings, parse_settings
from backend.main import app
from tests.market_sim import ACCOUNT_ID, SETTINGS, reset_db

SECOND = "22222222-2222-4222-8222-222222222222"
CONFIRM = routes.LIVE_CONFIRM_PHRASE


def errors(funds=None, **changes):
    with pytest.raises(InvalidSettings) as exc:
        parse_settings({**SETTINGS, **changes}, funds)
    return exc.value.errors


class TestValidation:
    def test_valid(self):
        s = parse_settings(SETTINGS)
        assert s.total_capital == 30000 and s.max_open_positions == 3

    @pytest.mark.parametrize("field", FIELD_NAMES)
    @pytest.mark.parametrize("bad", [None, "", "abc", "nan", "inf", -1])
    def test_every_field_needs_a_sensible_number(self, field, bad):
        assert field in errors(**{field: bad})

    @pytest.mark.parametrize("field", FIELD_NAMES)
    def test_every_field_is_required(self, field):
        with pytest.raises(InvalidSettings) as exc:
            parse_settings({k: v for k, v in SETTINGS.items() if k != field})
        assert field in exc.value.errors

    @pytest.mark.parametrize("field", [f for f in FIELD_NAMES if f != "confidence_threshold"])
    def test_zero_is_not_allowed(self, field):
        assert field in errors(**{field: 0})

    @pytest.mark.parametrize("value,ok", [(-1, False), (0, True), (100, True), (101, False)])
    def test_confidence_range(self, value, ok):
        if ok:
            assert parse_settings({**SETTINGS, "confidence_threshold": value})
        else:
            assert "confidence_threshold" in errors(confidence_threshold=value)

    @pytest.mark.parametrize("field,limit_ok,over", [
        ("max_capital_per_trade", 30000, 30001),   # <= total capital
        ("min_trade_value", 10000, 10001),         # <= max per trade
        ("daily_loss_limit", 29999, 30000),        # <  total capital
        ("max_risk_per_trade", 1000, 1001),        # <= daily loss limit
    ])
    def test_relationships(self, field, limit_ok, over):
        assert parse_settings({**SETTINGS, field: limit_ok})
        assert field in errors(**{field: over})

    @pytest.mark.parametrize("field", ["max_open_positions", "max_trades_per_day", "confidence_threshold"])
    def test_whole_numbers(self, field):
        assert "whole number" in errors(**{field: "2.5"})[field]

    def test_every_problem_is_reported_at_once(self):
        assert set(errors(total_capital=-1, min_net_rr="x", max_open_positions=0)) >= {
            "total_capital", "min_net_rr", "max_open_positions"}

    def test_message_is_clear(self):
        assert errors(max_capital_per_trade=40000)["max_capital_per_trade"] == (
            "Max capital per trade (₹40,000) must be no more than total capital (₹30,000)")

    def test_capped_by_fyers_funds(self):
        assert parse_settings(SETTINGS, D(30000))
        assert "funds available in FYERS (₹29,999.99)" in errors(D("29999.99"))["total_capital"]


# ---------------------------------------------------------------------------


@pytest.fixture
async def db(monkeypatch):
    """Two accounts, no settings. FYERS reports 50,000 available."""
    # These tests make more than 100 requests a minute.
    monkeypatch.setattr("backend.api.middleware.rate_limit.get_rate_limiter", lambda: MagicMock(
        is_allowed=lambda ip: True, get_remaining=lambda ip: 99, max_requests=100))
    from backend.database import close_engine, get_async_session
    await reset_db(settings=None)
    async with get_async_session() as s:
        await s.execute(text(
            "INSERT INTO accounts (id, account_name, broker) VALUES (:i, 'sim2', 'fyers') "
            "ON CONFLICT DO NOTHING"), {"i": SECOND})
        await s.commit()
    manager = MagicMock()
    manager._fyers_model.funds.return_value = {
        "s": "ok", "fund_limit": [{"id": 1, "equityAmount": 99999}, {"id": 10, "equityAmount": 50000}]}
    auth = MagicMock(_managers={ACCOUNT_ID: manager, SECOND: manager})
    monkeypatch.setattr("backend.services.account_auth_manager.get_account_auth_manager", lambda: auth)
    yield manager
    async with get_async_session() as s:
        await s.execute(text("DELETE FROM accounts WHERE id = :i"), {"i": SECOND})
        await s.commit()
    await close_engine()


async def call(method, path="", json=None, user="admin"):
    headers = {"Authorization": f"Bearer {create_access_token({'sub': user})}"} if user else {}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as ac:
        return await ac.request(method, f"/api/v1/trading-settings{path}", json=json, headers=headers)


async def save(mode="PAPER", account=ACCOUNT_ID, user="admin", confirm=None, **changes):
    return await call("PUT", f"/{account}/{mode}",
                      {"values": {**SETTINGS, **changes}, "confirm": confirm}, user)


async def profiles():
    data = (await call("GET")).json()
    return {a["account_id"]: a for a in data["accounts"]}


@pytest.mark.database
class TestApi:
    async def test_needs_login(self, db):
        assert (await call("GET", user=None)).status_code in (401, 403)
        assert (await save(user=None)).status_code in (401, 403)

    async def test_starts_empty_and_saves(self, db):
        assert (await profiles())[ACCOUNT_ID]["paper"] is None
        assert (await save()).status_code == 200
        assert (await profiles())[ACCOUNT_ID]["paper"]["total_capital"] == 30000

    async def test_invalid_is_refused_with_field_errors_and_not_saved(self, db):
        await save()
        r = await save(total_capital=5000)
        assert r.status_code == 422
        assert "max_capital_per_trade" in r.json()["detail"]["errors"]
        assert (await profiles())[ACCOUNT_ID]["paper"]["total_capital"] == 30000

    async def test_paper_and_live_are_separate(self, db):
        await save("PAPER")
        await save("LIVE", confirm=CONFIRM, total_capital=20000)
        mine = (await profiles())[ACCOUNT_ID]
        assert (mine["paper"]["total_capital"], mine["live"]["total_capital"]) == (30000, 20000)

    async def test_accounts_are_separate(self, db):
        await save(account=ACCOUNT_ID)
        await save(account=SECOND, total_capital=99000)
        all_ = await profiles()
        assert all_[ACCOUNT_ID]["paper"]["total_capital"] == 30000
        assert all_[SECOND]["paper"]["total_capital"] == 99000
        assert all_[SECOND]["live"] is None

    @pytest.mark.parametrize("account", ["nope", str(uuid.uuid4())])
    async def test_unknown_account(self, db, account):
        assert (await save(account=account)).status_code == 404

    async def test_unknown_mode(self, db):
        assert (await save("DEMO")).status_code == 404


@pytest.mark.database
class TestLiveProfile:
    async def test_non_admin_refused_but_may_edit_paper(self, db):
        assert (await save("LIVE", user="viewer", confirm=CONFIRM)).status_code == 403
        assert (await save("PAPER", user="viewer")).status_code == 200

    @pytest.mark.parametrize("confirm", [None, "yes"])
    async def test_needs_confirmation(self, db, confirm):
        assert (await save("LIVE", confirm=confirm)).status_code == 400
        assert (await profiles())[ACCOUNT_ID]["live"] is None

    @pytest.mark.parametrize("capital,status", [(50000, 200), (50001, 422)])
    async def test_capped_by_available_funds(self, db, capital, status):
        r = await save("LIVE", confirm=CONFIRM, total_capital=capital)
        assert r.status_code == status
        if status == 422:
            assert "funds available in FYERS" in r.json()["detail"]["errors"]["total_capital"]

    async def test_paper_is_not_capped(self, db):
        assert (await save("PAPER", total_capital=10_00_000)).status_code == 200

    @pytest.mark.parametrize("funds", [
        {"s": "error", "message": "token expired"}, {"s": "ok", "fund_limit": []}])
    async def test_unknown_funds_block_saving(self, db, funds):
        db._fyers_model.funds.return_value = funds
        assert (await save("LIVE", confirm=CONFIRM)).status_code == 503
        assert (await profiles())[ACCOUNT_ID]["live"] is None

    async def test_available_funds_are_shown(self, db):
        assert (await profiles())[ACCOUNT_ID]["available_funds"] == 50000


@pytest.mark.database
class TestAudit:
    async def _log(self, account=ACCOUNT_ID):
        return (await call("GET", f"/{account}/audit")).json()["changes"]

    async def test_records_who_when_old_and_new(self, db):
        await save()
        assert len(await self._log()) == len(ALL_NAMES)      # first save: all, from nothing
        assert all(c["old_value"] is None for c in await self._log())

        await save(user="viewer", total_capital=40000, confidence_threshold=75)
        newest = {c["field"]: c for c in (await self._log())[:2]}
        assert set(newest) == {"total_capital", "confidence_threshold"}
        change = newest["total_capital"]
        assert D(change["old_value"]) == 30000 and D(change["new_value"]) == 40000
        assert change["changed_by"] == "viewer" and change["mode"] == "PAPER"
        assert change["changed_at"]

    async def test_saving_without_changes_logs_nothing(self, db):
        await save()
        before = len(await self._log())
        await save()
        assert len(await self._log()) == before

    async def test_refused_saves_log_nothing(self, db):
        await save(total_capital=1)
        await save("LIVE", user="viewer", confirm=CONFIRM)
        assert await self._log() == []

    async def test_accounts_have_their_own_log(self, db):
        await save()
        assert await self._log(SECOND) == []


@pytest.mark.database
async def test_database_refuses_inconsistent_settings_too(db):
    from sqlalchemy.exc import IntegrityError
    from backend.database import get_async_session
    await save()
    with pytest.raises(IntegrityError):
        async with get_async_session() as s:
            await s.execute(text("UPDATE trading_settings SET daily_loss_limit = 50000"))
