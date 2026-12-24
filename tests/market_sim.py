"""A simulated trading day: synthetic candles, fake FYERS, real scan code.

Used by test_simulated_day.py, and runnable to print the trade funnel:

    TEST_DATABASE_URL=... python -m tests.market_sim [--seeds 3]

The candles are SYNTHETIC (seeded random walks). The funnel shows how the
pipeline behaves, not how many trades a real market day would give.
"""

from __future__ import annotations

import math
import random
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

IST = timezone(timedelta(hours=5, minutes=30))
ACCOUNT_ID = "11111111-1111-4111-8111-111111111111"
SIM_DAY = date(2026, 12, 10)

# The PAPER profile the simulation trades with.
SETTINGS = {
    "total_capital": 30_000, "max_capital_per_trade": 10_000, "min_trade_value": 2_000,
    "daily_loss_limit": 1_000, "max_risk_per_trade": 300, "max_open_positions": 3,
    "max_trades_per_day": 10, "min_net_profit": 50, "min_net_rr": 1.5,
    "confidence_threshold": 70,
}


def trading_days(end: date, n: int) -> list[date]:
    from backend.core.market_calendar import is_trading_day
    days, d = [], end
    while len(days) < n:
        if is_trading_day(d):
            days.append(d)
        d -= timedelta(days=1)
    return days[::-1]


def synthetic_candles(symbol: str, seed: int, end: date = SIM_DAY, days: int = 22) -> list:
    """Random-walk 5M candles: ~1.4% daily volatility, U-shaped volume."""
    rng = random.Random(f"{symbol}:{seed}")
    price = rng.choice([150, 400, 800, 1500, 3000]) * rng.uniform(0.8, 1.2)
    base_volume = rng.uniform(20_000, 120_000)
    rows = []
    for day in trading_days(end, days):
        price *= 1 + rng.gauss(0, 0.004)                 # overnight gap
        drift = rng.gauss(0, 0.00012)
        for i in range(75):
            start = datetime(day.year, day.month, day.day, 9, 15, tzinfo=IST) + timedelta(minutes=5 * i)
            o = price
            path = [o]
            for _ in range(10):
                path.append(path[-1] * (1 + drift / 10 + rng.gauss(0, 0.0016 / math.sqrt(10))))
            price = path[-1]
            u = 0.7 + 1.1 * ((i - 37) / 37) ** 2
            volume = int(base_volume * u * rng.lognormvariate(0, 0.45))
            rows.append([int(start.timestamp()), *(round(x, 2) for x in
                        (o, max(path), min(path), price)), volume])
    return rows


