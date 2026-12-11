"""The real scan and square-off over a whole simulated paper-trading day."""

from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from backend.api.routes import paper_trading as pt
from backend.core.config import get_settings
from backend.core.tick_size import set_ticks
from backend.services.stock_universe import EXPANDED_UNIVERSE
from tests.market_sim import (
    ACCOUNT_ID, FakeFyers, SimulatedDay, paper_rows, reset_db, synthetic_candles,
)

pytestmark = [pytest.mark.database, pytest.mark.slow]

TICK = Decimal("0.10")
MARKET = {s: synthetic_candles(s, seed=1) for s in EXPANDED_UNIVERSE[:20]}


@pytest.fixture
async def sim(monkeypatch):
    await reset_db()
    day = SimulatedDay(MARKET)
    day.install(monkeypatch)
    set_ticks(dict.fromkeys(MARKET, TICK))
    yield day
    set_ticks({})
    from backend.database import close_engine
    await close_engine()


def _force_score(monkeypatch, score):
    """Make every pattern score exactly ``score``, with no soft adjustments."""
    from backend.core.dimension_integration_engine import DimensionIntegrationEngine
    monkeypatch.setattr(DimensionIntegrationEngine, "integrate",
                        lambda self, **kw: SimpleNamespace(final_score=score))
    monkeypatch.setattr(pt, "evaluate_target_zone",
                        lambda *a: SimpleNamespace(confidence_delta=0))


async def test_full_day(sim):
    await sim.run()
    rows = await paper_rows()

    assert sim.errors == []
    assert rows, "no paper trade was placed all day"
    assert all(r.status == "CLOSED" for r in rows), "position left open after square-off"
    assert all(r.confidence_score >= get_settings().min_confidence for r in rows)
    assert {r.owner_account_id for r in rows} == {ACCOUNT_ID}

    # Exactly one claim per entry.
    entries = [r for r in rows if r.exit_reason != "PARTIAL_1R"]
    assert len(entries) == sim.funnel["placed"]
    assert all(Decimal(str(r.stop_loss)) % TICK == 0
               for r in entries if r.exit_reason == "STOP_LOSS" and r.stop_loss != r.entry_price)

    # The funnel only narrows, and agrees with the score histogram.
    stages = [sim.funnel[s] for s in pt.FUNNEL_STAGES[2:]]
    assert stages == sorted(stages, reverse=True)
    assert sum(n for b, n in sim.scores.items() if int(b[:-1]) >= 70) == sim.funnel["confidence_ok"]


@pytest.mark.parametrize("score,trades", [(69, False), (70, True), (71, True)])
async def test_scan_confidence_boundary(sim, monkeypatch, score, trades):
    _force_score(monkeypatch, score)
    result = await sim.scan_at(11, 0)
    assert bool(result["trades_opened"]) is trades


async def test_floor_comes_from_config(sim, monkeypatch):
    _force_score(monkeypatch, 80)
    monkeypatch.setattr(pt, "get_settings", lambda: SimpleNamespace(min_confidence=81))
    assert (await sim.scan_at(11, 0))["trades_opened"] == 0


async def test_detector_never_sees_an_unfinished_candle(sim, monkeypatch):
    from backend.core.pattern_detector import PatternDetector
    minutes = {"5M": 5, "15M": 15, "1H": 60}
    seen = []
    real = PatternDetector.detect_single_patterns

    def spy(self, candle):
        seen.append(candle)
        return real(self, candle)

    monkeypatch.setattr(PatternDetector, "detect_single_patterns", spy)
    await sim.scan_at(11, 20)

    assert {c.timeframe for c in seen} == set(minutes)
    assert all(c.timestamp + timedelta(minutes=minutes[c.timeframe]) <= sim.now for c in seen)
    # ...and the newest finished one isn't skipped (a blind drop-last would).
    newest = {tf: max(c.timestamp for c in seen if c.timeframe == tf).strftime("%H:%M")
              for tf in minutes}
    assert newest == {"5M": "11:15", "15M": "11:00", "1H": "10:15"}


async def test_forming_candle_cannot_change_the_decision(sim, monkeypatch):
    """Same market, but the in-progress candle is garbage: identical signals."""
    class Wild(FakeFyers):
        def _visible(self, symbol):
            rows = super()._visible(symbol)
            ts, o, *_ = rows[-1]
            rows[-1] = [ts, o, o * 1.2, o * 0.8, o, 10**9]  # same LTP
            return rows

    calm = await sim.scan_at(11, 17)
    await reset_db()
    sim.fyers = Wild(MARKET, lambda: sim.now)
    sim.install(monkeypatch)
    wild = await sim.scan_at(11, 17)
    assert calm["funnel"] == wild["funnel"]
    assert calm["score_histogram"] == wild["score_histogram"]


async def test_same_signal_is_not_re_entered_after_it_closes(sim, monkeypatch):
    from sqlalchemy import text
    from backend.database import get_async_session
    _force_score(monkeypatch, 90)
    first = await sim.scan_at(11, 0)
    assert first["trades_opened"] > 0
    async with get_async_session() as s:
        await s.execute(text("UPDATE paper_positions SET status='CLOSED', pnl=0, exit_time=now()"))
        await s.commit()
    before = {(r.symbol, r.pattern_name, r.direction) for r in await paper_rows()}
    again = await sim.scan_at(11, 0)
    assert any("duplicate signal" in r for r in again["skipped_reasons"])
    after = [(r.symbol, r.pattern_name, r.direction) for r in await paper_rows()]
    assert len(after) == len(set(after)) and before <= set(after)


async def test_no_entries_after_cutoff(sim, monkeypatch):
    _force_score(monkeypatch, 90)
    assert (await sim.scan_at(15, 0))["trades_opened"] == 0
