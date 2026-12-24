"""V1 keeps the working calendar and weighted scoring, and removes inert scan branches."""

import re
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.routes import config, paper_trading as scan
from backend.core.tick_size import set_ticks
from backend.database import close_engine, get_async_session
from backend.services.stock_universe import EXPANDED_UNIVERSE
from tests.market_sim import SimulatedDay, reset_db, synthetic_candles


@pytest.fixture
async def day(monkeypatch):
    """Run a real scan on the same completed candles, including actual score integration."""
    await reset_db()
    market = {s: synthetic_candles(s, seed=1) for s in EXPANDED_UNIVERSE[:20]}
    sim = SimulatedDay(market)
    sim.install(monkeypatch)
    set_ticks(dict.fromkeys(market, Decimal("0.10")))
    monkeypatch.setattr(scan, "evaluate_target_zone",
                        lambda *args: SimpleNamespace(confidence_delta=0))
    try:
        yield sim
    finally:
        await close_engine()


@pytest.mark.database
async def test_no_directional_regime_veto(day, db_connection):
    """Stale BULLISH/BEARISH labels cannot filter candidates the classifier actually scores."""
    # The classifier emits TRENDING/RANGING/VOLATILE/NEUTRAL. The optional
    # score adjustment for real regimes is distinct from this obsolete veto.
    counts = {}
    for regime in ("NEUTRAL", "BULLISH", "BEARISH"):
        await reset_db()
        row = await db_connection.fetchval(
            "INSERT INTO market_regime_log(symbol, regime, logged_at) "
            "VALUES ('NSE:NIFTY50-INDEX', $1, now() + interval '1 day') RETURNING id",
            regime,
        )
        try:
            result = await day.scan_at(11, 0)
            assert not result["errors"]
            counts[regime] = sum(result["score_histogram"].values())
        finally:
            await db_connection.execute("DELETE FROM market_regime_log WHERE id=$1", row)
    assert counts["NEUTRAL"] > 0
    assert len(set(counts.values())) == 1, f"directional regime veto changed candidates: {counts}"


@pytest.mark.database
@pytest.mark.parametrize("table", ["upcoming_events", "orb_ranges"])
async def test_no_dead_scan_sources(day, monkeypatch, table):
    """A scan inside the old ORB window must not attempt either obsolete lookup."""
    queries = []
    execute = AsyncSession.execute

    async def observe(session, statement, *args, **kwargs):
        queries.append(str(statement).lower())
        return await execute(session, statement, *args, **kwargs)

    monkeypatch.setattr(AsyncSession, "execute", observe)
    result = await day.scan_at(11, 0)
    assert not result["errors"] and result["score_histogram"]
    assert not any(table in sql for sql in queries), f"scan still consults {table}"


@pytest.mark.database
async def test_high_impact_calendar_still_blocks_entries(day, db_connection, monkeypatch):
    """A genuine event_calendar entry must still block otherwise qualifying trades."""
    # Give the same eligible patterns a perfect score in both scans.
    from backend.core.dimension_integration_engine import DimensionIntegrationEngine

    monkeypatch.setattr(DimensionIntegrationEngine, "integrate",
                        lambda self, **kw: SimpleNamespace(final_score=100))
    assert (await day.scan_at(11, 0))["trades_opened"] > 0
    await reset_db()
    event = await db_connection.fetchval(
        "INSERT INTO event_calendar(event_type, event_date, event_time, risk_level) "
        "VALUES ('CUSTOM', $1, '11:15', 'HIGH') RETURNING id", day.day,
    )
    try:
        blocked = await day.scan_at(11, 0)
        assert not blocked["errors"]
        assert blocked["trades_opened"] == 0
        assert any("event" in reason.lower() for reason in blocked["skipped_reasons"])
    finally:
        await db_connection.execute("DELETE FROM event_calendar WHERE id=$1", event)


@pytest.mark.database
async def test_saved_weights_change_the_entry_decision(day, db_connection, monkeypatch):
    """Moving all saved weight from a zero RSI to a perfect EMA must admit trades."""
    monkeypatch.setattr(scan, "_compute_indicators",
                        lambda *args: dict(ema=25, rsi=0, macd=0, sr_vwap=0))
    original = await db_connection.fetch(
        "SELECT parameter_name, parameter_value FROM system_config "
        "WHERE category='dimension_weights'"
    )
    names = {row["parameter_name"] for row in original}
    assert {"dimension_weight_ema", "dimension_weight_rsi"} <= names
    results = {}
    try:
        for dimension in ("rsi", "ema"):
            await reset_db()
            await db_connection.execute(
                "UPDATE system_config SET parameter_value = CASE WHEN parameter_name=$1 "
                "THEN '1' ELSE '0' END WHERE category='dimension_weights'",
                f"dimension_weight_{dimension}",
            )
            results[dimension] = await day.scan_at(11, 0)
            assert not results[dimension]["errors"]
    finally:
        await db_connection.executemany(
            "UPDATE system_config SET parameter_value=$2 WHERE parameter_name=$1", original,
        )
    assert results["rsi"]["trades_opened"] == 0
    assert results["ema"]["trades_opened"] > 0, {
        key: value["score_histogram"] for key, value in results.items()
    }


