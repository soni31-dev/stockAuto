"""Backtest: a paper day replayed on historical 5-minute candles.

It has no strategy of its own. Candidates, sizing, account state, the loss
limit and exits are the functions the paper scan uses; this module only plays
the clock and the market, and holds the positions in memory. It writes nothing
to the trading tables.

Replayed as they are not: order-book depth (the candle proxy is used, as when
there is none) and per-sector flow (no history). Settings, weights, filters and
the event calendar are today's; if the weights, filters or trade history can't
be read, nothing is replayed. The adaptive blocklist is built from the paper
trades closed before the first replayed day, plus the replay's own. At each candle's open: exits (a gap through the stop fills at the
open), then entries, then the loss limit. Then the candle's whole range, for what
is still held: a stop or target it traded through fills at that level. A candle
doesn't say which came first, so the stop wins, also against the target on the
rest after a half sale in the same candle. The loss limit is checked once per
candle; live, the monitor runs every 20 s and may stop the day sooner.
"""

import asyncio
import logging
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta, timezone
from types import SimpleNamespace
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.exit_decision import PARTIAL_1R, STOP_LOSS, target_reason
from backend.core.trading_settings import PAPER, TradingSettings
from backend.models.backtest_trade import BacktestTrade

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))
_NEW_ENTRIES_END = time(15, 0)      # as the scan
_SQUARE_OFF = time(15, 20)
_ACCOUNT = "backtest"


@dataclass
class BacktestConfig:
    """One run. ``settings`` is the account's saved Paper profile and decides
    capital, size, limits and confidence, exactly as it does for paper."""

    job_id: str
    # Superseded by ``settings``; kept because the locked acceptance test passes them.
    initial_capital: float = 100000.0
    risk_per_trade: float = 1.0
    max_positions: int = 3
    confidence_threshold: int = 65
    settings: TradingSettings | None = None
    start_date: date | None = None      # candles before this only feed indicators


@dataclass
class BacktestResult:
    """Results from a backtest run."""

    job_id: str
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    total_pnl: float = 0.0             # after charges
    max_drawdown: float = 0.0
    trades: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None            # why nothing was replayed


async def _saved_inputs() -> SimpleNamespace:
    """What scores candidates besides the scan's inputs. Like the scan, a part
    that can't be read is left at its default."""
    from sqlalchemy import select, text

    from backend.core.fii_dii_adjustment import FIIDIIAdjustmentConfig
    from backend.core.fii_dii_bias import FIIDIIBiasConfig
    from backend.database import get_async_session
    from backend.models.fii_dii_data import FIIDIIData

    async def read(load, default):
        try:
            async with get_async_session() as session:
                return await load(session)
        except Exception as exc:
            logger.warning("Backtest uses a default for %s: %s", load.__name__, exc)
            return default

    async def fii_bias(session):
        return await session.run_sync(FIIDIIBiasConfig.from_database)

    async def fii_adjustment(session):
        return await session.run_sync(FIIDIIAdjustmentConfig.from_database)

    async def regimes(session):
        return list((await session.execute(text(
            "SELECT logged_at, regime FROM market_regime_log ORDER BY logged_at"))).all())

    async def fii_rows(session):
        return list((await session.execute(
            select(FIIDIIData)
            .where(FIIDIIData.fii_net_cr.isnot(None), FIIDIIData.dii_net_cr.isnot(None))
            .order_by(FIIDIIData.data_date))).scalars())

    async def watchlists(session):
        picks: dict[date, list] = defaultdict(list)
        for day, symbol in (await session.execute(text(
                "SELECT selection_date, symbol FROM daily_watchlist ORDER BY rank"))).all():
            picks[day].append(symbol)
        return picks

    return SimpleNamespace(
        watchlists=await read(watchlists, {}),
        regimes=await read(regimes, []),
        fii_rows=await read(fii_rows, []),
        fii_bias=await read(fii_bias, None),
        fii_adjustment=await read(fii_adjustment, None),
    )


