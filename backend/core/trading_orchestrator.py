"""Trading Orchestrator — the main trading loop.

Coordinates all engines into a unified pipeline:
1. Daily stock selection → watchlist generation
2. Market regime classification (every 15 min)
3. On each candle close: pattern detection → regime filter → confidence scoring → risk check → order
4. Continuous exit monitoring for open positions
5. Auto square-off at 3:20 PM IST
6. FII/DII scraping at 7:00 PM IST

Uses APScheduler for cron-based scheduling and asyncio for the main event loop.
"""

import asyncio
import functools
import json
import logging
import uuid
from datetime import datetime, time as dt_time, timezone, timedelta
from typing import Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from backend.core.dimension_integration_engine import (
    ConfidenceLevel,
    DimensionIntegrationEngine,
    DimensionWeightConfig,
)
from backend.core.kill_switch import KillSwitchManager
from backend.core.market_calendar import is_trading_day
from backend.core.market_regime import MarketRegimeClassifier, MarketRegime
from backend.core.pattern_detector import PatternDetector
from backend.core.pattern_filter import RegimePatternFilter
from backend.core.risk_manager import RiskManager
from backend.core.trading_settings import DEFAULT_CONFIDENCE_THRESHOLD
from backend.core.timeframe_scanner import TimeframeScanner, ScannerConfig

logger = logging.getLogger(__name__)

# IST offset = UTC+5:30
IST = timezone(timedelta(hours=5, minutes=30))

MARKET_OPEN = dt_time(9, 15)
MARKET_CLOSE = dt_time(15, 30)
NEW_TRADE_CUTOFF = dt_time(15, 0)
AUTO_SQUAREOFF_TIME = dt_time(15, 20)
SQUAREOFF_RETRY_FROM = dt_time(15, 20, 10)


