"""Decisions 4 and 5. Replay and live must share a scan with complete, explicit inputs."""

from dataclasses import fields, is_dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal
import sys

import pytest
from sqlalchemy.orm import Session

from backend.api.routes import paper_trading as pt
from backend.core import adaptive_blocklist, trade_gate
from backend.core.tick_size import set_ticks
from backend.database import get_async_session
from backend.models.paper_position import PaperPosition
from backend.services.trading_account import save_settings
from tests.acceptance.v1_core.test_backtest import PROFILE, SYMBOL, _backtest, _paper_day, _session
from tests.acceptance.v1_core.test_strategy import day  # noqa: F401
from tests.fake_broker import client_for
from tests.market_sim import ACCOUNT_ID, IST, SETTINGS, SIM_DAY, SimulatedDay, paper_rows, reset_db
from tests.test_order_paths_e2e import LiveSimBroker

pytestmark = pytest.mark.database


def _fail_read(monkeypatch, source):
    """Fail one actual query. A test that never exercised the read must not pass silently."""
    query = {
        "weights": "dimension_weights", "settings": "from trading_settings",
        "blocklist": "with ranked as", "quality": "category = 'trade_quality'",
    }[source]
    execute = Session.execute
    failed = []

    def once(session, statement, *args, **kwargs):
        if not failed and query in str(statement).lower():
            failed.append(source)
            raise ConnectionError(f"simulated {source} read failure")
        return execute(session, statement, *args, **kwargs)

    monkeypatch.setattr(Session, "execute", once)
    return failed


async def test_unreadable_weights_do_not_replace_saved_rsi(day, db_connection, monkeypatch):
    """Review reproduction. Zero RSI has all the weight. Defaults would open three trades."""
    monkeypatch.setattr(pt, "_compute_indicators",
                        lambda *a: dict(ema=25, rsi=0, macd=20, sr_vwap=20))
    original = await db_connection.fetch(
        "SELECT parameter_name,parameter_value FROM system_config WHERE category='dimension_weights'")
    assert original
    profile = dict(SETTINGS, confidence_threshold=40, min_net_rr=1)
    try:
        await db_connection.execute(
            "UPDATE system_config SET parameter_value=CASE WHEN parameter_name='dimension_weight_rsi' "
            "THEN '1' ELSE '0' END WHERE category='dimension_weights'")
        await reset_db(profile)
        control = await day.scan_at(11, 0)
        assert control["score_histogram"] and not await paper_rows()
        await reset_db(profile)
        failed = _fail_read(monkeypatch, "weights")
        result = await day.scan_at(11, 0)
        assert failed and result["trades_opened"] == 0 and not await paper_rows()
    finally:
        await db_connection.executemany(
            "UPDATE system_config SET parameter_value=$2 WHERE parameter_name=$1", original)


@pytest.mark.parametrize("source", ["settings", "blocklist", "quality"])
async def test_failed_scan_input_blocks_entries(day, monkeypatch, source):
    """First prove the candidate qualifies. An unreadable gate must never admit it."""
    profile = dict(SETTINGS, confidence_threshold=0, min_net_rr=1)
    await reset_db(profile)
    assert (await day.scan_at(11, 0))["trades_opened"] > 0
    await reset_db(profile)
    failed = _fail_read(monkeypatch, source)
    await day.scan_at(11, 0)
    assert failed and not await paper_rows(), source


@pytest.mark.parametrize("source", ["weights", "quality", "blocklist"])
async def test_replay_refuses_unreadable_inputs(world, monkeypatch, source):
    """The same missing-input rule applies when replay loads its frozen configuration."""
    set_ticks({SYMBOL: Decimal("0.10")})
    failed = _fail_read(monkeypatch, source)
    result, _ = await _backtest(_session(), PROFILE)
    assert not result.trades, (source, failed, len(result.trades))
    assert failed, f"replay omitted the {source} read"


