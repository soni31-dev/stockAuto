"""Paper trading API endpoints.

Story 17.1 & 17.2: Paper Trading Mode and Performance Tracking
"""

import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import and_, select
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
    """Get paper trading P&L summary."""
    return await get_paper_trading_summary(db, account_id=account_id)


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

        # --- PHASE 1: Update open positions with live prices ---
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
                        if quote.get("s") == "ok" and quote.get("d"):
                            ltp = quote["d"][0]["v"]["lp"]
                            pos.current_price = ltp

                            # Calculate P&L
                            if pos.direction == "LONG":
                                pos.pnl = round((ltp - pos.entry_price) * pos.quantity, 2)
                            else:
                                pos.pnl = round((pos.entry_price - ltp) * pos.quantity, 2)
                            if pos.entry_price > 0:
                                pos.pnl_percent = round(pos.pnl / (pos.entry_price * pos.quantity) * 100, 2)

                            # Check SL hit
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
                                logger.info("Paper SL hit: %s %s P&L=%.2f", pos.symbol, pos.direction, pos.pnl)
                            else:
                                scan_result["positions_updated"] += 1
                    except Exception as e:
                        logger.debug("Price update failed for %s: %s", pos.symbol, e)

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

        # --- PHASE 3: Multi-timeframe scan for new trades ---
        paper_threshold = 40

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

                    # Entry at current market price (not pattern theoretical price)
                    current_price = float(tf_candles[-1].close)
                    sl_dist = abs(current_price - float(pattern.stop_loss))
                    if sl_dist <= 0:
                        continue
                    quantity = max(1, int(5000 / sl_dist))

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
                        logger.info(
                            "Paper trade: %s %s %s(%s) entry=%.2f sl=%.2f conf=%d qty=%d",
                            symbol, pattern.direction.value, pattern.name, tf_label,
                            current_price, float(pattern.stop_loss), score.final_score, quantity,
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