class FakeFyers:
    """Market data only, as of the simulated clock. Any order call explodes."""

    def __init__(self, candles: dict[str, list], clock):
        self.candles = candles
        self.clock = clock

    def _visible(self, symbol):
        """Rows started by now; the in-progress one is truncated to its open."""
        now = self.clock().timestamp()
        rows = [r for r in self.candles[symbol] if r[0] <= now]
        if rows and rows[-1][0] + 300 > now:
            ts, o, *_rest, v = rows[-1]
            rows[-1] = [ts, o, o, o, o, v // 50]
        return rows

    def history(self, data):
        rows = self._visible(data["symbol"])
        start = datetime.fromisoformat(data["range_from"]).replace(tzinfo=IST).timestamp()
        # Position management asks for real-world "today"; serve the sim day.
        if data["range_from"] == data["range_to"]:
            n = self.clock()
            start = n.replace(hour=0, minute=0, second=0).timestamp()
        return {"s": "ok", "candles": [r for r in rows if r[0] >= start]}

    def quotes(self, data):
        return {"s": "ok", "d": [
            {"n": s, "v": {"lp": self._visible(s)[-1][4]}}
            for s in data["symbols"].split(",")]}

    def depth(self, data):
        return {"s": "error", "message": "no depth in simulation"}

    def __getattr__(self, name):
        raise AssertionError(f"FYERS.{name} called during a paper simulation")


class SimulatedDay:
    def __init__(self, candles: dict[str, list], day: date = SIM_DAY):
        self.now = datetime(day.year, day.month, day.day, 9, 15, 5, tzinfo=IST)
        self.day = day
        self.symbols = list(candles)
        self.fyers = FakeFyers(candles, lambda: self.now)
        self.funnel: Counter = Counter()
        self.scores: Counter = Counter()
        self.skips: Counter = Counter()
        self.trade_skips: Counter = Counter()
        self.errors: list[str] = []
        self.scans = 0

    def install(self, monkeypatch) -> None:
        from backend.api.routes import paper_trading as pt
        from backend.services import stock_universe
        manager = SimpleNamespace(_fyers_model=self.fyers)
        monkeypatch.setattr(pt, "_now_ist", lambda: self.now)
        monkeypatch.setattr(pt, "_get_fyers_client", lambda: self.fyers)
        monkeypatch.setattr(pt, "_get_all_fyers_clients", lambda: {ACCOUNT_ID: manager})
        monkeypatch.setattr(stock_universe, "EXPANDED_UNIVERSE", self.symbols)
        monkeypatch.setattr(stock_universe, "FNO_MIDCAP_ADDITIONS", self.symbols)

    async def scan_at(self, hour: int, minute: int) -> dict:
        from backend.api.routes import paper_trading as pt
        self.now = self.now.replace(hour=hour, minute=minute, second=5)
        await pt._execute_paper_scan()
        result = pt._scan_status["last_result"]
        self.scans += 1
        self.funnel.update(result["funnel"])
        self.scores.update(result["score_histogram"])
        self.errors += result["errors"]
        self.trade_skips.update(result["trade_skips"])
        self.skips.update(_category(r) for r in result["skipped_reasons"])
        return result

    async def run(self) -> None:
        """Every 5 minutes 09:15-15:15, then the 15:20 square-off.

        The loss-limit monitor runs every minute (every 20 s in production).
        """
        from backend.services.loss_limit import check_loss_limits
        from backend.api.routes import paper_trading as pt
        for m in range(9 * 60 + 15, 15 * 60 + 16, 5):
            await self.scan_at(m // 60, m % 60)
            for extra in range(5):
                self.now = self.now.replace(hour=(m + extra) // 60, minute=(m + extra) % 60, second=50)
                await check_loss_limits()
        self.now = self.now.replace(hour=15, minute=20, second=0)
        await pt._execute_auto_squareoff()


def _category(reason: str) -> str:
    tail = reason.split(": ", 1)[-1]
    for key in ("banned pattern", "banned timeframe", "NEUTRAL direction", "low volume",
                "duplicate signal", "SKIPPED", "4H price", "pos ₹", "MTF", "SECTOR", "regime",
                "COOLDOWN", "drawdown", "time_filter", "invalid entry"):
        if key.lower() in reason.lower():
            return key
    if " < " in tail:
        return "confidence < floor"
    return tail[:40]


async def switch_live_on():
    """Turn the dashboard's live-trading switch on, as the operator does before live entries."""
    from sqlalchemy import text
    from backend.database import get_async_session
    async with get_async_session() as session:
        await session.execute(text("UPDATE system_config SET parameter_value='true' "
                                   "WHERE parameter_name='live_trading_enabled'"))
        await session.commit()


async def reset_db(settings: dict | None = SETTINGS) -> None:
    """Empty the test database and save ``settings`` as the PAPER profile."""
    from sqlalchemy import text
    from backend.core.config import get_settings
    from backend.database import close_engine, get_async_session
    assert get_settings().db_name.endswith("_test"), "refusing to wipe a non-test database"
    await close_engine()  # bind a fresh engine to the running loop
    async with get_async_session() as s:
        for table in ("paper_positions", "signal_claims", "positions", "trading_halts",
                      "settings_audit", "trading_settings", "account_config",
                      "order_intents", "order_decisions", "quote_outages", "symbol_halts"):
            await s.execute(text(f"DELETE FROM {table}"))
        await s.execute(text(
            "UPDATE system_config SET parameter_value='false' "
            "WHERE parameter_name='live_trading_enabled'"))
        await s.execute(text(     # the kill switches are saved now: off
            "UPDATE system_config SET parameter_value=default_value "
            "WHERE parameter_name LIKE 'kill_switch%'"))
        await s.execute(text(
            "INSERT INTO accounts (id, account_name, broker, fyers_app_id, "
            "api_secret_encrypted, capital_amount) VALUES (:i, 'sim', 'fyers', 'SIM-100', 'x', 100000) "
            "ON CONFLICT DO NOTHING"), {"i": ACCOUNT_ID})
        await s.commit()
        if settings is not None:
            from backend.services.trading_account import save_settings
            await save_settings(s, ACCOUNT_ID, "PAPER", settings, "sim")
    from backend.services import loss_limit
    loss_limit._marks.clear()


async def paper_rows() -> list:
    from sqlalchemy import select
    from backend.database import get_async_session
    from backend.models.paper_position import PaperPosition
    async with get_async_session() as s:
        return list((await s.execute(select(PaperPosition).order_by(PaperPosition.id))).scalars())


async def _main(seeds: int, settings: dict = SETTINGS) -> None:
    import logging
    from _pytest.monkeypatch import MonkeyPatch
    from backend.api.routes.paper_trading import BANNED_SYMBOLS, FUNNEL_STAGES
    from backend.services.stock_universe import EXPANDED_UNIVERSE as universe
    logging.disable(logging.CRITICAL)
    universe = list(universe)
    print(f"settings={settings}\nuniverse={len(universe)} ({len(universe) - len(set(universe) & BANNED_SYMBOLS)} tradable)")
    for seed in range(1, seeds + 1):
        await reset_db(settings)
        sim = SimulatedDay({s: synthetic_candles(s, seed) for s in universe})
        mp = MonkeyPatch()
        sim.install(mp)
        try:
            await sim.run()
        finally:
            mp.undo()
        rows = await paper_rows()
        entries = [r for r in rows if r.exit_reason != "PARTIAL_1R"]
        print(f"\nseed {seed}: {sim.scans} scans, errors={len(sim.errors)} {sim.errors[:1]}")
        for stage in FUNNEL_STAGES:
            print(f"  {stage:20s} {sim.funnel[stage]}")
        print("  scores:", dict(sorted(sim.scores.items())))
        print("  not traded, by rule:", dict(sim.trade_skips.most_common()))
        print("  skips:", dict(sim.skips.most_common()))
        print(f"  trades: {len(entries)}, still open: {sum(r.status == 'OPEN' for r in rows)},",
              f"exits: {dict(Counter(r.exit_reason for r in rows))}")
        gross, charges = sum(r.pnl for r in rows), sum(r.charges for r in rows)
        print(f"  gross {gross:.2f} - charges {charges:.2f} = net {gross - charges:.2f}")


if __name__ == "__main__":
    import argparse
    import asyncio
    import tests.conftest  # noqa: F401  (forces the test environment first)
    p = argparse.ArgumentParser()
    p.add_argument("--seeds", type=int, default=1)
    p.add_argument("--partial-exit", action="store_true")
    p.add_argument("--min-rr", type=float, default=SETTINGS["min_net_rr"])
    a = p.parse_args()
    asyncio.run(_main(a.seeds, {**SETTINGS, "partial_exit_1r": a.partial_exit,
                                "min_net_rr": a.min_rr}))