async def test_replay_uses_prior_pattern_losses(world, monkeypatch):
    """The same eight prior losses should suppress both Marubozu timeframes on this day."""
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.combine(SIM_DAY, time(10), IST)

    monkeypatch.setattr(adaptive_blocklist, "datetime", Clock)
    set_ticks({SYMBOL: Decimal("0.10")})
    rows = _session()
    baseline, _ = await _backtest(rows, PROFILE)
    assert baseline.trades, "positive control must trade without the losses"

    async def seed():
        when = Clock.now() - timedelta(days=1)
        async with get_async_session() as session:
            for tf in ("15M", "1H"):
                for i in range(4):
                    session.add(PaperPosition(
                        owner_account_id=ACCOUNT_ID, symbol=f"NSE:OTHER{i}-EQ", status="CLOSED",
                        quantity=1, entry_price=101, exit_price=100, pnl=-1, exit_time=when,
                        entry_time=when - timedelta(minutes=10), direction="LONG",
                        pattern_name=f"Marubozu ({tf})", timeframe=tf))
            await session.commit()

    paper, _ = await _paper_day(rows, PROFILE, monkeypatch, seed_history=seed)
    assert len(paper) == 8 and not [p for p in paper if p.symbol == SYMBOL]
    replay, _ = await _backtest(rows, PROFILE)
    assert not replay.trades, [(t["pattern_name"], t["quantity"]) for t in replay.trades]


def _inputs(values, depth=0):
    """Inspect actual arguments, including a bundled dataclass or mapping of scan inputs."""
    names = set()
    for name, value in values.items():
        if value is None:
            continue
        for key in ("candles", "weights", "settings", "blocklist"):
            if (name == key or name.endswith("_" + key)) and not isinstance(value, (bool, str)):
                names.add(key)
        if depth < 2:
            if is_dataclass(value) and not isinstance(value, type):
                names.update(_inputs({f.name: getattr(value, f.name) for f in fields(value)}, depth + 1))
            elif isinstance(value, dict):
                names.update(_inputs({str(k): v for k, v in value.items()}, depth + 1))
    return names


def _scan_frames(plan):
    """Only shared callers upstream of sizing qualify. A common scoring helper is insufficient."""
    callers = set()
    frame = plan.f_back
    while frame:
        if frame.f_globals.get("__name__", "").startswith("backend."):
            code = frame.f_code
            names = code.co_varnames[:code.co_argcount + code.co_kwonlyargcount]
            args = {n: frame.f_locals.get(n) for n in names}
            if _inputs(args) == {"candles", "weights", "settings", "blocklist"}:
                callers.add(code)
        frame = frame.f_back
    return callers


async def test_same_scan_with_explicit_inputs(live_enabled, monkeypatch):
    """Compare real LIVE and historical planner stacks, including imported aliases."""
    set_ticks({SYMBOL: Decimal("0.10")})
    async with get_async_session() as db:
        await save_settings(db, ACCOUNT_ID, "LIVE", PROFILE, "acceptance")
    rows = _session()
    sim = SimulatedDay({SYMBOL: rows})
    sim.install(monkeypatch)
    broker = LiveSimBroker(sim)
    client = client_for(broker)
    monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: client})
    preflight = pt.evaluate_preflight

    async def check(*args, **kwargs):
        return await preflight(*args, **{**kwargs, "now": sim.now})

    monkeypatch.setattr(pt, "evaluate_preflight", check)
    live, replay = [], []

    def observe(frame, event, result):
        if event == "call" and frame.f_code is trade_gate.plan_trade.__code__:
            live.append(_scan_frames(frame))

    previous = sys.getprofile()
    try:
        sys.setprofile(observe)
        for minute in range(15, 60, 5):
            await sim.scan_at(11, minute)
            if live:
                break
    finally:
        sys.setprofile(previous)
    await _backtest(rows, PROFILE, on_plan=lambda frame: replay.append(_scan_frames(frame)))
    assert live and replay, "both planners must run"
    assert set.intersection(*live, *replay), "no common scan receives all four inputs before sizing"


@pytest.mark.parametrize("source", ["settings", "weights", "blocklist"])
async def test_live_scan_fails_closed(day, live_enabled, monkeypatch, source):
    """Run a proven live signal against the fake broker with one failed input read."""
    broker = LiveSimBroker(day)
    client = client_for(broker)
    monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: client})
    real = pt.evaluate_preflight

    async def preflight(*args, **kwargs):
        return await real(*args, **{**kwargs, "now": day.now})

    monkeypatch.setattr(pt, "evaluate_preflight", preflight)
    async with get_async_session() as session:
        await save_settings(session, ACCOUNT_ID, "LIVE", PROFILE, "test")
    failed = _fail_read(monkeypatch, source)
    await day.scan_at(11, 0)
    assert failed and not broker.sent, (source, len(broker.sent))
    # On recovery the identical signal can be placed, so a dead live path cannot pass.
    await day.scan_at(11, 0)
    assert broker.of_type(2)
