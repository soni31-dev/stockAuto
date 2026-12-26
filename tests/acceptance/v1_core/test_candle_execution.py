"""Backtest fills use the next open and the full range of each bar held."""

from datetime import datetime, time
from decimal import Decimal

import pytest

from backend.api.routes import paper_trading as pt
from backend.core.tick_size import set_ticks
from tests.acceptance.v1_core.test_backtest import PROFILE, SYMBOL, _backtest, _session
from tests.market_sim import IST, SIM_DAY

pytestmark = pytest.mark.database
ENTRY = datetime.combine(SIM_DAY, time(11), IST)


@pytest.fixture(params=["LONG", "SHORT"])
def replay(request, world, monkeypatch):
    """Inject one signal on the 10:55 completed bar. Keep planner, gates and fills real."""
    side = 1 if request.param == "LONG" else -1
    set_ticks({SYMBOL: Decimal("0.10")})
    start = int(ENTRY.timestamp())
    rows = _session()
    # Specify excursions as signed moves in favour of the trade, around 100.
    def bar(at, opening, best, worst, closing):
        prices = [100 + side * move for move in (opening, best, worst, closing)]
        row = next(r for r in rows if r[0] == start + 300 * at)
        row[1:5] = [prices[0], max(prices), min(prices), prices[-1]]

    for row in rows:
        row[1:5] = [100] * 4
    bar(-1, -1, 0, -1, -0.5)
    bar(0, 0, 1, -1, 0.75)
    bar(1, 0.5, 1, -1, 0)

    async def signal(symbol, candles, rules, scan_result):
        last = candles["5M"][-1].timestamp
        if last.timestamp() == start - 300:
            yield pt._Signal("Hammer", request.param, "5M", last, Decimal(100 - side * 2), 90)

    monkeypatch.setattr(pt, "_signals", signal)

    async def run():
        result, _ = await _backtest(rows, dict(PROFILE, target_r=2, partial_exit_1r=False,
                                               trailing_enabled=False))
        assert len(result.trades) == 1, result.trades
        return result.trades[0]

    return side, bar, run


async def test_entry_next_open(replay):
    """Never use the signal close, the entry bar close, or the following bar's open."""
    _, _, run = replay
    trade = await run()
    assert trade["entry_price"] == 100
    assert trade["entry_time"].replace(second=0, microsecond=0) == ENTRY


@pytest.mark.parametrize("at,opening,best,worst,expected,reason", [
    (1, 0.5, 1, -3, -2, "STOP_LOSS"),
    (1, 0.5, 5, -1, 4, "TARGET"),
    (1, 0.5, 5, -3, -2, "STOP_LOSS"),
    (1, -3, 1, -4, -3, "STOP_LOSS"),
    (0, 0, 5, -3, -2, "STOP_LOSS"),
], ids=["stop", "target", "both", "gap", "entry_bar"])
async def test_candle_exit(replay, at, opening, best, worst, expected, reason):
    """Touch then recover, hit both, or gap through the stop. Never assume a better fill."""
    side, bar, run = replay
    bar(at, opening, best, worst, 0)
    trade = await run()
    assert (trade["exit_reason"].startswith(reason)
            and trade["exit_price"] == 100 + side * expected), (
        trade["direction"], trade["exit_reason"], trade["exit_price"])
    assert int(trade["exit_time"].timestamp()) // 300 == int(ENTRY.timestamp()) // 300 + at
