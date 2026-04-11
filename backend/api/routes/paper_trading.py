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


async def _execute_paper_scan():
    """Background task: fetch data, detect patterns, open paper trades."""
    IST = timezone(timedelta(hours=5, minutes=30))
    scan_result = {
        "symbols_scanned": 0,
        "patterns_found": 0,
        "trades_opened": 0,
        "trades_skipped": 0,
        "skipped_reasons": [],
        "errors": [],
    }

    try:
        # 1. Get FYERS client
        from backend.services.account_auth_manager import get_account_auth_manager
        mgr = get_account_auth_manager()
        fyers_client = None
        account_id = None
        for acct_id in mgr.authenticated_account_ids:
            manager = mgr._managers.get(acct_id)
            if manager and hasattr(manager, "_fyers_model") and manager._fyers_model:
                fyers_client = manager._fyers_model
                account_id = acct_id
                break

        if not fyers_client:
            scan_result["errors"].append("No authenticated FYERS account")
            return

        # 2. Get stock universe
        from backend.services.stock_universe import NIFTY_50_FALLBACK
        symbols = NIFTY_50_FALLBACK[:20]  # Scan top 20 for speed

        # 3. Fetch recent candles and scan
        from backend.core.pattern_detector import PatternDetector, CandleData
        from backend.core.dimension_integration_engine import DimensionIntegrationEngine
        from backend.core.risk_manager import RiskManager
        from backend.core.confidence_engine import BaseConfidenceScorer, ConfidenceConfig

        detector = PatternDetector()
        dim_engine = DimensionIntegrationEngine()
        risk_mgr = RiskManager()
        conf_scorer = BaseConfidenceScorer()

        end_date = date.today()
        start_date = end_date - timedelta(days=10)

        for symbol in symbols:
            try:
                # Fetch 5M candles
                data = {
                    "symbol": symbol,
                    "resolution": "5",
                    "date_format": "1",
                    "range_from": str(start_date),
                    "range_to": str(end_date),
                    "cont_flag": "1",
                }
                response = fyers_client.history(data=data)
                if response.get("s") != "ok":
                    continue

                raw_candles = response.get("candles", [])
                if len(raw_candles) < 5:
                    continue

                scan_result["symbols_scanned"] += 1

                # Convert to CandleData
                candles = [
                    CandleData(
                        open=Decimal(str(c[1])), high=Decimal(str(c[2])),
                        low=Decimal(str(c[3])), close=Decimal(str(c[4])),
                        volume=int(c[5]), symbol=symbol, timeframe="5M",
                        timestamp=datetime.fromtimestamp(c[0], tz=IST),
                    )
                    for c in raw_candles
                ]

                # Detect patterns on last candle
                patterns = detector.detect_single_patterns(candles[-1])
                if len(candles) >= 2:
                    patterns.extend(detector.detect_dual_patterns(candles[-2], candles[-1]))
                if len(candles) >= 3:
                    patterns.extend(detector.detect_triple_patterns(candles[-3], candles[-2], candles[-1]))

                if not patterns:
                    continue

                scan_result["patterns_found"] += len(patterns)

                # Score and validate each pattern
                for pattern in patterns:
                    if pattern.entry_price <= 0 or pattern.stop_loss <= 0:
                        continue

                    # Compute indicator scores from candle data
                    closes = [float(c.close) for c in candles]
                    try:
                        from backend.core.indicators.ema_engine import EMACalculator
                        from backend.core.indicators.rsi_engine import RSICalculator
                        from backend.core.indicators.macd_engine import MACDCalculator

                        ema_calc = EMACalculator()
                        rsi_calc = RSICalculator()
                        macd_calc = MACDCalculator()

                        # EMA score: check alignment (price > fast EMA > slow EMA)
                        ema_fast = ema_calc.calculate_ema(closes, 9)
                        ema_slow = ema_calc.calculate_ema(closes, 20)
                        ema_score = 0
                        if ema_fast and ema_slow:
                            if pattern.direction.value == "LONG":
                                if closes[-1] > ema_fast[-1] > ema_slow[-1]:
                                    ema_score = 25
                                elif closes[-1] > ema_fast[-1]:
                                    ema_score = 15
                            else:
                                if closes[-1] < ema_fast[-1] < ema_slow[-1]:
                                    ema_score = 25
                                elif closes[-1] < ema_fast[-1]:
                                    ema_score = 15

                        # RSI score
                        rsi_values = rsi_calc.calculate_rsi(closes, 14)
                        rsi_score = 0
                        if rsi_values:
                            rsi = rsi_values[-1]
                            if pattern.direction.value == "LONG" and 40 <= rsi <= 65:
                                rsi_score = 15
                            elif pattern.direction.value == "SHORT" and 35 <= rsi <= 60:
                                rsi_score = 15
                            elif 45 <= rsi <= 55:
                                rsi_score = 10

                        # MACD score — returns (macd_line, signal_line, histogram)
                        macd_line, signal_line, histogram = macd_calc.calculate_macd(closes, 12, 26, 9)
                        macd_score = 0
                        if histogram and len(histogram) >= 2:
                            if pattern.direction.value == "LONG" and histogram[-1] > histogram[-2]:
                                macd_score = 15
                            elif pattern.direction.value == "SHORT" and histogram[-1] < histogram[-2]:
                                macd_score = 15
                    except Exception as ind_err:
                        logger.warning("Indicator calc failed for %s: %s", symbol, ind_err)
                        ema_score = rsi_score = macd_score = 0

                    # Score with actual indicator values
                    # Note: Only 3/6 dimensions available (no Order Flow, S/R+VWAP, FII/DII)
                    # Weights redistribute: EMA ~36%, RSI ~27%, MACD ~27%
                    score = dim_engine.integrate(
                        symbol=symbol, timeframe="5M",
                        ema=ema_score, rsi=rsi_score, macd=macd_score,
                    )
                    # Use lower threshold for paper trading since not all dimensions available
                    paper_threshold = 40
                    if score.final_score < paper_threshold:
                        scan_result["trades_skipped"] += 1
                        scan_result["trades_skipped"] += 1
                        scan_result["skipped_reasons"].append(
                            f"{symbol} {pattern.name}: confidence {score.final_score} < {paper_threshold}"
                        )
                        continue

                    # Risk check
                    sl_dist = abs(float(pattern.entry_price) - float(pattern.stop_loss))
                    if sl_dist <= 0:
                        continue

                    # Open paper position
                    db_session = get_async_session()
                    async with db_session as session:
                        paper_pos = PaperPosition(
                            account_id=1,  # PaperPosition uses integer account_id
                            symbol=symbol,
                            timeframe="5M",
                            direction=pattern.direction.value,
                            quantity=int(5000 / sl_dist),  # ~5000 risk amount
                            entry_price=float(pattern.entry_price),
                            current_price=float(candles[-1].close),
                            stop_loss=float(pattern.stop_loss),
                            confidence_score=score.final_score,
                            pattern_name=pattern.name,
                            status="OPEN",
                            pnl=0.0,
                            pnl_percent=0.0,
                            slippage_applied=0.05,
                        )
                        session.add(paper_pos)
                        await session.commit()
                        scan_result["trades_opened"] += 1
                        logger.info(
                            "Paper trade opened: %s %s %s @ %s SL %s conf=%d",
                            symbol, pattern.direction.value, pattern.name,
                            pattern.entry_price, pattern.stop_loss, score.final_score,
                        )
                    break  # One trade per symbol max

            except Exception as e:
                scan_result["errors"].append(f"{symbol}: {str(e)[:100]}")
                logger.warning("Scan error for %s: %s", symbol, e)

    except Exception as e:
        scan_result["errors"].append(str(e)[:200])
        logger.exception("Paper scan failed")
    finally:
        _scan_status["running"] = False
        _scan_status["last_run"] = datetime.now(IST).isoformat()
        _scan_status["last_result"] = scan_result
        logger.info(
            "Paper scan complete: %d symbols, %d patterns, %d trades, %d skipped",
            scan_result["symbols_scanned"], scan_result["patterns_found"],
            scan_result["trades_opened"], scan_result["trades_skipped"],
        )