RETIRED = re.compile(
    r"\borb\b|\borb_|\bupcoming_events\b|\bevent_blackout|\bregime_(bullish|bearish|directional)",
    re.IGNORECASE,
)


@pytest.mark.database
async def test_retired_controls_absent_from_settings_api():
    """The config feed that populates the settings editor cannot offer retired knobs."""
    async with get_async_session() as session:
        categories = (await config.get_config(db=session, current_user="test"))["categories"]
    assert categories
    assert not [p["parameter_name"] for group in categories.values() for p in group
                if RETIRED.search(p["parameter_name"])]


def test_retired_controls_absent_from_settings_ui():
    """Neither settings editor may hardwire a retired category or control."""
    src = Path(__file__).resolve().parents[3] / "frontend/src/components"
    files = [*src.glob("config/*.tsx"), *src.glob("settings/*.tsx")]
    assert files
    assert not [f.name for f in files if RETIRED.search(f.read_text())]


def test_no_smart_time_stop_calls():
    """Disabled branches still count. Check backend callers, including imported aliases."""
    import ast

    root = Path(__file__).resolve().parents[3] / "backend"
    calls = []
    for path in root.rglob("*.py"):
        tree = ast.parse(path.read_text())
        names = {"evaluate_smart_time_stop"}
        names.update(node.asname for node in ast.walk(tree)
                     if isinstance(node, ast.alias) and node.name == "evaluate_smart_time_stop"
                     and node.asname)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and (
                isinstance(node.func, ast.Name) and node.func.id in names
                or isinstance(node.func, ast.Attribute) and node.func.attr in names
            ):
                calls.append(f"{path.relative_to(root)}:{node.lineno}")
    assert not calls, calls


@pytest.mark.database
async def test_fading_momentum_is_not_an_exit(open_pair, db_connection, monkeypatch):
    """After many candles near entry, falling RSI and MACD must not close a paper trade."""
    from datetime import timedelta
    from backend.core.indicators.macd_engine import MACDCalculator
    from tests.market_sim import paper_rows

    # Supply a negative histogram so the old scan's missing MACD period arguments
    # cannot turn a swallowed TypeError into a false pass.
    monkeypatch.setattr(MACDCalculator, "calculate_macd",
                        lambda self, closes, *args, **kwargs: ([], [], [-0.1]))

    broker = await open_pair(100)
    [paper] = await paper_rows()
    start = scan._now_ist() - timedelta(minutes=195)
    await db_connection.execute("UPDATE paper_positions SET entry_time=$1 WHERE id=$2",
                                start, paper.id)
    # Rise within the old half-R band and give the gains back over five bars.
    closes = [100 + i * 0.02 for i in range(35)] + [100.6, 100.45, 100.3, 100.15, 100]
    broker.candles = [[int(start.timestamp()) + i * 300, p, p, p, p, 1000]
                      for i, p in enumerate(closes)]
    await scan._execute_paper_scan()
    assert not scan._scan_status["last_result"]["errors"]
    [paper] = await paper_rows()
    assert paper.status == "OPEN", paper.exit_reason


SMART_STOP = re.compile(r"smart[ _-]*time[ _-]*stop", re.IGNORECASE)


@pytest.mark.database
async def test_no_smart_time_stop_db_defaults(db_connection):
    """Check the final migrated table, including disabled and noneditable rows."""
    names = await db_connection.fetch("SELECT parameter_name FROM system_config")
    assert names
    assert not [r[0] for r in names if SMART_STOP.search(r[0])]


def test_no_smart_time_stop_fallback():
    """An unavailable database must not restore this rule from Python defaults."""
    from backend.core.trade_quality_config import TradeQualityConfig

    assert not hasattr(TradeQualityConfig.defaults(), "smart_time_stop")


@pytest.mark.database
async def test_no_smart_time_stop_in_config_api():
    """The configuration feed drives the dashboard's Safety Filters tab dynamically."""
    async with get_async_session() as session:
        categories = (await config.get_config(db=session, current_user="test"))["categories"]
    assert categories
    assert not [p["parameter_name"] for group in categories.values() for p in group
                if SMART_STOP.search(p["parameter_name"])]


def test_no_smart_time_stop_in_settings_ui():
    """There must be no hardwired control alongside the generated configuration fields."""
    src = Path(__file__).resolve().parents[3] / "frontend/src"
    files = [*src.glob("components/config/*.tsx"), *src.glob("components/settings/*.tsx"),
             *src.glob("pages/*Settings*.tsx")]
    assert files
    assert not [f.name for f in files if SMART_STOP.search(f.read_text())]
