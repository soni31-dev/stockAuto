"""Paper trading API endpoints.

Story 17.1 & 17.2: Paper Trading Mode and Performance Tracking
"""

import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.dependencies import get_current_user, get_db
from backend.core.performance_tracker import evaluate_success_criteria
from backend.database import get_async_session
from backend.models.paper_position import PaperPosition
from backend.services.paper_trading import (
    get_open_paper_positions,
    get_paper_trading_summary,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/paper-trading", tags=["paper-trading"])

# Track scan state
_scan_status = {"running": False, "last_run": None, "last_result": None}


@router.get("/positions")
async def list_paper_positions(
    account_id: Optional[int] = Query(None),
    status: str = Query("OPEN"),
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List paper trading positions."""
    conditions = []
    if status:
        conditions.append(PaperPosition.status == status)
    if account_id is not None:
        conditions.append(PaperPosition.account_id == account_id)

    result = await db.execute(
        select(PaperPosition)
        .where(and_(*conditions) if conditions else True)
        .order_by(PaperPosition.created_at.desc())
        .limit(100)
    )
    positions = result.scalars().all()

    return {
        "positions": [
            {
                "id": p.id,
                "account_id": p.account_id,
                "symbol": p.symbol,
                "timeframe": p.timeframe,
                "direction": p.direction,
                "quantity": p.quantity,
                "entry_price": p.entry_price,
                "current_price": p.current_price,
                "stop_loss": p.stop_loss,
                "status": p.status,
                "pnl": p.pnl,
                "pnl_percent": p.pnl_percent,
                "pattern_name": p.pattern_name,
                "confidence_score": p.confidence_score,
                "slippage_applied": p.slippage_applied,
                "entry_time": p.entry_time.isoformat() if p.entry_time else None,
                "exit_time": p.exit_time.isoformat() if p.exit_time else None,
                "exit_reason": p.exit_reason,
            }
            for p in positions
        ],
        "count": len(positions),
    }


@router.get("/summary")
async def paper_trading_summary(
    account_id: Optional[int] = Query(None),
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get paper trading P&L summary from paper_positions table."""
    # Count all paper positions (OPEN + CLOSED)
    total = await db.execute(select(func.count()).select_from(PaperPosition))
    total_count = total.scalar() or 0

    closed = await db.execute(
        select(func.count()).select_from(PaperPosition).where(PaperPosition.status == "CLOSED")
    )
    closed_count = closed.scalar() or 0

    open_count = total_count - closed_count

    winners = await db.execute(
        select(func.count()).select_from(PaperPosition).where(
            PaperPosition.status == "CLOSED", PaperPosition.pnl > 0
        )
    )
    winner_count = winners.scalar() or 0

    total_pnl = await db.execute(
        select(func.coalesce(func.sum(PaperPosition.pnl), 0)).where(PaperPosition.status == "CLOSED")
    )
    pnl_sum = float(total_pnl.scalar() or 0)

    win_rate = (winner_count / closed_count * 100) if closed_count > 0 else 0.0

    # Capital invested in open positions
    invested_result = await db.execute(
        select(func.coalesce(func.sum(PaperPosition.entry_price * PaperPosition.quantity), 0))
        .where(PaperPosition.status == "OPEN")
    )
    total_invested = float(invested_result.scalar() or 0)

    PAPER_CAPITAL = 500000  # Must match the scan's capital

    return {
        "total_trades": total_count,
        "open_trades": open_count,
        "closed_trades": closed_count,
        "winning_trades": winner_count,
        "losing_trades": closed_count - winner_count,
        "total_pnl": round(pnl_sum, 2),
        "win_rate": round(win_rate, 1),
        "avg_pnl": round(pnl_sum / closed_count, 2) if closed_count > 0 else 0.0,
        "paper_capital": PAPER_CAPITAL,
        "capital_invested": round(total_invested, 2),
        "capital_available": round(PAPER_CAPITAL - total_invested, 2),
    }


@router.get("/success-criteria")
async def success_criteria_report(
    account_id: Optional[int] = Query(None),
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Evaluate paper trading performance against 5 success criteria.

    Story 17.2: Performance Tracking Against 5 Success Criteria
    """
    conditions = [PaperPosition.status == "CLOSED"]
    if account_id is not None:
        conditions.append(PaperPosition.account_id == account_id)

    result = await db.execute(
        select(PaperPosition).where(and_(*conditions))
        .order_by(PaperPosition.entry_time)
    )
    closed_positions = result.scalars().all()

    trades = [
        {
            "pnl": p.pnl or 0,
            "entry_time": p.entry_time,
            "entry_price": p.entry_price,
            "stop_loss": p.stop_loss,
            "quantity": p.quantity,
        }
        for p in closed_positions
    ]

    report = evaluate_success_criteria(trades, account_id=account_id)
    return report.to_dict()


@router.get("/closed")
async def list_closed_positions(
    limit: int = Query(50),
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List recently closed paper positions."""
    result = await db.execute(
        select(PaperPosition)
        .where(PaperPosition.status == "CLOSED")
        .order_by(PaperPosition.exit_time.desc())
        .limit(limit)
    )
    positions = result.scalars().all()
    return {
        "positions": [
            {
                "id": p.id,
                "symbol": p.symbol,
                "direction": p.direction,
                "quantity": p.quantity,
                "entry_price": p.entry_price,
                "exit_price": p.exit_price,
                "pnl": p.pnl,
                "exit_reason": p.exit_reason,
                "pattern_name": p.pattern_name,
                "confidence_score": p.confidence_score,
                "entry_time": p.entry_time.isoformat() if p.entry_time else None,
                "exit_time": p.exit_time.isoformat() if p.exit_time else None,
                "invested": round((p.entry_price or 0) * (p.quantity or 0), 2),
            }
            for p in positions
        ],
        "count": len(positions),
    }


@router.get("/scan-status")
async def get_scan_status(username: str = Depends(get_current_user)):
    """Get the current paper trading scan status."""
    return _scan_status


@router.post("/run-scan")
async def run_paper_trading_scan(
    background_tasks: BackgroundTasks,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Manually trigger a paper trading scan.

    Fetches recent candles from FYERS for Nifty 50 stocks, runs pattern
    detection + confidence scoring + risk validation, and records any
    qualifying trades as paper positions.
    """
    if _scan_status["running"]:
        raise HTTPException(status_code=409, detail="Scan already running")

    _scan_status["running"] = True
    _scan_status["last_result"] = None
    background_tasks.add_task(_execute_paper_scan)
    return {"status": "started", "message": "Paper trading scan started"}


def _get_fyers_client():
    """Get an authenticated FYERS client."""
    from backend.services.account_auth_manager import get_account_auth_manager
    mgr = get_account_auth_manager()
    for acct_id in mgr.authenticated_account_ids:
        manager = mgr._managers.get(acct_id)
        if manager and hasattr(manager, "_fyers_model") and manager._fyers_model:
            return manager._fyers_model
    return None


def _fetch_candles(fyers_client, symbol: str, resolution: str, days: int) -> list:
    """Fetch candles from FYERS API."""
    IST = timezone(timedelta(hours=5, minutes=30))
    end_date = date.today()
    start_date = end_date - timedelta(days=days)
    data = {
        "symbol": symbol, "resolution": resolution,
        "date_format": "1", "range_from": str(start_date),
        "range_to": str(end_date), "cont_flag": "1",
    }
    response = fyers_client.history(data=data)
    if response.get("s") != "ok":
        return []
    from backend.core.pattern_detector import CandleData
    tf_map = {"5": "5M", "15": "15M", "60": "1H"}
    return [
        CandleData(
            open=Decimal(str(c[1])), high=Decimal(str(c[2])),
            low=Decimal(str(c[3])), close=Decimal(str(c[4])),
            volume=int(c[5]), symbol=symbol, timeframe=tf_map.get(resolution, "5M"),
            timestamp=datetime.fromtimestamp(c[0], tz=timezone(timedelta(hours=5, minutes=30))),
        )
        for c in response.get("candles", [])
    ]


def _compute_indicators(candles, direction: str) -> dict:
    """Compute EMA, RSI, MACD, VWAP scores from candle data."""
    closes = [float(c.close) for c in candles]
    highs = [float(c.high) for c in candles]
    lows = [float(c.low) for c in candles]
    volumes = [c.volume for c in candles]

    from backend.core.indicators.ema_engine import EMACalculator
    from backend.core.indicators.rsi_engine import RSICalculator
    from backend.core.indicators.macd_engine import MACDCalculator
    from backend.core.indicators.atr_engine import ATRCalculator

    ema_calc, rsi_calc, macd_calc, atr_calc = EMACalculator(), RSICalculator(), MACDCalculator(), ATRCalculator()

    # EMA score (max 25): price alignment with fast/slow EMA
    ema_score = 0
    ema_fast = ema_calc.calculate_ema(closes, 9)
    ema_slow = ema_calc.calculate_ema(closes, 20)
    if ema_fast and ema_slow:
        if direction == "LONG":
            if closes[-1] > ema_fast[-1] > ema_slow[-1]:
                ema_score = 25
            elif closes[-1] > ema_fast[-1]:
                ema_score = 15
            elif ema_fast[-1] > ema_slow[-1]:
                ema_score = 10
        else:
            if closes[-1] < ema_fast[-1] < ema_slow[-1]:
                ema_score = 25
            elif closes[-1] < ema_fast[-1]:
                ema_score = 15
            elif ema_fast[-1] < ema_slow[-1]:
                ema_score = 10

    # RSI score (max 20): optimal zone for direction
    rsi_score = 0
    rsi_values = rsi_calc.calculate_rsi(closes, 14)
    if rsi_values:
        rsi = rsi_values[-1]
        if direction == "LONG":
            if 40 <= rsi <= 60:
                rsi_score = 20  # Sweet spot
            elif 30 <= rsi <= 70:
                rsi_score = 12
            elif rsi < 30:
                rsi_score = 15  # Oversold bounce
        else:
            if 40 <= rsi <= 60:
                rsi_score = 20
            elif 30 <= rsi <= 70:
                rsi_score = 12
            elif rsi > 70:
                rsi_score = 15  # Overbought drop

    # MACD score (max 20): histogram momentum
    macd_score = 0
    macd_line, signal_line, hist = macd_calc.calculate_macd(closes, 12, 26, 9)
    if hist and len(hist) >= 2:
        if direction == "LONG":
            if hist[-1] > 0 and hist[-1] > hist[-2]:
                macd_score = 20  # Positive and accelerating
            elif hist[-1] > hist[-2]:
                macd_score = 12  # Just accelerating
        else:
            if hist[-1] < 0 and hist[-1] < hist[-2]:
                macd_score = 20
            elif hist[-1] < hist[-2]:
                macd_score = 12

    # S/R + VWAP score (max 20): price near VWAP = support
    sr_vwap_score = 0
    if len(closes) >= 20 and volumes:
        # Simple VWAP: sum(price*vol) / sum(vol) over last 50 candles
        recent = min(50, len(closes))
        vwap_num = sum(closes[-recent + i] * volumes[-recent + i] for i in range(recent))
        vwap_den = sum(volumes[-recent:])
        if vwap_den > 0:
            vwap = vwap_num / vwap_den
            dist_pct = abs(closes[-1] - vwap) / vwap * 100
            if direction == "LONG" and closes[-1] >= vwap and dist_pct < 1.0:
                sr_vwap_score = 15  # Near VWAP from above
            elif direction == "SHORT" and closes[-1] <= vwap and dist_pct < 1.0:
                sr_vwap_score = 15
            elif dist_pct < 0.5:
                sr_vwap_score = 10  # Very close to VWAP

    return {
        "ema": ema_score, "rsi": rsi_score, "macd": macd_score,
        "sr_vwap": sr_vwap_score, "rsi_value": rsi_values[-1] if rsi_values else 0,
    }


async def _execute_paper_scan():
    """Background task: multi-timeframe scan with full indicator scoring."""
    IST = timezone(timedelta(hours=5, minutes=30))
    scan_result = {
        "symbols_scanned": 0,
        "patterns_found": 0,
        "trades_opened": 0,
        "trades_skipped": 0,
        "skipped_reasons": [],
        "positions_updated": 0,
        "positions_closed": 0,
        "sl_hits": 0,
        "profit_targets": 0,
        "partial_exits": 0,
        "trailing_updates": 0,
        "errors": [],
    }

    try:
        fyers_client = _get_fyers_client()
        if not fyers_client:
            scan_result["errors"].append("No authenticated FYERS account")
            return

        from backend.services.stock_universe import NIFTY_50_FALLBACK
        from backend.core.pattern_detector import PatternDetector
        from backend.core.dimension_integration_engine import DimensionIntegrationEngine
        from backend.core.timeframe_scanner import TimeframeScanner

        detector = PatternDetector()
        dim_engine = DimensionIntegrationEngine()
        scanner = TimeframeScanner(detector)
        symbols = NIFTY_50_FALLBACK[:20]

        # --- PHASE 1: Update positions — price, SL, profit targets, trailing ---
        try:
            db_upd = get_async_session()
            async with db_upd as session:
                open_positions = await session.execute(
                    select(PaperPosition).where(PaperPosition.status == "OPEN")
                )
                open_pos = open_positions.scalars().all()

                for pos in open_pos:
                    try:
                        quote = fyers_client.quotes(data={"symbols": pos.symbol})
                        if quote.get("s") != "ok" or not quote.get("d"):
                            continue

                        ltp = quote["d"][0]["v"]["lp"]
                        pos.current_price = ltp

                        # Calculate P&L
                        if pos.direction == "LONG":
                            pnl_per_share = ltp - pos.entry_price
                        else:
                            pnl_per_share = pos.entry_price - ltp
                        pos.pnl = round(pnl_per_share * pos.quantity, 2)
                        if pos.entry_price > 0:
                            pos.pnl_percent = round(pos.pnl / (pos.entry_price * pos.quantity) * 100, 2)

                        # R-value calculation
                        sl_distance = abs(pos.entry_price - pos.stop_loss)
                        if sl_distance <= 0:
                            sl_distance = pos.entry_price * 0.003  # fallback 0.3%
                        current_r = pnl_per_share / sl_distance if sl_distance > 0 else 0

                        # ===== EXIT CHECK 1: STOP LOSS =====
                        sl_hit = False
                        if pos.direction == "LONG" and ltp <= pos.stop_loss:
                            sl_hit = True
                        elif pos.direction == "SHORT" and ltp >= pos.stop_loss:
                            sl_hit = True

                        if sl_hit:
                            pos.status = "CLOSED"
                            pos.exit_time = datetime.now(IST)
                            pos.exit_price = pos.stop_loss
                            pos.exit_reason = "STOP_LOSS"
                            if pos.direction == "LONG":
                                pos.pnl = round((pos.stop_loss - pos.entry_price) * pos.quantity, 2)
                            else:
                                pos.pnl = round((pos.entry_price - pos.stop_loss) * pos.quantity, 2)
                            scan_result["positions_closed"] += 1
                            logger.info("SL HIT: %s %s P&L=%.0f (%.1fR)", pos.symbol, pos.direction, pos.pnl, current_r)
                            continue

                        # ===== EXIT CHECK 2: TARGET at 2R — close full position =====
                        if current_r >= 2.0:
                            pos.status = "CLOSED"
                            pos.exit_time = datetime.now(IST)
                            pos.exit_price = ltp
                            pos.exit_reason = "TARGET_2R"
                            pos.pnl = round(pnl_per_share * pos.quantity, 2)
                            scan_result["positions_closed"] += 1
                            logger.info("TARGET 2R: %s %s P&L=%.0f (%.1fR)", pos.symbol, pos.direction, pos.pnl, current_r)
                            continue

                        # ===== EXIT CHECK 3: PARTIAL PROFIT at 1R — close 50% =====
                        if current_r >= 1.0 and pos.quantity > 1:
                            # Check if we already took partial (quantity would have been reduced)
                            # Use slippage_applied field to track if partial was taken (0.05=no, 1.0=yes)
                            partial_taken = (pos.slippage_applied or 0) >= 0.5

                            if not partial_taken:
                                half_qty = pos.quantity // 2
                                if half_qty > 0:
                                    # Close half
                                    partial_pnl = round(pnl_per_share * half_qty, 2)
                                    pos.quantity = pos.quantity - half_qty
                                    pos.slippage_applied = 1.0  # Mark partial taken

                                    # Move SL to breakeven on remaining
                                    pos.stop_loss = pos.entry_price

                                    # Record the partial exit as a separate closed trade
                                    partial_pos = PaperPosition(
                                        account_id=pos.account_id,
                                        symbol=pos.symbol,
                                        timeframe=pos.timeframe,
                                        direction=pos.direction,
                                        quantity=half_qty,
                                        entry_price=pos.entry_price,
                                        current_price=ltp,
                                        exit_price=ltp,
                                        stop_loss=pos.entry_price,
                                        confidence_score=pos.confidence_score,
                                        pattern_name=pos.pattern_name,
                                        status="CLOSED",
                                        pnl=partial_pnl,
                                        pnl_percent=round(pnl_per_share / pos.entry_price * 100, 2) if pos.entry_price > 0 else 0,
                                        exit_reason="PARTIAL_1R",
                                        exit_time=datetime.now(IST),
                                        slippage_applied=1.0,
                                    )
                                    session.add(partial_pos)
                                    scan_result["positions_closed"] += 1
                                    logger.info("PARTIAL 1R: %s %s closed %d/%d P&L=%.0f, SL→breakeven",
                                               pos.symbol, pos.direction, half_qty, pos.quantity + half_qty, partial_pnl)

                        # ===== TRAILING SL (after 1R, trail prev candle low/high) =====
                        if current_r >= 1.0:
                            try:
                                # Fetch today's 5M candles for trailing
                                candle_data = fyers_client.history(data={
                                    "symbol": pos.symbol, "resolution": "5",
                                    "date_format": "1",
                                    "range_from": str(date.today()),
                                    "range_to": str(date.today()),
                                    "cont_flag": "1",
                                })
                                candles = candle_data.get("candles", [])
                                if candles and len(candles) >= 2:
                                    prev_candle = candles[-2]  # Last closed candle
                                    if pos.direction == "LONG":
                                        trail_sl = prev_candle[3]  # Previous candle LOW
                                        if trail_sl > pos.stop_loss:
                                            pos.stop_loss = trail_sl
                                    else:
                                        trail_sl = prev_candle[2]  # Previous candle HIGH
                                        if trail_sl < pos.stop_loss:
                                            pos.stop_loss = trail_sl
                            except Exception:
                                pass  # Trailing is best-effort

                        scan_result["positions_updated"] += 1

                    except Exception as e:
                        logger.debug("Position update failed for %s: %s", pos.symbol, e)

                await session.commit()
        except Exception as e:
            scan_result["errors"].append(f"Position update: {str(e)[:100]}")

        # --- PHASE 2: Check existing open symbols (skip scanning them) ---
        db_check = get_async_session()
        async with db_check as session:
            open_result = await session.execute(
                select(PaperPosition.symbol).where(PaperPosition.status == "OPEN")
            )
            open_symbols = {r[0] for r in open_result.fetchall()}

        # --- PHASE 3: Check capital and position limits ---
        PAPER_CAPITAL = 500000
        MAX_OPEN_POSITIONS = 3  # Max 3 positions (was 5 — less correlated risk)
        MAX_POSITION_PCT = 0.30  # Max 30% per trade (3 positions × 30% = 90% max)

        # Count current open positions and invested capital
        db_cap = get_async_session()
        async with db_cap as cap_session:
            cap_result = await cap_session.execute(
                select(func.count()).select_from(PaperPosition).where(PaperPosition.status == "OPEN")
            )
            current_open = cap_result.scalar() or 0
            inv_result = await cap_session.execute(
                select(func.coalesce(func.sum(PaperPosition.entry_price * PaperPosition.quantity), 0))
                .where(PaperPosition.status == "OPEN")
            )
            current_invested = float(inv_result.scalar() or 0)

        remaining_slots = max(0, MAX_OPEN_POSITIONS - current_open)
        remaining_capital = max(0, PAPER_CAPITAL - current_invested)

        if remaining_slots == 0:
            logger.info("Paper scan: max %d positions open, skipping new trades", MAX_OPEN_POSITIONS)
        if remaining_capital <= 0:
            logger.info("Paper scan: no capital remaining (₹%.0f invested of ₹%.0f)", current_invested, PAPER_CAPITAL)

        paper_threshold = 50  # Raised from 40 — filters out low-quality trades

        # Time filter: don't trade in first 15 min (9:15-9:30 has fake breakouts)
        now_ist = datetime.now(IST)
        market_open_time = now_ist.replace(hour=9, minute=30, second=0)
        if now_ist < market_open_time:
            logger.info("Paper scan: waiting until 9:30 AM (avoiding first 15 min volatility)")

        # Blocked patterns (low win rate based on data)
        BLOCKED_PATTERNS = {"Inside Bar Breakout", "Doji", "Marubozu"}

        # Get current regime for direction filtering
        current_regime_dir = "NEUTRAL"
        try:
            from sqlalchemy import text as _txt
            db_reg = get_async_session()
            async with db_reg as reg_session:
                reg_result = await reg_session.execute(_txt(
                    "SELECT regime FROM market_regime_log ORDER BY logged_at DESC LIMIT 1"
                ))
                row = reg_result.scalar()
                if row:
                    current_regime_dir = row
        except Exception:
            pass

        for symbol in symbols:
            if symbol in open_symbols:
                continue  # Already have an open position

            try:
                # Fetch 3 timeframes
                candles_5m = _fetch_candles(fyers_client, symbol, "5", 10)
                candles_15m = _fetch_candles(fyers_client, symbol, "15", 15)
                candles_1h = _fetch_candles(fyers_client, symbol, "60", 30)

                if len(candles_5m) < 5:
                    continue

                scan_result["symbols_scanned"] += 1

                # Detect patterns on all timeframes, prioritize 1H > 15M > 5M
                all_patterns = []

                for tf_candles, tf_label in [
                    (candles_1h, "1H"), (candles_15m, "15M"), (candles_5m, "5M")
                ]:
                    if len(tf_candles) < 3:
                        continue
                    # Scan last 3 candle positions (not just the very last)
                    for offset in range(3):
                        idx = len(tf_candles) - 1 - offset
                        if idx < 0:
                            break
                        pats = detector.detect_single_patterns(tf_candles[idx])
                        if idx >= 1:
                            pats.extend(detector.detect_dual_patterns(tf_candles[idx - 1], tf_candles[idx]))
                        if idx >= 2:
                            pats.extend(detector.detect_triple_patterns(tf_candles[idx - 2], tf_candles[idx - 1], tf_candles[idx]))
                        for p in pats:
                            all_patterns.append((p, tf_candles, tf_label))

                if not all_patterns:
                    continue

                # Deduplicate: keep highest timeframe per direction
                seen_directions = set()
                best_patterns = []
                tf_priority = {"1H": 3, "15M": 2, "5M": 1}
                all_patterns.sort(key=lambda x: tf_priority.get(x[2], 0), reverse=True)
                for pat, candles, tf in all_patterns:
                    key = (pat.direction.value, pat.name)
                    if key not in seen_directions:
                        seen_directions.add(key)
                        best_patterns.append((pat, candles, tf))

                scan_result["patterns_found"] += len(best_patterns)

                # Score each pattern
                for pattern, tf_candles, tf_label in best_patterns:
                    if pattern.entry_price <= 0 or pattern.stop_loss <= 0:
                        continue
                    if pattern.direction.value == "NEUTRAL":
                        continue

                    # Filter: skip blocked patterns
                    base_pattern_name = pattern.name.split(" (")[0] if " (" in pattern.name else pattern.name
                    if base_pattern_name in BLOCKED_PATTERNS:
                        scan_result["trades_skipped"] += 1
                        scan_result["skipped_reasons"].append(
                            f"{symbol} {pattern.name}: blocked pattern"
                        )
                        continue

                    # Filter: time — skip first 15 min
                    if now_ist < market_open_time:
                        continue

                    # Filter: trade with regime direction
                    # In TRENDING/NEUTRAL market, only trade in the direction of EMA trend
                    if current_regime_dir == "TRENDING":
                        # Check EMA direction from candle data
                        closes = [float(c.close) for c in tf_candles]
                        if len(closes) >= 20:
                            ema9 = sum(closes[-9:]) / 9
                            ema20 = sum(closes[-20:]) / 20
                            if ema9 > ema20 and pattern.direction.value == "SHORT":
                                scan_result["trades_skipped"] += 1
                                scan_result["skipped_reasons"].append(
                                    f"{symbol} {pattern.name}: SHORT in uptrend"
                                )
                                continue
                            elif ema9 < ema20 and pattern.direction.value == "LONG":
                                scan_result["trades_skipped"] += 1
                                scan_result["skipped_reasons"].append(
                                    f"{symbol} {pattern.name}: LONG in downtrend"
                                )
                                continue

                    try:
                        indicators = _compute_indicators(tf_candles, pattern.direction.value)
                    except Exception as e:
                        logger.warning("Indicator calc failed for %s: %s", symbol, e)
                        continue

                    score = dim_engine.integrate(
                        symbol=symbol, timeframe=tf_label,
                        ema=indicators["ema"], rsi=indicators["rsi"],
                        macd=indicators["macd"], sr_vwap=indicators["sr_vwap"],
                    )

                    if score.final_score < paper_threshold:
                        scan_result["trades_skipped"] += 1
                        scan_result["skipped_reasons"].append(
                            f"{symbol} {pattern.name}({tf_label}): {score.final_score} < {paper_threshold}"
                        )
                        continue

                    # Check limits before computing position
                    if remaining_slots <= 0 or remaining_capital <= 0:
                        break

                    # Entry at current market price (not pattern theoretical price)
                    current_price = float(tf_candles[-1].close)
                    sl_dist = abs(current_price - float(pattern.stop_loss))
                    if sl_dist <= 0:
                        continue

                    # Minimum SL distance: 0.5% of price (wider stops, less noise stops)
                    min_sl_dist = current_price * 0.005
                    if sl_dist < min_sl_dist:
                        sl_dist = min_sl_dist

                    # Position sizing with capital constraints
                    RISK_PER_TRADE = 0.01   # 1% risk
                    risk_amount = PAPER_CAPITAL * RISK_PER_TRADE  # ₹5,000
                    max_position_value = PAPER_CAPITAL * MAX_POSITION_PCT  # ₹1,50,000

                    quantity = max(1, int(risk_amount / sl_dist))
                    position_value = quantity * current_price

                    # Cap position value at 20% of capital AND remaining capital
                    effective_max = min(max_position_value, remaining_capital)
                    if position_value > effective_max:
                        quantity = max(1, int(effective_max / current_price))
                        position_value = quantity * current_price

                    db_trade = get_async_session()
                    async with db_trade as session:
                        paper_pos = PaperPosition(
                            account_id=1,
                            symbol=symbol,
                            timeframe=tf_label,
                            direction=pattern.direction.value,
                            quantity=quantity,
                            entry_price=current_price,
                            current_price=current_price,
                            stop_loss=float(pattern.stop_loss),
                            confidence_score=score.final_score,
                            pattern_name=f"{pattern.name} ({tf_label})",
                            status="OPEN",
                            pnl=0.0,
                            pnl_percent=0.0,
                            slippage_applied=0.05,
                        )
                        session.add(paper_pos)
                        await session.commit()
                        scan_result["trades_opened"] += 1
                        remaining_slots -= 1
                        remaining_capital -= position_value
                        logger.info(
                            "Paper trade: %s %s %s(%s) entry=%.2f sl=%.2f conf=%d qty=%d invested=%.0f remaining=%.0f",
                            symbol, pattern.direction.value, pattern.name, tf_label,
                            current_price, float(pattern.stop_loss), score.final_score, quantity,
                            position_value, remaining_capital,
                        )
                    break  # One trade per symbol

            except Exception as e:
                scan_result["errors"].append(f"{symbol}: {str(e)[:80]}")
                logger.warning("Scan error for %s: %s", symbol, e)

    except Exception as e:
        scan_result["errors"].append(str(e)[:200])
        logger.exception("Paper scan failed")
    finally:
        _scan_status["running"] = False
        _scan_status["last_run"] = datetime.now(timezone(timedelta(hours=5, minutes=30))).isoformat()
        _scan_status["last_result"] = scan_result
        logger.info(
            "Paper scan: %d scanned, %d patterns, %d opened, %d skipped, %d updated, %d closed",
            scan_result["symbols_scanned"], scan_result["patterns_found"],
            scan_result["trades_opened"], scan_result["trades_skipped"],
            scan_result["positions_updated"], scan_result["positions_closed"],
        )


# --- Orchestrator callback functions ---


async def _execute_auto_squareoff():
    """Close all open paper positions with current market prices."""
    fyers_client = _get_fyers_client()

    db_session = get_async_session()
    async with db_session as session:
        result = await session.execute(
            select(PaperPosition).where(PaperPosition.status == "OPEN")
        )
        open_positions = result.scalars().all()

        if not open_positions:
            logger.info("Auto square-off: no open positions")
            return

        closed = 0
        for pos in open_positions:
            try:
                # Get current price
                exit_price = pos.current_price or pos.entry_price
                if fyers_client:
                    try:
                        quote = fyers_client.quotes(data={"symbols": pos.symbol})
                        if quote.get("s") == "ok" and quote.get("d"):
                            exit_price = quote["d"][0]["v"]["lp"]
                    except Exception:
                        pass

                # Calculate P&L
                if pos.direction == "LONG":
                    pnl = round((exit_price - pos.entry_price) * pos.quantity, 2)
                else:
                    pnl = round((pos.entry_price - exit_price) * pos.quantity, 2)

                pos.status = "CLOSED"
                pos.exit_price = exit_price
                pos.exit_time = datetime.now(timezone(timedelta(hours=5, minutes=30)))
                pos.exit_reason = "AUTO_SQUAREOFF"
                pos.pnl = pnl
                pos.current_price = exit_price
                closed += 1
            except Exception as e:
                logger.warning("Squareoff failed for %s: %s", pos.symbol, e)

        await session.commit()
        logger.info("Auto square-off: %d/%d positions closed", closed, len(open_positions))


async def _execute_stock_selection():
    """Fetch Nifty 50 data from FYERS and store daily watchlist."""
    fyers_client = _get_fyers_client()
    if not fyers_client:
        logger.warning("Stock selection: no FYERS client")
        return

    from backend.services.stock_universe import NIFTY_50_FALLBACK
    end_date = date.today()
    start_date = end_date - timedelta(days=30)

    watchlist = []
    for symbol in NIFTY_50_FALLBACK:
        try:
            data = fyers_client.history(data={
                "symbol": symbol, "resolution": "D",
                "date_format": "1", "range_from": str(start_date),
                "range_to": str(end_date), "cont_flag": "1",
            })
            candles = data.get("candles", [])
            if not candles or len(candles) < 5:
                continue

            closes = [c[4] for c in candles]
            volumes = [c[5] for c in candles]

            # Simple scoring
            avg_volume = sum(volumes[-5:]) / 5
            avg_price = sum(closes[-5:]) / 5
            turnover_cr = (avg_volume * avg_price) / 1_00_00_000

            # ATR%
            ranges = [candles[i][2] - candles[i][3] for i in range(-14, 0)]
            atr = sum(ranges) / len(ranges) if ranges else 0
            atr_pct = (atr / closes[-1] * 100) if closes[-1] > 0 else 0

            # RS vs first candle
            stock_return = (closes[-1] - closes[0]) / closes[0] if closes[0] > 0 else 0

            if turnover_cr >= 50 and 0.5 <= atr_pct <= 3.0:
                watchlist.append({
                    "symbol": symbol,
                    "rs_score": round(stock_return * 100, 2),
                    "liquidity": round(turnover_cr, 1),
                    "atr_pct": round(atr_pct, 2),
                    "close": closes[-1],
                })
        except Exception as e:
            logger.debug("Stock selection skip %s: %s", symbol, e)

    # Sort by RS and store
    watchlist.sort(key=lambda x: x["rs_score"], reverse=True)
    watchlist = watchlist[:20]  # Top 20

    if watchlist:
        from sqlalchemy import text
        db_session = get_async_session()
        async with db_session as session:
            # Use ON CONFLICT to handle any duplicates
            for i, s in enumerate(watchlist):
                await session.execute(text(
                    "INSERT INTO daily_watchlist (symbol, rs_score, liquidity_score, atr_volatility_score, "
                    "composite_score, rank, selection_date) "
                    "VALUES (:sym, :rs, :liq, :atr, :score, :rank, CURRENT_DATE) "
                    "ON CONFLICT (selection_date, symbol) DO UPDATE SET "
                    "rs_score = EXCLUDED.rs_score, composite_score = EXCLUDED.composite_score, rank = EXCLUDED.rank"
                ), {"sym": s["symbol"], "rs": int(s["rs_score"]),
                    "liq": int(s["liquidity"]), "atr": int(s["atr_pct"] * 10),
                    "score": int(s["rs_score"] + s["liquidity"] + s["atr_pct"] * 10),
                    "rank": i + 1})
            await session.commit()

    logger.info("Stock selection: %d symbols selected for today", len(watchlist))


async def _execute_regime_check():
    """Classify market regime from Nifty 50 15-minute candles."""
    fyers_client = _get_fyers_client()
    if not fyers_client:
        return None

    from backend.core.market_regime import MarketRegimeClassifier, MarketRegime
    from backend.core.indicators.adx_engine import ADXCalculator
    from backend.core.indicators.atr_engine import ATRCalculator

    end_date = date.today()
    start_date = end_date - timedelta(days=5)

    data = fyers_client.history(data={
        "symbol": "NSE:NIFTY50-INDEX", "resolution": "15",
        "date_format": "1", "range_from": str(start_date),
        "range_to": str(end_date), "cont_flag": "1",
    })
    candles = data.get("candles", [])
    if not candles or len(candles) < 20:
        return None

    closes = [c[4] for c in candles]
    highs = [c[2] for c in candles]
    lows = [c[3] for c in candles]

    # ADX — returns (plus_di_list, minus_di_list, adx_list)
    adx_calc = ADXCalculator()
    _plus_di, _minus_di, adx_list = adx_calc.calculate_adx(highs, lows, closes, 14)
    adx = adx_list[-1] if adx_list else 20.0

    # ATR
    atr_calc = ATRCalculator()
    atr_values = atr_calc.calculate_atr(highs, lows, closes, 14)
    atr = atr_values[-1] if atr_values else 0
    atr_avg = sum(atr_values[-50:]) / len(atr_values[-50:]) if atr_values else atr

    # VWAP consistency (simplified)
    vwap_consistency = 0.5

    classifier = MarketRegimeClassifier()
    regime = classifier.classify_raw(
        adx_value=adx, vwap_consistency_pct=vwap_consistency,
        atr_value=atr, atr_avg=atr_avg,
    )

    # Store in DB
    try:
        from sqlalchemy import text
        db_session = get_async_session()
        async with db_session as session:
            await session.execute(text(
                "INSERT INTO market_regime_log (symbol, regime, adx_value, vwap_consistency_pct, atr_value, atr_avg) "
                "VALUES (:symbol, :regime, :adx, :vwap, :atr, :atr_avg)"
            ), {"symbol": "NSE:NIFTY50-INDEX", "regime": regime.value, "adx": adx,
                "vwap": vwap_consistency, "atr": atr, "atr_avg": atr_avg})
            await session.commit()
    except Exception as e:
        logger.warning("Failed to store regime: %s", e)

    logger.info("Market regime: %s (ADX=%.1f, ATR=%.1f)", regime.value, adx, atr)
    return regime


async def _execute_fii_dii_scrape():
    """Scrape FII/DII data from NSE."""
    try:
        from backend.services.fii_dii_scraper import FIIDIIScraper, FIIDIIScraperConfig
        config = FIIDIIScraperConfig.defaults()
        scraper = FIIDIIScraper(config)
        result = await scraper.fetch_fii_dii(date.today())
        if result and result.success:
            logger.info("FII/DII scraped: FII net=%s Cr, DII net=%s Cr",
                       result.fii_net_cr, result.dii_net_cr)
            # Store in DB using raw upsert (save_fii_dii_result is sync)
            from backend.models.fii_dii_data import FIIDIIData
            from sqlalchemy.dialects.postgresql import insert as pg_insert
            from sqlalchemy import func as sa_func
            db_session = get_async_session()
            async with db_session as session:
                values = {
                    "data_date": result.data_date,
                    "fii_buy_cr": result.fii_buy_cr,
                    "fii_sell_cr": result.fii_sell_cr,
                    "fii_net_cr": result.fii_net_cr,
                    "dii_buy_cr": result.dii_buy_cr,
                    "dii_sell_cr": result.dii_sell_cr,
                    "dii_net_cr": result.dii_net_cr,
                    "data_source": result.data_source,
                }
                stmt = (
                    pg_insert(FIIDIIData)
                    .values(**values)
                    .on_conflict_do_update(
                        index_elements=["data_date"],
                        set_={**{k: v for k, v in values.items() if k != "data_date"},
                              "fetched_at": sa_func.now()},
                    )
                )
                await session.execute(stmt)
                await session.commit()
        else:
            error_msg = result.error_reason if result else "no result"
            logger.warning("FII/DII scrape returned no data: %s", error_msg)
    except Exception as e:
        logger.error("FII/DII scrape failed: %s", e)
