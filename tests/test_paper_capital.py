"""An unavailable paper_capital is loud and stops entries; it is never guessed."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import ASGITransport, AsyncClient

from backend.api.dependencies import get_current_user, get_db
from backend.api.routes import paper_trading as pt
from backend.main import app
from backend.models.paper_position import PaperPosition


@pytest.fixture
def alerts(monkeypatch):
    sent = []

    async def alert(key, message):
        sent.append(message)

    monkeypatch.setattr(pt, "send_critical_alert", alert)
    return sent


def _db(value=None, error=None):
    return MagicMock(execute=AsyncMock(
        return_value=MagicMock(scalar=lambda: value), side_effect=error))


async def test_valid_value(alerts):
    assert await pt._load_paper_capital(_db("500000")) == 500000.0
    assert alerts == []


@pytest.mark.parametrize("value", [None, "", "abc", "0", "-5", "nan", "inf"])
async def test_unusable_value_alerts_and_raises(alerts, value):
    with pytest.raises(pt.PaperCapitalUnavailable):
        await pt._load_paper_capital(_db(value))
    assert len(alerts) == 1 and "paper_capital" in alerts[0]


async def test_database_error_alerts_and_raises(alerts):
    with pytest.raises(pt.PaperCapitalUnavailable):
        await pt._load_paper_capital(_db(error=RuntimeError("db down")))
    assert "db down" in alerts[0]


@pytest.mark.parametrize("path", ["by-day", "summary"])
async def test_dashboard_reports_it_instead_of_a_guess(alerts, path):
    async def override():
        result = MagicMock()
        result.scalar.return_value = None
        yield MagicMock(execute=AsyncMock(return_value=result))

    app.dependency_overrides[get_db] = override
    app.dependency_overrides[get_current_user] = lambda: "admin"
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as ac:
            r = await ac.get(f"/api/v1/paper-trading/{path}")
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 503 and "paper_capital" in r.json()["detail"]


@pytest.mark.database
async def test_scan_opens_nothing_but_still_manages_positions(alerts, monkeypatch):
    from sqlalchemy import text
    from backend.database import close_engine, get_async_session
    from tests.market_sim import SimulatedDay, paper_rows, reset_db, synthetic_candles

    await reset_db()
    symbol = "NSE:SIM-EQ"
    sim = SimulatedDay({symbol: synthetic_candles(symbol, 1)})
    sim.install(monkeypatch)
    sim.now = sim.now.replace(hour=11)
    ltp = sim.fyers.quotes({"symbols": symbol})["d"][0]["v"]["lp"]
    try:
        async with get_async_session() as s:
            await s.execute(text("DELETE FROM system_config WHERE parameter_name='paper_capital'"))
            # Long with its stop above the market: must be stopped out this scan.
            s.add(PaperPosition(symbol=symbol, timeframe="15M", direction="LONG", quantity=1,
                                entry_price=ltp * 1.02, stop_loss=ltp * 1.01, status="OPEN"))
            await s.commit()

        result = await sim.scan_at(11, 0)

        assert result["trades_opened"] == 0
        assert any("paper_capital" in e for e in result["errors"])
        assert len(alerts) == 1
        [row] = await paper_rows()
        assert (row.status, row.exit_reason) == ("CLOSED", "STOP_LOSS")
    finally:
        async with get_async_session() as s:
            await s.execute(text(
                "INSERT INTO system_config (parameter_name, parameter_value, data_type, category, "
                "default_value, description) VALUES ('paper_capital','500000','float',"
                "'paper_trading','500000','') ON CONFLICT (parameter_name) DO NOTHING"))
            await s.commit()
        await close_engine()