async def _event_gate(now: datetime):
    """The scan's event-calendar gate, as of ``now``; None if it can't be read."""
    from backend.core.event_gate import EventGateConfig, evaluate_events
    from backend.database import get_async_session
    try:
        async with get_async_session() as session:
            return await evaluate_events(
                session, now=now, symbol=None, config=EventGateConfig.defaults())
    except Exception as exc:
        logger.warning("Event gate check failed: %s", exc)
        return None


class _Market:
    """The history as the scan would have seen it at ``now``: nothing later.

    The candle still forming shows only its open.
    """

    def __init__(self, historical_data: dict, primary: str = "5M"):
        self.rows = {
            symbol: sorted(
                [int(c["timestamp"].timestamp()), c["open"], c["high"], c["low"],
                 c["close"], c["volume"]]
                for c in frames.get(primary, []))
            for symbol, frames in historical_data.items()
        }
        self.stamps = {s: [r[0] for r in rows] for s, rows in self.rows.items()}
        self.now = datetime.min.replace(tzinfo=IST)

    def visible(self, symbol: str, since: float) -> list:
        stamps = self.stamps.get(symbol, [])
        now = self.now.timestamp()
        rows = self.rows.get(symbol, [])[bisect_right(stamps, since - 1):bisect_right(stamps, now)]
        if rows and rows[-1][0] + 300 > now:
            stamp, opening, *_, volume = rows[-1]
            rows[-1] = [stamp, opening, opening, opening, opening, volume // 50]
        return rows

    def price(self, symbol: str) -> float | None:
        stamps = self.stamps.get(symbol, [])
        i = bisect_right(stamps, self.now.timestamp())
        if not i:
            return None
        row = self.rows[symbol][i - 1]
        return float(row[1] if row[0] + 300 > self.now.timestamp() else row[4])

    def bar(self, symbol: str) -> list | None:
        """The whole candle that opened in the five minutes up to ``now``."""
        now = self.now.timestamp()
        i = bisect_right(self.stamps.get(symbol, []), now)
        if not i or self.rows[symbol][i - 1][0] + 300 <= now:
            return None
        return self.rows[symbol][i - 1]

    def history(self, data: dict) -> dict:
        """What the scan and the trailing stop ask a FYERS client for."""
        if data["range_from"] == data["range_to"]:     # "today": the replayed day
            since = self.now.replace(hour=0, minute=0, second=0)
        else:
            since = datetime.fromisoformat(data["range_from"]).replace(tzinfo=IST)
        return {"s": "ok", "candles": self.visible(data["symbol"], since.timestamp())}


class FrozenBacktestEngine:
    """Replays historical candles through the paper scan's own decisions."""

    def __init__(self, config: BacktestConfig):
        self.config = config
        self.positions: list = []           # every PaperPosition of the run, in order
        self.equity_curve: list[dict[str, Any]] = []
        self.max_drawdown = 0.0
        self._peak = 0.0
        self._claims: set = set()
        self._saved: SimpleNamespace | None = None
        self._inputs = None                 # the scan's, read by run()

    def add(self, position) -> None:        # the exit code records a part-sale here
        self.positions.append(position)

    def _open(self) -> list:
        return [p for p in self.positions if p.status == "OPEN"]

    async def run(
        self,
        historical_data: dict[str, dict[str, list[dict[str, Any]]]],
        primary_timeframe: str = "5M",
    ) -> BacktestResult:
        """``historical_data`` is load_historical_data()'s: {symbol: {"5M": [...]}}."""
        config = self.config
        if config.settings is None:
            raise ValueError("A backtest needs the account's trading settings")
        market = _Market(historical_data, primary_timeframe)
        self._saved = await _saved_inputs()

        days: dict[date, set] = defaultdict(set)
        for stamps in market.stamps.values():
            for stamp in stamps:
                moment = datetime.fromtimestamp(stamp, IST)
                days[moment.date()].add(moment)
        replayed = [d for d in sorted(days) if not config.start_date or d >= config.start_date]
        if replayed:
            from backend.api.routes.paper_trading import _load_scan_inputs
            try:
                self._inputs = await _load_scan_inputs(
                    before=datetime.combine(replayed[0], time(0), IST))
            except Exception as exc:
                logger.error("Nothing replayed, the scan's inputs can't be read: %s", exc)
                return BacktestResult(job_id=config.job_id, error=str(exc))
        for day in replayed:
            await self._replay_day(market, day, sorted(days[day]))

        return self._result()

    async def _replay_day(self, market: _Market, day: date, bars: list) -> None:
        from backend.api.routes import paper_trading as scan
        from backend.core.fii_dii_adjustment import FIIDIIAdjuster
        from backend.core.fii_dii_bias import resolve_effective_bias
        from backend.core.market_calendar import is_trading_day
        from backend.core.pattern_detector import PatternDetector

        if not is_trading_day(datetime.combine(day, _SQUARE_OFF, IST)):
            return
        config, saved = self.config, self._saved
        seen = [r for r in saved.fii_rows
                if r.data_date < day and is_trading_day(r.data_date)][-30:]
        bias = resolve_effective_bias(seen, saved.fii_bias)
        rules = scan._ScanRules(
            detector=PatternDetector(),
            tq_cfg=self._inputs.quality,
            order_flow=lambda symbol, direction, candles:
                scan._candle_order_flow_score(candles, direction),
            fii_bias=bias.effective_bias if bias else None,
            fii_adjuster=FIIDIIAdjuster(saved.fii_adjustment),
        )
        halt = None
        for bar in bars:
            if bar.time() >= _SQUARE_OFF:
                break
            market.now = bar + timedelta(seconds=5)
            self._manage(market)
            rules = self._with_regime(rules, market.now)
            if halt is None:
                await self._enter(market, rules)
            halt = self._check_loss_limit(market, day, halt)
            self._mark_equity(market)
            market.now = bar + timedelta(seconds=299)
            self._walk_range(market)

        market.now = datetime.combine(day, _SQUARE_OFF, IST)
        self._close_all(market, "AUTO_SQUAREOFF")
        self._mark_equity(market)

    def _with_regime(self, rules, now: datetime):
        regime = "NEUTRAL"
        for logged_at, name in self._saved.regimes:
            if logged_at > now:
                break
            regime = name
        return replace(rules, regime=regime)

    def _manage(self, market: _Market) -> None:
        from backend.api.routes import paper_trading as scan
        outcome = {"positions_closed": 0}
        for position in self._open():
            price = market.price(position.symbol)
            decision = scan._exit_decision(
                market, position, price, stop=position.stop_loss,
                risk=scan._paper_risk(position),
                partial_done=(position.slippage_applied or 0) >= 0.5)
            if decision.reason == STOP_LOSS:     # gapped through: the open, never better
                decision = replace(decision, price=price)
            scan._apply_paper_exit(self, position, decision, outcome, market.now)

    def _walk_range(self, market: _Market) -> None:
        """Exits inside the candle, from the levels its range traded through."""
        from backend.api.routes import paper_trading as scan
        outcome = {"positions_closed": 0}

        def take(position, level: float, *reasons: str) -> None:
            decision = scan._exit_decision(
                market, position, level, stop=position.stop_loss,
                risk=scan._paper_risk(position),
                partial_done=(position.slippage_applied or 0) >= 0.5)
            if decision.reason in reasons:
                scan._apply_paper_exit(self, position, decision, outcome, market.now)

        for position in self._open():
            row = market.bar(position.symbol)
            if row is None:
                continue
            side = 1 if position.direction == "LONG" else -1
            high, low = row[2], row[3]
            worst, best = (low, high) if side > 0 else (high, low)
            risk, target_r = scan._paper_risk(position), float(position.target_r)
            take(position, worst, STOP_LOSS)
            # Nearest first: half at 1R lies on the way to the target.
            for r in sorted({min(1.0, target_r), target_r}):
                level = round(position.entry_price + side * r * risk, 2)
                if position.status != "OPEN" or side * (best - level) < 0:
                    break
                take(position, level, PARTIAL_1R, target_reason(target_r))
                if position.status == "OPEN" and position.stop_loss == position.entry_price:
                    take(position, worst, STOP_LOSS)   # the rest, at breakeven

    def _close_all(self, market: _Market, reason: str) -> None:
        from backend.api.routes import paper_trading as scan
        for position in self._open():
            scan._fill_paper_close(position, market.price(position.symbol), reason, market.now)

    def _state(self, market: _Market, day: date, halt: str | None):
        from backend.services.trading_account import state_from_rows
        self._record_costs()
        marks = {p.symbol: market.price(p.symbol) for p in self._open()}
        return state_from_rows(self.positions, PAPER, marks, day, set(), halt)

    def _record_costs(self) -> None:
        """Charges and net P&L of newly closed trades; the database does this on save."""
        from backend.core.charges import record_closed_trade_costs
        for position in self.positions:
            if position.status == "CLOSED" and position.net_pnl is None:
                record_closed_trade_costs(position)

    def _check_loss_limit(self, market: _Market, day: date, halt: str | None) -> str | None:
        from backend.core.trade_gate import over_loss_limit
        if halt is None and over_loss_limit(
                self._state(market, day, halt), self.config.settings):
            halt = "DAILY_LOSS_LIMIT"
        if halt:
            self._close_all(market, halt)
        return halt

    def _cooling_down(self, symbol: str, quality, now: datetime) -> bool:
        from backend.core.symbol_cooldown import evaluate_cooldown, pick_big_loss
        cfg = quality.symbol_cooldown
        if not cfg.enabled:
            return False
        since = now - timedelta(days=max(cfg.cooldown_days * 2, 7))
        losses = sorted(
            (p for p in self.positions if p.symbol == symbol and p.status == "CLOSED"
             and p.pnl < 0 and p.exit_time > since),
            key=lambda p: p.exit_time, reverse=True)[:5]
        capital = float(self.config.settings.total_capital)
        pnl, loss_r, at = pick_big_loss(losses, cfg, capital)
        return evaluate_cooldown(
            symbol=symbol, last_big_loss_pnl=pnl, last_big_loss_r=loss_r, last_loss_at=at,
            capital=capital, config=cfg, now=now).blocked

    async def _enter(self, market: _Market, rules) -> None:
        """The scan's entry phase."""
        from backend.api.routes import paper_trading as scan
        from backend.core.time_filter import check_entry_time

        now = market.now
        if now.time() >= _NEW_ENTRIES_END:
            return
        if not check_entry_time(rules.tq_cfg.time_filter, now=now).allowed:
            return
        size = 1.0
        event = await _event_gate(now)
        if event and event.action == "BLOCK":
            return
        if event and event.action == "RESIZE":
            size = event.size_multiplier

        counts = SimpleNamespace(funnel=defaultdict(int))
        notes = {"funnel": counts.funnel, "score_histogram": {}, "skipped_reasons": [],
                 "trades_skipped": 0, "patterns_found": 0}
        today = now.replace(hour=0, minute=0, second=0).timestamp()
        blocklist = self._inputs.blocklist(now=now, since=self.positions)
        picks = self._saved.watchlists.get(now.date(), [])
        for symbol in scan.order_by_priority(list(market.rows), picks):
            if not market.visible(symbol, today):      # nothing traded in it today
                continue
            if symbol in scan.BANNED_SYMBOLS or any(p.symbol == symbol for p in self._open()):
                continue
            if self._cooling_down(symbol, rules.tq_cfg, now):
                continue
            # Off the loop, as the scan does: the live safety monitor shares it.
            candles, error = await asyncio.to_thread(
                scan._fetch_scan_candles, market, symbol, now)
            ltp = candles.get("LTP")
            if error or len(candles["5M"]) < 5 or not ltp:
                continue
            async def take(signal, settings):
                return self._place(
                    market, rules, symbol, signal, ltp, size, settings[_ACCOUNT])

            await scan._scan_symbol(
                symbol, candles=candles, weights=self._inputs.weights,
                settings={_ACCOUNT: self.config.settings}, blocklist=blocklist,
                rules=rules, scan_result=notes, take=take)

    def _place(
        self, market, rules, symbol, signal, price: float, size: float, settings,
    ) -> bool:
        """``_place_trade`` and ``_place_paper`` for the one replayed account."""
        from backend.api.routes import paper_trading as scan
        from backend.core.sector_limits import check_sector_limits
        from backend.core.tick_size import round_stop
        from backend.core.trade_gate import Skip, plan_trade

        now = market.now
        held = [{"symbol": p.symbol, "direction": p.direction} for p in self._open()]
        if rules.tq_cfg.sector.enabled and not check_sector_limits(
                candidate_symbol=symbol, candidate_direction=signal.direction,
                open_positions=held, config=rules.tq_cfg.sector).allowed:
            return False
        plan = plan_trade(
            settings, self._state(market, now.date(), None),
            direction=signal.direction, entry=price,
            stop=round_stop(symbol, signal.stop, signal.direction),
            confidence=signal.confidence, size_multiplier=size)
        if isinstance(plan, Skip):
            return False
        claim = (symbol, signal.timeframe, signal.pattern, signal.direction, signal.candle_time)
        if claim in self._claims:
            return False
        self._claims.add(claim)
        position = scan._new_paper_position(
            _ACCOUNT, settings, plan, symbol, signal.timeframe,
            signal.direction, signal.pattern, signal.confidence)
        position.entry_time = now
        self.add(position)
        return True

    def _mark_equity(self, market: _Market) -> None:
        self._record_costs()
        capital = float(self.config.settings.total_capital)
        equity = capital
        for p in self.positions:
            if p.status == "CLOSED":
                equity += p.net_pnl
            else:
                sign = 1 if p.direction == "LONG" else -1
                equity += sign * (market.price(p.symbol) - p.entry_price) * p.quantity
        self.equity_curve.append({"timestamp": market.now, "equity": round(equity, 2)})
        self._peak = max(self._peak or capital, equity)
        if self._peak > 0:
            self.max_drawdown = max(self.max_drawdown,
                                    (self._peak - equity) / self._peak * 100)

    def _result(self) -> BacktestResult:
        trades = [{
            "symbol": p.symbol, "timeframe": p.timeframe, "direction": p.direction,
            "pattern_name": p.pattern_name, "entry_price": p.entry_price,
            "exit_price": p.exit_price, "stop_loss": p.stop_loss, "quantity": p.quantity,
            "confidence_score": p.confidence_score, "entry_time": p.entry_time or p.exit_time,
            "exit_time": p.exit_time, "exit_reason": p.exit_reason,
            "charges": p.charges, "net_pnl": p.net_pnl,
            "pnl": p.net_pnl,       # what the reports and the metrics add up
            "pnl_percent": round(p.net_pnl / (p.entry_price * p.quantity) * 100, 4),
        } for p in self.positions if p.status == "CLOSED"]
        return BacktestResult(
            job_id=self.config.job_id,
            total_trades=len(trades),
            winning_trades=sum(1 for t in trades if t["pnl"] > 0),
            losing_trades=sum(1 for t in trades if t["pnl"] <= 0),
            total_pnl=round(sum(t["pnl"] for t in trades), 2),
            max_drawdown=round(self.max_drawdown, 2),
            trades=trades,
        )


async def save_backtest_trades(
    db: AsyncSession, job_id: str, trades: list[dict[str, Any]]
) -> None:
    """Save backtest trades to database."""
    for trade in trades:
        bt = BacktestTrade(
            job_id=job_id,
            symbol=trade["symbol"],
            timeframe=trade["timeframe"],
            direction=trade["direction"],
            pattern_name=trade["pattern_name"],
            entry_price=trade["entry_price"],
            exit_price=trade["exit_price"],
            stop_loss=trade["stop_loss"],
            quantity=trade["quantity"],
            confidence_score=trade["confidence_score"],
            entry_time=trade["entry_time"],
            exit_time=trade["exit_time"],
            exit_reason=trade["exit_reason"],
            pnl=trade["pnl"],
            pnl_percent=trade["pnl_percent"],
        )
        db.add(bt)
    await db.commit()
    logger.info("Saved %d backtest trades for job %s", len(trades), job_id)
