"""Signals may only come from candles that have finished."""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from backend.api.routes import paper_trading as pt
from backend.core.candle_aggregator import closed_only

IST = timezone(timedelta(hours=5, minutes=30))
DAY = (2026, 12, 10)


def at(h, m, s=0):
    return datetime(*DAY, h, m, s, tzinfo=IST)


def starts(rows):
    return [datetime.fromtimestamp(r[0], IST).strftime("%H:%M") for r in rows]


def bars(minutes, *hhmm):
    return [[int(at(h, m).timestamp()), 1, 2, 0.5, 1, 10] for h, m in hhmm]


class TestClosedOnly:
    @pytest.mark.parametrize("now,expected", [
        (at(9, 19, 59), []),
        (at(9, 20, 0), ["09:15"]),
        (at(9, 20, 5), ["09:15"]),
        (at(9, 25, 0), ["09:15", "09:20"]),
    ])
    def test_5m_boundary(self, now, expected):
        rows = bars(5, (9, 15), (9, 20))
        assert starts(closed_only(rows, 5, now)) == expected

    def test_no_forming_row_keeps_the_last_one(self):
        """The case a blind 'drop the last row' gets wrong."""
        rows = bars(5, (9, 15), (9, 20))  # 9:25 candle not returned yet
        assert starts(closed_only(rows, 5, at(9, 25, 5))) == ["09:15", "09:20"]

    @pytest.mark.parametrize("minutes,start,just_before,closes", [
        (15, (9, 30), at(9, 44, 59), at(9, 45)),
        (60, (10, 15), at(11, 14, 59), at(11, 15)),
        (60, (15, 15), at(15, 29, 59), at(15, 30)),   # short last bucket
        (240, (13, 15), at(15, 29, 59), at(15, 30)),
    ])
    def test_higher_timeframes(self, minutes, start, just_before, closes):
        rows = bars(minutes, start)
        assert closed_only(rows, minutes, just_before) == []
        assert closed_only(rows, minutes, closes) == rows

    def test_works_from_a_utc_clock(self):
        rows = bars(5, (9, 15))
        assert closed_only(rows, 5, at(9, 20).astimezone(timezone.utc)) == rows


def test_scan_fetch_excludes_forming_candle_on_every_timeframe():
    """At 11:17:05 the 11:15 5M, 11:15 15M and 11:15 1H bars are forming."""
    rows, t = [], at(9, 15)
    while t <= at(11, 15):
        rows.append([int(t.timestamp()), 100, 101, 99, 100, 10])
        t += timedelta(minutes=5)
    rows[-1][4] = 123.45  # forming candle's close == last traded price
    client = MagicMock()
    client.history.return_value = {"s": "ok", "candles": rows}

    tfs, err = pt._fetch_scan_candles(client, "NSE:X-EQ", now=at(11, 17, 5))

    assert err is None
    last = {tf: tfs[tf][-1].timestamp.strftime("%H:%M") for tf in ("5M", "15M", "1H")}
    assert last == {"5M": "11:10", "15M": "11:00", "1H": "10:15"}
    assert tfs["4H"] == []
    assert all(float(c.close) != 123.45 for tf in ("5M", "15M", "1H") for c in tfs[tf])
    assert tfs["LTP"] == 123.45  # entries still use the live price


async def test_scan_job_runs_just_after_candle_close():
    from backend.core.kill_switch import KillSwitchManager
    from backend.core.risk_manager import RiskManager
    from backend.core.trading_orchestrator import TradingOrchestrator

    orch = TradingOrchestrator(KillSwitchManager(), RiskManager())
    orch.start_scheduler()
    try:
        job = orch._scheduler.get_job("live_scan")
        nxt = job.trigger.get_next_fire_time(None, at(9, 18))
        assert nxt == at(9, 20, 5)
        assert job.trigger.get_next_fire_time(None, at(9, 21)) == at(9, 25, 5)
        assert job.max_instances == 1
    finally:
        orch.stop()
