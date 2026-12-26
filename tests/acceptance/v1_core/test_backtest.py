"""Decision 5. A historical replay must take the same trades as a paper day."""

from datetime import datetime, time, timedelta
from decimal import Decimal
import sys

import pytest

from backend.core import trade_gate
from backend.core.backtest_engine import BacktestConfig, FrozenBacktestEngine
from backend.core.tick_size import set_ticks
from backend.core.trading_settings import parse_settings
from backend.database import close_engine
from tests.market_sim import IST, SETTINGS, SIM_DAY, SimulatedDay, paper_rows, reset_db

SYMBOL = "NSE:RELIANCE-EQ"
PROFILE = {**SETTINGS, "confidence_threshold": 0, "min_net_rr": 1}


def _session():
    """75 fixed five-minute bars. The third hour rises from 100 to 102.40."""
    start = datetime.combine(SIM_DAY, time(9, 15), IST)
    rows = []
    price = 100.0
    for i in range(75):
        close = round(price + 0.2, 2) if 24 <= i < 36 else price
        stamp = int((start + timedelta(minutes=5 * i)).timestamp())
        rows.append([stamp, price, close, price, close, 10_000])
        price = close
    return rows


async def _backtest(rows, profile, *, on_plan=None):
    settings = parse_settings(profile)
    config = BacktestConfig(
        job_id="v1-replay", initial_capital=float(settings.total_capital),
        risk_per_trade=float(100 * settings.max_risk_per_trade / settings.total_capital),
        max_positions=settings.max_open_positions,
        confidence_threshold=settings.confidence_threshold,
    )
    # The legacy percentage alone cannot express the account's limits or net gates.
    config.settings = settings
    bars = [
        dict(timestamp=datetime.fromtimestamp(t, IST), open=o, high=h, low=l, close=c, volume=v)
        for t, o, h, l, c, v in rows
    ]
    # Observe actual calls, including imported aliases, without replacing decisions.
    decisions = []

    def observe(frame, event, result):
        if on_plan and event == "call" and frame.f_code is trade_gate.plan_trade.__code__:
            on_plan(frame)
        if event == "return" and frame.f_code is trade_gate.plan_trade.__code__:
            decisions.append(result)

    previous = sys.getprofile()
    try:
        sys.setprofile(observe)
        result = await FrozenBacktestEngine(config).run({SYMBOL: {"5M": bars}})
    finally:
        sys.setprofile(previous)
    return result, decisions


async def _paper_day(rows, profile, monkeypatch, *, seed_history=None):
    """Use the real scan and monitor without asking the market-data fake for orders."""
    from backend.api.routes import paper_trading as pt
    from tests.market_sim import ACCOUNT_ID
    from tests.fake_broker import client_for
    from tests.test_order_paths_e2e import LiveSimBroker

    await reset_db(profile)
    if seed_history:
        await seed_history()
    day = SimulatedDay({SYMBOL: rows})
    day.install(monkeypatch)
    client = client_for(LiveSimBroker(day))
    monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: client})
    try:
        await day.run()
        assert not day.errors
        assert not client._fyers_model.orderbook()["orderBook"]
        return await paper_rows(), day.trade_skips
    finally:
        await close_engine()


@pytest.mark.database
async def test_backtest_respects_live_charge_gate(monkeypatch):
    """Raise the net floor. Paper and backtest must reject the same fee-sensitive trade."""
    set_ticks({SYMBOL: Decimal("0.10")})
    profile = {**PROFILE, "min_net_profit": 155}
    rows = _session()
    paper, skips = await _paper_day(rows, profile, monkeypatch)
    assert skips["net_profit"] > 0, skips

    result, decisions = await _backtest(rows, profile)
    assert any(isinstance(d, trade_gate.Skip) and d.code == "net_profit" for d in decisions), (
        "backtest bypassed the live plan_trade net-profit gate", decisions)
    assert len(result.trades) == len(paper)


@pytest.mark.database
async def test_backtest_matches_paper_day(monkeypatch):
    """Compare every fill, quantity, exit reason and net result after square-off."""
    set_ticks({SYMBOL: Decimal("0.10")})
    rows = _session()
    paper, skips = await _paper_day(rows, PROFILE, monkeypatch)
    assert paper and all(p.status == "CLOSED" and p.charges > 0 for p in paper), skips
    result, decisions = await _backtest(rows, PROFILE)

    fields = ("symbol", "timeframe", "direction", "quantity", "entry_price", "exit_price",
              "stop_loss", "exit_reason", "charges", "net_pnl")
    actual = [tuple(trade.get(key) for key in fields) for trade in result.trades]
    expected = [tuple(getattr(position, key) for key in fields) for position in paper]
    assert actual == expected
    planned = [(float(d.entry), d.quantity) for d in decisions if isinstance(d, trade_gate.TradePlan)]
    assert all((p.entry_price, p.quantity) in planned for p in paper), (
        "every admitted size must come from the live planner", planned)
    assert result.total_pnl == pytest.approx(sum(p.net_pnl for p in paper), abs=0.005)