class TradingOrchestrator:
    """Main trading loop. Coordinates all engines.

    Daily schedule (IST):
    - 9:10 AM: Run stock_selector → daily watchlist
    - 9:15 AM: Subscribe WebSocket for watchlist symbols
    - 9:15-9:45 AM: ORB detector captures opening ranges
    - Every 15 min: Market regime classifier on Nifty
    - Every candle close (5m/15m/1h): Full scan pipeline
    - Continuously: Exit manager monitors open positions
    - 3:20 PM: Auto square-off all positions
    - 7:00 PM: FII/DII scraper
    """

    def __init__(
        self,
        kill_switch: KillSwitchManager,
        risk_manager: RiskManager,
        pattern_detector: Optional[PatternDetector] = None,
        pattern_filter: Optional[RegimePatternFilter] = None,
        dimension_engine: Optional[DimensionIntegrationEngine] = None,
        regime_classifier: Optional[MarketRegimeClassifier] = None,
        scanner: Optional[TimeframeScanner] = None,
    ) -> None:
        self.kill_switch = kill_switch
        self.risk_manager = risk_manager
        self.pattern_detector = pattern_detector or PatternDetector()
        self.pattern_filter = pattern_filter or RegimePatternFilter()
        self.dimension_engine = dimension_engine or DimensionIntegrationEngine()
        self.regime_classifier = regime_classifier or MarketRegimeClassifier()
        self.scanner = scanner or TimeframeScanner(self.pattern_detector)

        self._scheduler: Optional[AsyncIOScheduler] = None
        self._running = False
        self._current_regime = MarketRegime.NEUTRAL
        self._active_accounts: list = []
        self._exit_task: Optional[asyncio.Task] = None

        # Pluggable callbacks for order execution and data fetching
        self._execute_order_fn = None
        self._fetch_candles_fn = None
        self._fetch_positions_fn = None
        self._close_position_fn = None
        self._audit_log_fn = None
        self._check_paper_mode_fn = None
        self._record_paper_trade_fn = None
        self._run_live_scan_fn = None
        self._run_daily_auth_fn = None
        self._auto_square_off_fn = None
        self._run_stock_selection_fn = None
        self._run_regime_check_fn = None
        self._run_fii_dii_fn = None
        self._rotate_journal_fn = None
        self._run_symbol_master_fn = None
        self._run_loss_monitor_fn = None

    def set_execute_order(self, fn):
        """Set the async callback for placing orders."""
        self._execute_order_fn = fn

    def set_fetch_candles(self, fn):
        """Set the async callback for fetching candle data."""
        self._fetch_candles_fn = fn

    def set_fetch_positions(self, fn):
        """Set the async callback for fetching open positions."""
        self._fetch_positions_fn = fn

    def set_close_position(self, fn):
        """Set the async callback for closing a position."""
        self._close_position_fn = fn

    def set_audit_log(self, fn):
        """Set the async callback for audit logging."""
        self._audit_log_fn = fn

    def set_check_paper_mode(self, fn):
        """Set the async callback for checking paper trading mode."""
        self._check_paper_mode_fn = fn

    def set_record_paper_trade(self, fn):
        """Set the async callback for recording paper trades."""
        self._record_paper_trade_fn = fn

    def set_run_live_scan(self, fn):
        """Set the async callback for live paper trading scan."""
        self._run_live_scan_fn = fn

    def set_run_daily_auth(self, fn):
        """Set the async callback for daily FYERS re-authentication."""
        self._run_daily_auth_fn = fn

    def set_auto_square_off(self, fn):
        """Set the async callback for auto square-off."""
        self._auto_square_off_fn = fn

    def set_run_stock_selection(self, fn):
        """Set the async callback for daily stock selection."""
        self._run_stock_selection_fn = fn

    def set_run_regime_check(self, fn):
        """Set the async callback for market regime classification."""
        self._run_regime_check_fn = fn

    def set_rotate_journal(self, fn):
        """The order journal is archived only by this job, after market close."""
        self._rotate_journal_fn = fn

    async def rotate_journal(self) -> None:
        if self._rotate_journal_fn:
            try:
                await self._rotate_journal_fn()
            except Exception as exc:
                logger.error("Order journal not archived: %s", exc)

    def set_run_fii_dii(self, fn):
        """Set the async callback for FII/DII data scraping."""
        self._run_fii_dii_fn = fn

    def set_run_symbol_master(self, fn):
        """Set the async callback that loads tick sizes."""
        self._run_symbol_master_fn = fn

    def set_run_loss_monitor(self, fn):
        """Set the async callback that enforces the daily loss limit."""
        self._run_loss_monitor_fn = fn

    def set_active_accounts(self, accounts: list):
        """Set the list of active trading accounts."""
        self._active_accounts = accounts

    # --- Lifecycle ---

    @staticmethod
    def _on_trading_days(job):
        """Wrap a scheduled job so it does nothing on weekends/NSE holidays."""
        @functools.wraps(job)
        async def run():
            now = datetime.now(IST)
            if not is_trading_day(now):
                logger.info("Skipping %s: %s is not a trading day", job.__name__, now.date())
                return
            await job()
        return run

    def start_scheduler(self) -> None:
        """Start the APScheduler with all cron jobs."""
        self._scheduler = AsyncIOScheduler(timezone="Asia/Kolkata")

        # Deliberately NOT gated on trading days: daily auth (the dashboard needs
        # a token every day) and the square-off (a wrong entry in the holiday
        # list must never strand open positions).

        # Every 20 s in market hours: daily loss limit
        self._scheduler.add_job(
            self.run_loss_monitor, "cron",
            second="*/20", hour="9-15", id="loss_limit",
            max_instances=1, coalesce=True, misfire_grace_time=15,
        )
        # ...without an "Executing job" line each time.
        logging.getLogger("apscheduler.executors.default").setLevel(logging.WARNING)

        # 8:45 AM IST: tick sizes from the FYERS symbol master
        self._scheduler.add_job(
            self.run_symbol_master, "cron",
            hour=8, minute=45, id="symbol_master", misfire_grace_time=1800,
        )

        # 9:00 AM IST: Daily FYERS re-authentication (tokens expire every 24h)
        self._scheduler.add_job(
            self.run_daily_auth, "cron",
            hour=9, minute=0, id="daily_auth",
        )

        # 9:10 AM IST: Daily stock selection
        self._scheduler.add_job(
            self._on_trading_days(self.run_stock_selection), "cron",
            hour=9, minute=10, id="stock_selection",
        )

        # Every 15 min during market hours: Market regime check
        self._scheduler.add_job(
            self._on_trading_days(self.run_regime_check), "cron",
            minute="*/15", hour="9-15", id="regime_check",
        )

        # 3:20 PM IST: Auto square-off all positions
        self._scheduler.add_job(
            self.auto_square_off, "cron",
            hour=15, minute=20, id="auto_squareoff",
            # APScheduler's default drops a run that starts >1s late; a busy
            # event loop must not cost us the square-off.
            misfire_grace_time=300,
        )

        # Every 5 min during market hours: Live candle scan for paper trading
        # 5s past the boundary, so the candle that just ended is complete.
        # A scan takes ~2-2.5 min, so never start a second one on top of it.
        self._scheduler.add_job(
            self._on_trading_days(self.run_live_scan), "cron",
            minute="*/5", second=5, hour="9-15", id="live_scan",
            max_instances=1, coalesce=True, misfire_grace_time=60,
        )

        # 4:00 PM IST, after the close: archive a finished order journal. The only
        # place it is rotated: never in trading hours.
        self._scheduler.add_job(
            self.rotate_journal, "cron",
            hour=16, minute=0, id="journal_rotation",
            max_instances=1, coalesce=True, misfire_grace_time=3600,
        )

        # 7:00 PM IST: FII/DII data scrape
        self._scheduler.add_job(
            self._on_trading_days(self.run_fii_dii_scrape), "cron",
            hour=19, minute=0, id="fii_dii_scrape",
        )

        self._scheduler.start()
        self._running = True
        logger.info("TradingOrchestrator scheduler started")

    def stop(self) -> None:
        """Stop all trading activity."""
        self._running = False
        if self._exit_task and not self._exit_task.done():
            self._exit_task.cancel()
        if self._scheduler:
            self._scheduler.shutdown(wait=False)
            self._scheduler = None
        self.scanner.stop()
        logger.info("TradingOrchestrator stopped")

    @property
    def is_running(self) -> bool:
        return self._running

    # --- Market Hours ---

    @staticmethod
    def is_market_open() -> bool:
        """Check if IST time is within market hours."""
        now_ist = datetime.now(IST).time()
        return MARKET_OPEN <= now_ist <= MARKET_CLOSE

    @staticmethod
    def is_new_trade_allowed() -> bool:
        """Check if new trades can be initiated (before cutoff)."""
        now_ist = datetime.now(IST).time()
        return MARKET_OPEN <= now_ist <= NEW_TRADE_CUTOFF

    # --- Core Pipeline ---

    async def on_candle_close(
        self,
        symbol: str,
        timeframe: str,
        candles: list,
    ) -> None:
        """Main pipeline triggered on every candle close.

        Steps:
        1. Pattern detection
        2. Market regime filter
        3. 6-dimension confidence scoring
        4. Risk validation (per account)
        5. Order placement
        6. Audit logging for every trade and skip
        """
        if not self._running or self.kill_switch._global_stop:
            return

        if not self.is_new_trade_allowed():
            return

        # 1. Pattern detection
        scan_results = self.scanner.scan_timeframe(timeframe, {symbol: candles})
        patterns = []
        for sr in scan_results:
            patterns.extend(sr.patterns)

        if not patterns:
            return

        # 2. Market regime filter
        filtered = []
        for p in patterns:
            result = self.pattern_filter.evaluate(p, self._current_regime)
            if result.allowed:
                filtered.append(p)
            else:
                await self._log_skip(
                    symbol, timeframe, p.name, p.confidence,
                    f"REGIME_FILTER: {result.reason}", None,
                )

        if not filtered:
            return

        # 3. Score and gate each pattern
        for pattern in filtered:
            score_result = self.dimension_engine.integrate(
                symbol=symbol, timeframe=timeframe,
            )

            if score_result.final_score < DEFAULT_CONFIDENCE_THRESHOLD:
                await self._log_skip(
                    symbol, timeframe, pattern.name,
                    score_result.final_score,
                    f"LOW_CONFIDENCE: {score_result.confidence_level}",
                    None,
                )
                continue

            # 4. Risk validation for each active account
            for account in self._active_accounts:
                account_id = getattr(account, "id", str(account))

                if self.kill_switch.is_account_stopped(account_id):
                    await self._log_skip(
                        symbol, timeframe, pattern.name,
                        score_result.final_score,
                        "KILL_SWITCH_ACTIVE", account_id,
                    )
                    continue

                risk_result = self.risk_manager.calculate_position_size(
                    capital=getattr(account, "capital_amount", 100000),
                    sl_distance=abs(float(pattern.entry_price) - float(pattern.stop_loss)),
                    confidence_modifier=1.0,
                    account_id=account_id,
                )

                if not risk_result.trade_allowed:
                    await self._log_skip(
                        symbol, timeframe, pattern.name,
                        score_result.final_score,
                        f"RISK_BLOCKED: {risk_result.block_reason}",
                        account_id,
                    )
                    continue

                # 5. Execute trade
                await self._execute_trade(
                    account_id=account_id,
                    symbol=symbol,
                    timeframe=timeframe,
                    pattern=pattern,
                    quantity=risk_result.quantity,
                    score=score_result,
                )

    async def _execute_trade(
        self,
        account_id: str,
        symbol: str,
        timeframe: str,
        pattern,
        quantity: int,
        score,
    ) -> None:
        """Execute a trade — paper or live based on config.

        CRITICAL SAFETY: When paper_trading_enabled=true (or on any config
        read failure), trades are simulated locally. The FYERS API is NEVER
        called in paper mode.
        """
        paper_mode = await self._is_paper_trading_enabled()

        if paper_mode:
            # --- PAPER TRADE: simulate locally, never touch broker ---
            trade = await self._simulate_paper_trade(
                account_id=account_id,
                symbol=symbol,
                direction=pattern.direction.value,
                entry_price=float(pattern.entry_price),
                stop_loss=float(pattern.stop_loss),
                quantity=quantity,
                pattern_name=pattern.name,
                confidence_score=score.final_score,
                timeframe=timeframe,
                max_exit_candles=pattern.max_exit_candles,
            )
            logger.info(
                "PAPER trade: %s %s %s qty=%d entry=%.2f sl=%.2f conf=%d",
                symbol, pattern.direction.value, pattern.name,
                quantity, float(pattern.entry_price),
                float(pattern.stop_loss), score.final_score,
            )
        else:
            # --- LIVE TRADE: call FYERS via callback ---
            if self._execute_order_fn:
                try:
                    await self._execute_order_fn(
                        account_id=account_id,
                        symbol=symbol,
                        direction=pattern.direction.value,
                        quantity=quantity,
                        entry_price=float(pattern.entry_price),
                        stop_loss=float(pattern.stop_loss),
                    )
                    logger.info(
                        "LIVE trade: %s %s %s qty=%d entry=%.2f sl=%.2f conf=%d",
                        symbol, pattern.direction.value, pattern.name,
                        quantity, float(pattern.entry_price),
                        float(pattern.stop_loss), score.final_score,
                    )
                except Exception as e:
                    logger.error("Order placement failed for %s: %s", symbol, e)
                    return

        # Log every trade (paper or live)
        await self._log_trade(
            symbol, timeframe, pattern.name,
            score.final_score, account_id,
            f"Mode={'PAPER' if paper_mode else 'LIVE'}, "
            f"Pattern={pattern.name}, Direction={pattern.direction.value}, "
            f"Entry={pattern.entry_price}, SL={pattern.stop_loss}, Qty={quantity}",
        )

    async def _is_paper_trading_enabled(self) -> bool:
        """Check paper trading flag from DB config.

        Returns True (paper mode) on ANY error — fail-safe default.
        """
        if self._check_paper_mode_fn:
            try:
                return await self._check_paper_mode_fn()
            except Exception:
                pass
        # Default: paper mode ON for safety
        return True

    async def _simulate_paper_trade(
        self,
        account_id: str,
        symbol: str,
        direction: str,
        entry_price: float,
        stop_loss: float,
        quantity: int,
        pattern_name: str,
        confidence_score: int,
        timeframe: str,
        max_exit_candles: int,
    ) -> dict:
        """Record a simulated paper trade via callback."""
        trade_data = {
            "id": str(uuid.uuid4()),
            "account_id": account_id,
            "symbol": symbol,
            "direction": direction,
            "entry_price": entry_price,
            "stop_loss": stop_loss,
            "quantity": quantity,
            "pattern_name": pattern_name,
            "confidence_score": confidence_score,
            "timeframe": timeframe,
            "max_exit_candles": max_exit_candles,
            "is_paper": True,
            "status": "OPEN",
        }
        if self._record_paper_trade_fn:
            try:
                await self._record_paper_trade_fn(trade_data)
            except Exception as e:
                logger.error("Failed to record paper trade: %s", e)
        return trade_data

    # --- Scheduled Jobs ---

    async def run_daily_auth(self) -> None:
        """Re-authenticate all FYERS accounts daily at 9:00 AM IST.

        FYERS access tokens expire every 24 hours. This job runs before
        market open to ensure all accounts have fresh tokens.
        """
        logger.info("Running daily FYERS re-authentication")
        if self._run_daily_auth_fn:
            try:
                await self._run_daily_auth_fn()
                logger.info("Daily FYERS re-authentication completed")
            except Exception as e:
                logger.error("Daily FYERS re-authentication failed: %s", e)

    async def run_loss_monitor(self) -> None:
        """Enforce daily loss limits. Runs even when the kill switch is on."""
        now = datetime.now(IST)
        if not (self.is_market_open() and is_trading_day(now)):
            return
        if self._run_loss_monitor_fn:
            try:
                await self._run_loss_monitor_fn()
            except Exception as e:
                logger.error("Loss limit check failed: %s", e)
        # The 15:20 square-off runs once. If FYERS was unreachable then, keep
        # trying until the market closes. (Nothing open: does nothing.)
        if now.time() >= SQUAREOFF_RETRY_FROM and self._auto_square_off_fn:
            try:
                await self._auto_square_off_fn()
            except Exception as e:
                logger.error("Auto square-off retry failed: %s", e)

    async def run_symbol_master(self) -> None:
        """Load the day's tick sizes before the market opens."""
        if self._run_symbol_master_fn:
            try:
                await self._run_symbol_master_fn()
            except Exception as e:
                logger.error("Symbol master load failed: %s", e)

    async def run_stock_selection(self) -> None:
        """Run daily stock selection at 9:10 AM IST."""
        logger.info("Running daily stock selection")
        if self._run_stock_selection_fn:
            try:
                await self._run_stock_selection_fn()
            except Exception as e:
                logger.error("Stock selection failed: %s", e)

    async def run_regime_check(self) -> None:
        """Run market regime classification every 15 minutes."""
        if not self.is_market_open():
            return
        logger.info("Running market regime check")
        if self._run_regime_check_fn:
            try:
                regime = await self._run_regime_check_fn()
                if regime:
                    self.update_regime(regime)
            except Exception as e:
                logger.error("Regime check failed: %s", e)

    async def auto_square_off(self) -> None:
        """Force close all open paper positions at 3:20 PM IST."""
        logger.info("Auto square-off triggered at 3:20 PM IST")
        if self._auto_square_off_fn:
            try:
                await self._auto_square_off_fn()
            except Exception as e:
                logger.error("Auto square-off failed: %s", e)

    async def run_live_scan(self) -> None:
        """Fetch latest candles and run pattern scan for paper trading.

        Runs every 5 minutes during market hours. Fetches recent 5M candles
        from FYERS, detects patterns, scores with indicators, opens paper trades.
        """
        if not self._running or self.kill_switch._global_stop:
            return
        if not self.is_market_open():
            return

        logger.info("Running live paper trading scan")
        if self._run_live_scan_fn:
            try:
                await self._run_live_scan_fn()
            except Exception as e:
                logger.error("Live scan failed: %s", e)

    async def run_fii_dii_scrape(self) -> None:
        """Scrape FII/DII data at 7:00 PM IST."""
        logger.info("Running FII/DII data scrape")
        if self._run_fii_dii_fn:
            try:
                await self._run_fii_dii_fn()
            except Exception as e:
                logger.error("FII/DII scrape failed: %s", e)

    # --- Exit Monitoring ---

    async def start_exit_monitoring(self) -> None:
        """Start continuous exit monitoring loop."""
        self._exit_task = asyncio.create_task(self._monitor_exits())

    async def _monitor_exits(self) -> None:
        """Check all open positions against exit rules every second."""
        logger.info("Exit monitoring loop started")
        while self._running and self.is_market_open():
            try:
                if self._fetch_positions_fn:
                    for account in self._active_accounts:
                        account_id = getattr(account, "id", str(account))
                        positions = await self._fetch_positions_fn(account_id)
                        for pos in positions:
                            # Exit checks would be called here when wired
                            pass
            except Exception as e:
                logger.error("Exit monitoring error: %s", e)
            await asyncio.sleep(1)
        logger.info("Exit monitoring loop ended (market closed or stopped)")

    # --- Audit Logging ---

    async def _log_skip(
        self, symbol: str, timeframe: str, pattern_name: str,
        score: int, reason: str, account_id: Optional[str],
    ) -> None:
        """Log a skipped trade with full reasoning."""
        logger.info(
            "Trade SKIPPED: %s %s pattern=%s score=%d reason=%s account=%s",
            symbol, timeframe, pattern_name, score, reason,
            account_id or "N/A",
        )
        if self._audit_log_fn:
            await self._audit_log_fn(
                event_type="TRADE_DECISION",
                symbol=symbol,
                timeframe=timeframe,
                pattern=pattern_name,
                score=score,
                trade_executed=False,
                reason=reason,
                account_id=account_id,
            )

    async def _log_trade(
        self, symbol: str, timeframe: str, pattern_name: str,
        score: int, account_id: str, details: str,
    ) -> None:
        """Log an executed trade."""
        if self._audit_log_fn:
            await self._audit_log_fn(
                event_type="TRADE_ENTRY",
                symbol=symbol,
                timeframe=timeframe,
                pattern=pattern_name,
                score=score,
                trade_executed=True,
                reason=details,
                account_id=account_id,
            )

    def update_regime(self, regime: MarketRegime) -> None:
        """Update the current market regime (called by regime check job)."""
        old = self._current_regime
        self._current_regime = regime
        if old != regime:
            logger.info("Market regime changed: %s → %s", old.value, regime.value)
