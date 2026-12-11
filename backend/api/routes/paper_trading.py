"""Paper trading API endpoints.

Story 17.1 & 17.2: Paper Trading Mode and Performance Tracking
"""

import asyncio
import functools
import logging
import math
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import and_, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.dependencies import get_current_user, get_db, require_admin
from backend.core.adaptive_blocklist import (
    BlocklistEngine,
    fetch_pattern_stats,
    is_pattern_blocked,
)
from backend.core.live_executor import LiveTradeRequest, execute_live_trade
from backend.core.live_preflight import evaluate_preflight, load_preflight_config
from backend.core.market_calendar import is_trading_day
from backend.core.obi_service import get_obi_service
from backend.core.config import get_settings
from backend.core.daily_drawdown import (
    evaluate_drawdown,
    fetch_today_pnl,
)
from backend.core.event_gate import evaluate_events, EventGateConfig
from backend.core.mtf_confirmation import check_mtf_confirmation
from backend.core.performance_tracker import evaluate_success_criteria
from backend.core.regime_pattern_score import apply_regime_adjustment
from backend.core.sector_flow import (
    SectorFlowConfig,
    compute_adjustment as compute_sector_flow_adjustment,
    fetch_latest_sector_flow,
)
from backend.core.sector_limits import check_sector_limits
from backend.core.smart_time_stop import evaluate_smart_time_stop
from backend.core.charges import intraday_costs
from backend.core.tick_size import round_stop
from backend.core.symbol_cooldown import (
    evaluate_cooldown,
    fetch_last_big_loss,
)
from backend.core.time_filter import check_entry_time
from backend.core.trade_quality_config import load_trade_quality_config
from backend.core.volume_profile import (
    VolumeProfileConfig,
    build_profile,
    evaluate_target_zone,
)
from backend.database import get_async_session
from backend.models.paper_position import PaperPosition
from backend.models.position import Position
from backend.services.critical_alert import send_critical_alert
from backend.services.paper_trading import (
    get_open_paper_positions,
    get_paper_trading_summary,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/paper-trading", tags=["paper-trading"])

IST = timezone(timedelta(hours=5, minutes=30))


def _now_ist() -> datetime:
    """Current IST time. One seam, so a simulated day can drive the clock."""
    return datetime.now(IST)


# Track scan state
_scan_status = {"running": False, "last_run": None, "last_result": None}

# ── Trade-quality bans derived from 1,685-trade cost analysis ───────────────
# Patterns with net negative P&L after ₹54 broker cost per round-trip.
# NOTE: Marubozu removed (only -₹19.6/trade, marginal) — the new quality
# filters (volume, MTF, regime, sector flow) should improve its hit rate.
# Inside Bar Breakout kept: -₹36.4/trade over 613 trades is persistent.
BANNED_PATTERNS: frozenset[str] = frozenset({
    "Inside Bar Breakout",  # 613 trades · net -₹22,329 (-₹36.4/trade)
    "Piercing Pattern",    # 62  trades · net  -₹4,915
    "Hanging Man",         # 99  trades · net  -₹3,996
})

# 5M is too noisy even with filters; 15M now allowed — it produces viable
# signals (Dark Cloud Cover, Engulfing, etc.) that the new MTF confirmation
# filter gates properly.
BANNED_TIMEFRAMES: frozenset[str] = frozenset({"5M"})

# Symbols with 0–2 % net win rate over ≥36 trades (data-proven duds)
BANNED_SYMBOLS: frozenset[str] = frozenset({
    "NSE:ITC-EQ",        # 152 trades · WR 0% · net -₹7,348
    "NSE:KOTAKBANK-EQ",  # 149 trades · WR 2% · net -₹5,347
    "NSE:WIPRO-EQ",      #  88 trades · WR 0% · net -₹4,132
    "NSE:PNB-EQ",        #  41 trades · WR 0% · net -₹1,933
    "NSE:IDFCFIRSTB-EQ", #  37 trades · WR 0% · net -₹1,745
    "NSE:BAJFINANCE-EQ", #  36 trades · WR 0% · net -₹1,674
})

# Minimum invested value per trade — below this, ₹54 broker cost kills profit.
# The ≥₹30K bucket is the ONLY one with positive net P&L (53.6% WR, +₹9,604).
MIN_POSITION_VALUE: float = 30_000.0


class PaperCapitalUnavailable(RuntimeError):
    """paper_capital is missing, unusable, or can't be read."""


async def _load_paper_capital(db) -> float:
    """paper_capital from system_config. Alerts and raises if unavailable.

    There is deliberately no default: a guessed capital sizes every trade
    wrongly (the old ₹1L fallback made every trade smaller than
    MIN_POSITION_VALUE, so it silently stopped all trading).
    """
    raw = None
    try:
        raw = (await db.execute(
            text("SELECT parameter_value FROM system_config WHERE parameter_name = 'paper_capital'")
        )).scalar()
        if raw is None:
            raise ValueError("no paper_capital row in system_config")
        capital = float(raw)
        if not (math.isfinite(capital) and capital > 0):
            raise ValueError(f"paper_capital is {raw!r}")
        return capital
    except Exception as exc:
        await send_critical_alert(
            "paper-capital",
            f"paper_capital could not be loaded ({exc}). No new trades will be "
            f"opened until it is fixed in system_config.",
        )
        raise PaperCapitalUnavailable(str(exc)) from exc


async def _paper_capital_or_503(db) -> float:
    try:
        return await _load_paper_capital(db)
    except PaperCapitalUnavailable as exc:
        raise HTTPException(status_code=503, detail=f"paper_capital unavailable: {exc}")


def _net_pnl_fields(p: PaperPosition) -> dict:
    """Costs and net P&L of a paper trade. ``pnl`` itself stays gross."""
    if p.status != "CLOSED" or p.exit_price is None or p.pnl is None:
        return {"gross_pnl": p.pnl, "charges": None, "slippage_cost": None, "net_pnl": None}
    costs = intraday_costs(p.entry_price, p.exit_price, p.quantity, p.direction)
    return {
        "gross_pnl": p.pnl,
        "charges": float(costs.charges),
        "slippage_cost": float(costs.slippage),
        "net_pnl": round(p.pnl - float(costs.total), 2),
    }


@router.get("/positions")
async def list_paper_positions(
    account_id: Optional[int] = Query(None),
    owner_account_id: Optional[str] = Query(None, description="accounts.id (UUID)"),
    status: str = Query("OPEN"),
    from_date: Optional[str] = Query(None, description="ISO date e.g. 2026-04-01"),
    to_date: Optional[str] = Query(None, description="ISO date e.g. 2026-04-29"),
    limit: int = Query(500, ge=1, le=5000),
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List paper trading positions with optional date-range filtering."""
    conditions = []
    if status:
        conditions.append(PaperPosition.status == status)
    if account_id is not None:
        conditions.append(PaperPosition.account_id == account_id)
    if owner_account_id is not None:
        conditions.append(PaperPosition.owner_account_id == owner_account_id)
    if from_date:
        try:
            from_dt = datetime.fromisoformat(from_date).replace(tzinfo=timezone.utc)
            conditions.append(PaperPosition.entry_time >= from_dt)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid from_date: {from_date}")
    if to_date:
        try:
            # Inclusive of end date — extend to end of day
            to_dt = datetime.fromisoformat(to_date).replace(tzinfo=timezone.utc) + timedelta(days=1)
            conditions.append(PaperPosition.entry_time < to_dt)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid to_date: {to_date}")

    result = await db.execute(
        select(PaperPosition)
        .where(and_(*conditions) if conditions else True)
        .order_by(PaperPosition.created_at.desc())
        .limit(limit)
    )
    positions = result.scalars().all()

    return {
        "positions": [
            {
                "id": p.id,
                "account_id": p.account_id,
                "owner_account_id": p.owner_account_id,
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
                **_net_pnl_fields(p),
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


@router.get("/by-day")
async def paper_trading_by_day(
    account_id: Optional[int] = Query(None),
    from_date: Optional[str] = Query(None),
    to_date: Optional[str] = Query(None),
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Daily P&L breakdown — one row per trading day with cumulative running total.

    Powers the 'view by date' filter on the Paper Trading page.
    Each row: { date, trades, wins, losses, day_pnl, cumulative_pnl, pct_of_capital }
    """
    PAPER_CAPITAL = await _paper_capital_or_503(db)
    from sqlalchemy import text

    where_clauses = ["status = 'CLOSED'", "exit_time IS NOT NULL"]
    params: dict = {}
    if account_id is not None:
        where_clauses.append("account_id = :acct")
        params["acct"] = account_id
    if from_date:
        where_clauses.append("(exit_time AT TIME ZONE 'Asia/Kolkata')::date >= :fd")
        params["fd"] = from_date
    if to_date:
        where_clauses.append("(exit_time AT TIME ZONE 'Asia/Kolkata')::date <= :td")
        params["td"] = to_date

    where_sql = " AND ".join(where_clauses)
    sql = text(f"""
        SELECT
            (exit_time AT TIME ZONE 'Asia/Kolkata')::date AS day,
            COUNT(*) AS trades,
            COUNT(*) FILTER (WHERE pnl > 0) AS wins,
            COUNT(*) FILTER (WHERE pnl < 0) AS losses,
            ROUND(SUM(pnl)::numeric, 2) AS day_pnl
        FROM paper_positions
        WHERE {where_sql}
        GROUP BY day
        ORDER BY day ASC
    """)
    result = await db.execute(sql, params)
    rows = result.fetchall()

    days = []
    cumulative = 0.0
    for r in rows:
        day_pnl = float(r.day_pnl or 0)
        cumulative += day_pnl
        days.append({
            "date": r.day.isoformat(),
            "trades": int(r.trades),
            "wins": int(r.wins),
            "losses": int(r.losses),
            "day_pnl": round(day_pnl, 2),
            "cumulative_pnl": round(cumulative, 2),
            "pct_of_capital": round(day_pnl / PAPER_CAPITAL * 100, 3),
        })

    return {
        "days": days,
        "count": len(days),
        "total_pnl": round(cumulative, 2),
        "ending_balance": round(PAPER_CAPITAL + cumulative, 2),
        "paper_capital": PAPER_CAPITAL,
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

    PAPER_CAPITAL = await _paper_capital_or_503(db)

    closed_rows = (await db.execute(
        select(PaperPosition).where(PaperPosition.status == "CLOSED")
    )).scalars().all()
    costs = sum(
        f["charges"] + f["slippage_cost"]
        for f in map(_net_pnl_fields, closed_rows) if f["net_pnl"] is not None
    )

    return {
        "total_trades": total_count,
        "open_trades": open_count,
        "closed_trades": closed_count,
        "winning_trades": winner_count,
        "losing_trades": closed_count - winner_count,
        "total_pnl": round(pnl_sum, 2),          # gross
        "total_costs": round(costs, 2),          # charges + slippage
        "total_net_pnl": round(pnl_sum - costs, 2),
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
                **_net_pnl_fields(p),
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


LIVE_CONFIRM_PHRASE = "ENABLE LIVE TRADING"


class ToggleLiveRequest(BaseModel):
    """``confirm`` must be LIVE_CONFIRM_PHRASE when the toggle turns live ON."""

    confirm: str | None = None


@router.post("/toggle-live")
async def toggle_live_trading(
    body: ToggleLiveRequest | None = None,
    username: str = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Toggle live_trading_enabled in system_config (admin only, audited)."""
    from backend.models.audit_log import AuditLog

    row = await db.execute(
        text("SELECT parameter_value FROM system_config WHERE parameter_name='live_trading_enabled'")
    )
    current = (row.scalar() or "false").lower() == "true"
    if not current and (body is None or body.confirm != LIVE_CONFIRM_PHRASE):
        raise HTTPException(
            status_code=400,
            detail=f"Enabling live trading requires confirm='{LIVE_CONFIRM_PHRASE}'",
        )
    new_val = "false" if current else "true"
    await db.execute(
        text("UPDATE system_config SET parameter_value=:v WHERE parameter_name='live_trading_enabled'"),
        {"v": new_val},
    )
    db.add(AuditLog(
        event_type="LIVE_TRADING_TOGGLED",
        event_description=f"live_trading_enabled: {str(current).lower()} -> {new_val}",
        decision_reasoning=f"Changed by {username}",
    ))
    await db.commit()
    logger.warning("Live trading toggled: %s → %s by %s", current, new_val, username)
    return {"live_trading_enabled": new_val == "true", "previous": current}


@router.post("/toggle-universe")
async def toggle_scan_universe(
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Toggle scan_universe_mode between '80' (full) and '30' (F&O midcaps only)."""
    from sqlalchemy import text
    row = await db.execute(
        text("SELECT parameter_value FROM system_config WHERE parameter_name='scan_universe_mode'")
    )
    current = (row.scalar() or "80")
    new_val = "30" if current == "80" else "80"
    # UPSERT — works whether the migration row exists or not
    await db.execute(
        text("""
            INSERT INTO system_config (parameter_name, parameter_value, data_type, category, default_value, description)
            VALUES ('scan_universe_mode', :v, 'string', 'paper_trading', '80',
                    'Stock scan universe: "80" = Nifty50 + F&O midcaps, "30" = F&O midcaps only')
            ON CONFLICT (parameter_name) DO UPDATE SET parameter_value = :v
        """),
        {"v": new_val},
    )
    await db.commit()
    logger.info("Scan universe toggled: %s → %s by %s", current, new_val, username)
    return {
        "scan_universe_mode": new_val,
        "previous": current,
        "symbol_count": int(new_val),
        "description": "F&O mid-caps only (30)" if new_val == "30" else "Nifty 50 + F&O mid-caps (80)",
    }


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


def _get_data_account_id() -> str | None:
    """Account whose client ``_get_fyers_client`` returns."""
    return next(iter(_get_all_fyers_clients()), None)


def _get_all_fyers_clients() -> dict:
    """Return {account_id: FyersAuthManager} for every authenticated account.

    Returns the async-capable wrapper (not the raw SDK model) so that
    ``execute_live_trade`` can ``await client.place_order()``.  Callers
    that need the raw SDK model for synchronous helpers like ``.quotes()``
    or ``.history()`` should access ``client._fyers_model``.
    """
    from backend.services.account_auth_manager import get_account_auth_manager
    mgr = get_account_auth_manager()
    clients: dict = {}
    for acct_id in mgr.authenticated_account_ids:
        manager = mgr._managers.get(acct_id)
        if manager and hasattr(manager, "_fyers_model") and manager._fyers_model:
            clients[str(acct_id)] = manager
    return clients


async def _own_account_client(position: Position, clients: dict, context: str):
    """The FYERS client of the account that opened ``position``, or None.

    An order for this position may only ever go through its own account, so
    when that account has no authenticated client this alerts and returns None
    — it never substitutes another account's client. Doing so would open a
    fresh position in the wrong account and leave the real one open.
    """
    client = clients.get(str(position.account_id))
    if client is not None:
        return client
    await send_critical_alert(
        f"no-client:{position.account_id}:{position.symbol}",
        f"{context}: live position {position.symbol} {position.direction} "
        f"qty={position.quantity} NOT managed — account {position.account_id} has no "
        f"authenticated FYERS client. Reconnect that account or close it manually.",
    )
    return None


async def _alert_unmanaged_live_positions(context: str) -> None:
    """Alert for every open live position whose account is not connected."""
    try:
        clients = _get_all_fyers_clients()
        async with get_async_session() as session:
            rows = (await session.execute(
                select(Position).where(Position.status == "OPEN")
            )).scalars().all()
        for position in rows:
            await _own_account_client(position, clients, context)
    except Exception as exc:
        logger.error("%s: could not check for unmanaged live positions: %s", context, exc)


async def close_live_positions(reason: str, account_id: str | None = None) -> tuple[int, int]:
    """Close open live positions, each through its own account's client.

    Covers every account, or just ``account_id``. Positions that can't be
    closed are alerted on and left OPEN. Returns (closed, total).
    """
    clients = _get_all_fyers_clients()
    query = select(Position).where(Position.status == "OPEN")
    if account_id is not None:
        query = query.where(Position.account_id == account_id)

    closed = 0
    async with get_async_session() as session:
        positions = (await session.execute(query)).scalars().all()
        for position in positions:
            try:
                client = await _own_account_client(position, clients, reason)
                if client is None:
                    continue
                # Reference price; the actual fill replaces it when readable.
                exit_price = float(position.entry_price)
                try:
                    quote = client._fyers_model.quotes(data={"symbols": position.symbol})
                    if quote.get("s") == "ok" and quote.get("d"):
                        exit_price = float(quote["d"][0]["v"]["lp"])
                except Exception as exc:
                    logger.warning("Quote failed for %s: %s", position.symbol, exc)

                if await _close_live_position(client, position, reason, exit_price, session):
                    closed += 1
            except Exception as exc:
                await send_critical_alert(
                    f"close-failed:{position.account_id}:{position.symbol}",
                    f"{reason}: closing {position.symbol} (account {position.account_id}) "
                    f"raised: {exc}. Position may still be OPEN.",
                )
    return closed, len(positions)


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
    tf_map = {"5": "5M", "15": "15M", "60": "1H", "240": "4H"}
    return _rows_to_candles(response.get("candles", []), symbol, tf_map.get(resolution, "5M"))


async def _prioritise_watchlist(symbols: list[str]) -> list[str]:
    """Reorder symbols so today's daily_watchlist picks come first, by rank."""
    try:
        async with get_async_session() as s:
            result = await s.execute(text(
                "SELECT symbol FROM daily_watchlist "
                "WHERE selection_date = CURRENT_DATE ORDER BY rank"
            ))
            picks = [r[0] for r in result.fetchall()]
    except Exception as exc:
        logger.warning("Watchlist priority unavailable: %s", exc)
        return symbols
    return order_by_priority(symbols, picks)


def order_by_priority(symbols: list[str], picks: list[str]) -> list[str]:
    """picks (in pick order) that are in symbols, then the rest in original order."""
    universe = set(symbols)
    first = [p for p in dict.fromkeys(picks) if p in universe]
    chosen = set(first)
    return first + [s for s in symbols if s not in chosen]


async def _load_fii_dii_bias():
    """Today's confirmed FII/DII bias and a configured adjuster.

    Returns (bias | None, FIIDIIAdjuster). bias is None when there is not
    enough history; the dimension is then reported missing and its weight is
    redistributed, as before this was wired in.
    """
    from backend.core.fii_dii_adjustment import FIIDIIAdjuster, FIIDIIAdjustmentConfig
    from backend.core.fii_dii_bias import FIIDIIBiasConfig, resolve_effective_bias
    from backend.models.fii_dii_data import FIIDIIData

    adjuster = FIIDIIAdjuster()
    try:
        async with get_async_session() as s:
            bias_cfg = await s.run_sync(FIIDIIBiasConfig.from_database)
            adj_cfg = await s.run_sync(FIIDIIAdjustmentConfig.from_database)
            adjuster = FIIDIIAdjuster(adj_cfg)
            result = await s.execute(
                select(FIIDIIData)
                .where(FIIDIIData.fii_net_cr.isnot(None), FIIDIIData.dii_net_cr.isnot(None))
                .order_by(FIIDIIData.data_date.desc())
                .limit(30)
            )
            rows = list(result.scalars().all())
    except Exception as exc:
        logger.warning("FII/DII bias unavailable: %s", exc)
        return None, adjuster

    # Older rows were saved under weekend/holiday dates as duplicates of the
    # previous session (scraper bug, now fixed) — count trading days only.
    rows = [r for r in reversed(rows) if is_trading_day(r.data_date)]
    bias_result = resolve_effective_bias(rows, bias_cfg)
    if bias_result is None:
        logger.info("FII/DII bias: insufficient history (%d trading days)", len(rows))
        return None, adjuster
    logger.info(
        "FII/DII bias for %s: combined=%s effective=%s confirmed=%s",
        bias_result.bias_date, bias_result.combined_bias.value,
        bias_result.effective_bias.value, bias_result.is_confirmed,
    )
    return bias_result.effective_bias, adjuster


def _fii_dii_points(bias, adjuster, direction: str):
    """FII/DII dimension input (-5..+10) for a trade direction, or None."""
    if bias is None:
        return None
    return adjuster.calculate_adjustment(bias, direction).adjustment_points


def _batch_ltps(fyers_client, symbols: list[str]) -> dict[str, float]:
    """Last traded prices for many symbols in one quotes call per 50 symbols."""
    ltps: dict[str, float] = {}
    unique = list(dict.fromkeys(symbols))
    for i in range(0, len(unique), 50):
        chunk = unique[i:i + 50]
        try:
            resp = fyers_client.quotes(data={"symbols": ",".join(chunk)})
        except Exception as exc:
            logger.warning("Batch quotes failed for %d symbols: %s", len(chunk), exc)
            continue
        if not isinstance(resp, dict) or resp.get("s") != "ok":
            logger.warning("Batch quotes failed for %d symbols: %s", len(chunk),
                           resp.get("message") if isinstance(resp, dict) else resp)
            continue
        for d in resp.get("d") or []:
            lp = (d.get("v") or {}).get("lp")
            if d.get("n") and lp is not None:
                ltps[d["n"]] = lp
    return ltps


def _rows_to_candles(rows: list, symbol: str, timeframe: str) -> list:
    from backend.core.pattern_detector import CandleData
    ist = timezone(timedelta(hours=5, minutes=30))
    return [
        CandleData(
            open=Decimal(str(c[1])), high=Decimal(str(c[2])),
            low=Decimal(str(c[3])), close=Decimal(str(c[4])),
            volume=int(c[5]), symbol=symbol, timeframe=timeframe,
            timestamp=datetime.fromtimestamp(c[0], tz=ist),
        )
        for c in rows
    ]


# Per-timeframe lookback windows (days) — the same windows the scan used when
# it fetched each timeframe separately, except 4H: it used 10 days (~14 bars),
# which never satisfied the 4H trend check's 20-bar EMA requirement, so that
# filter silently never ran. 30 days gives ~40 bars at no extra API cost.
SCAN_TF_WINDOWS = {"5M": (5, 10), "15M": (15, 15), "1H": (60, 30), "4H": (240, 30)}


def _fetch_scan_candles(
    fyers_client, symbol: str, now: datetime | None = None,
) -> tuple[dict, str | None]:
    """One FYERS history call per symbol; 15M/1H/4H are resampled from 5M.

    Runs in a worker thread (asyncio.to_thread) so the rate limiter can wait
    for a free slot without stalling the event loop.

    Returns ({"5M": [...], "15M": [...], "1H": [...], "4H": [...], "LTP": x}, error).
    Every candle list holds completed candles only, so patterns and scores
    can't repaint. "LTP" is the latest traded price (the in-progress candle's
    close) for entry pricing; absent when there is no data.
    error is the FYERS message when the fetch failed, else None.
    """
    from backend.core.candle_aggregator import closed_only, resample, since

    max_days = max(days for _, days in SCAN_TF_WINDOWS.values())
    now = now or _now_ist()
    today = now.date()
    response = fyers_client.history(data={
        "symbol": symbol, "resolution": "5", "date_format": "1",
        "range_from": str(today - timedelta(days=max_days)),
        "range_to": str(today), "cont_flag": "1",
    })
    if not isinstance(response, dict) or response.get("s") != "ok":
        msg = response.get("message") if isinstance(response, dict) else str(response)
        return {tf: [] for tf in SCAN_TF_WINDOWS}, str(msg or "unknown error")

    rows_5m = response.get("candles", []) or []
    out = {}
    for tf, (minutes, days) in SCAN_TF_WINDOWS.items():
        rows = closed_only(resample(since(rows_5m, days, today), minutes), minutes, now)
        out[tf] = _rows_to_candles(rows, symbol, tf)
    if rows_5m:
        out["LTP"] = float(rows_5m[-1][4])
    return out, None


def _candle_order_flow_score(candles, direction: str) -> float:
    """Order-flow proxy from OHLCV when live 5-level depth isn't streaming.

    The full OBI engine (backend/core/obi_engine.py) needs FyersDataSocket
    depth which isn't connected in production yet. This proxy estimates
    directional pressure from candle structure:

      - Body-vs-range ratio of the last candle (decisive close = strong flow).
      - Buying pressure: (close - low) / range. Selling pressure inverse.
      - Volume relative to 20-period average.

    Returns a score in [0, 30] consistent with the order_flow normaliser.
    """
    if not candles or len(candles) < 5:
        return 0.0
    last = candles[-1]
    rng = float(last.high) - float(last.low)
    if rng <= 0:
        return 0.0

    body = float(last.close) - float(last.open)
    body_pct = body / rng                         # signed: positive = bullish
    body_strength = min(1.0, abs(body_pct))       # 0..1

    if direction == "LONG":
        directional = max(0.0, body_pct)          # bullish body for LONG
        wick_pressure = (float(last.close) - float(last.low)) / rng
    else:
        directional = max(0.0, -body_pct)
        wick_pressure = (float(last.high) - float(last.close)) / rng

    # Volume spike vs 20-period average (capped at 2.0×)
    vols = [c.volume for c in candles[-20:]] or [1]
    avg_vol = sum(vols) / len(vols) if vols else 1
    vol_factor = min(2.0, (last.volume / avg_vol) if avg_vol > 0 else 1.0)

    # Combine: each component 0..1, scaled into 0..30
    raw = (directional * 0.5 + wick_pressure * 0.3 + (vol_factor / 2.0) * 0.2)
    raw = raw * body_strength    # de-rate weak-body candles
    return max(0.0, min(30.0, raw * 30.0))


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


async def _close_live_position(fyers_client, position: Position, reason: str, exit_price: float, db_session) -> bool:
    """Close a live position at the broker and record it.

    The broker, not our row, decides how much is closed: its signed net
    quantity must be readable and on our side, and no more than that is sent.
    Anything else could open a new position the other way. The standing exit
    order (the SL) must be confirmed gone first, or it could fill as well.
    When any of this can't be established, no order is sent, an alert goes
    out, and the row stays OPEN for the next scan to retry.

    ``exit_price`` is a reference price; the actual fill replaces it when the
    order book shows it. Returns True if closed, False if still open.
    """
    sign = 1 if position.direction == "LONG" else -1

    async def refuse(why: str) -> bool:
        await db_session.commit()
        await send_critical_alert(
            f"close-unsafe:{position.account_id}:{position.symbol}",
            f"{reason}: {position.symbol} (account {position.account_id}) is still OPEN "
            f"— {why}. Will retry; check it at the broker.",
        )
        return False

    async def finish(price: float, why: str) -> bool:
        # Fold in exits already booked (partial fills), so quantity, price and
        # P&L — and the loss limit computed from them — cover the whole trade.
        done = getattr(position, "partial_exit_qty", None) or 0
        if done:
            total = position.quantity + done
            price = round(
                (position.quantity * price + done * float(position.partial_exit_price)) / total, 4)
            position.quantity = total
        position.status = "CLOSED"
        position.exit_price = price
        position.exit_reason = why
        position.exit_time = position.closed_at = datetime.now(IST)
        position.pnl = round(sign * (price - float(position.entry_price)) * position.quantity, 2)
        await db_session.commit()
        return True

    flat = f"{reason}|BROKER_ALREADY_FLAT"

    # 1. Look before touching anything: with the state unknown, the SL stays.
    net = _broker_net_qty(fyers_client, position.symbol)
    if net is None:
        return await refuse("the broker's positions can't be read")
    if net * sign < 0:
        return await refuse(f"the broker shows the opposite side (net quantity {net})")

    # 2. Get the standing exit order out of the way.
    if position.sl_order_id:
        cancelled = False
        try:
            resp = await fyers_client.cancel_order(position.sl_order_id)
            cancelled = resp.success
            if not cancelled:
                logger.warning("SL cancel for %s refused: %s", position.symbol, resp.message)
        except Exception as exc:
            logger.warning("SL cancel for %s failed: %s", position.symbol, exc)

        state = _order_state(fyers_client, position.sl_order_id)
        filled, fill_price, status = state or (0, 0.0, None)

        if filled >= position.quantity:
            logger.warning("%s: SL of %s already executed — no close order sent",
                           reason, position.symbol)
            return await finish(fill_price or exit_price, flat)

        if net == 0:
            return await finish(exit_price, flat)

        if not cancelled and status not in _DEAD_ORDER_STATUSES:
            return await refuse(
                f"its stop-loss order can't be cancelled and may still fill "
                f"({filled}/{position.quantity} filled)")

        # The order is gone for good: book what it filled, and forget its id
        # so a retry can't count that same fill again.
        if filled:
            _book_partial_exit(position, filled, fill_price)
        position.sl_order_id = None
        await db_session.commit()

        net = _broker_net_qty(fyers_client, position.symbol)
        if net is None:
            await _replace_protective_sl(fyers_client, position)
            return await refuse("the broker's positions became unreadable")
        if net * sign < 0:
            return await refuse(f"the broker shows the opposite side (net quantity {net})")

    if net == 0:
        logger.warning("%s: %s is already flat at the broker — no close order sent",
                       reason, position.symbol)
        return await finish(exit_price, flat)

    # 3. Close what is ours, and never more than the broker holds.
    quantity = min(position.quantity, abs(net))
    order_id, error = None, None
    try:
        resp = await fyers_client.place_order({
            "symbol": position.symbol,
            "qty": quantity,
            "type": 2,           # MARKET order
            "side": -sign,
            "productType": "INTRADAY",
            "limitPrice": 0,
            "stopPrice": 0,
            "validity": "DAY",
            "disclosedQty": 0,
            "offlineOrder": False,
        })
        if resp.success:
            order_id = resp.order_id or "?"
        else:
            error = resp.message
    except Exception as exc:
        error = str(exc)

    if order_id is None:
        logger.critical("LIVE CLOSE ORDER failed: %s reason=%s error=%s",
                        position.symbol, reason, error)
        if _broker_net_qty(fyers_client, position.symbol) == 0:
            return await finish(exit_price, flat)
        # Covers an expired token too: the broker rejects the order.
        if position.sl_order_id is None:
            await _replace_protective_sl(fyers_client, position)
        return await refuse(f"FYERS rejected the close of {quantity}: {error}")

    logger.warning("LIVE CLOSE ORDER placed: %s %s qty=%d reason=%s orderid=%s",
                   position.symbol, position.direction, quantity, reason, order_id)

    # 4. Accepted isn't filled: FYERS turns market orders into price-protected
    # limit orders, which can stay pending or be rejected later.
    state = _order_state(fyers_client, order_id)
    for _ in range(_CLOSE_FILL_POLLS):
        if state is None or state[2] not in _LIVE_ORDER_STATUSES:
            break
        await asyncio.sleep(_CLOSE_FILL_POLL_SECONDS)
        state = _order_state(fyers_client, order_id)

    filled, fill_price, status = state or (0, 0.0, None)
    if status in _LIVE_ORDER_STATUSES:
        # Keep it as the standing exit order: the next attempt cancels it and
        # accounts for its fills before sending anything else.
        position.sl_order_id = order_id
        return await refuse(f"close order {order_id} is pending ({filled}/{quantity} filled)")
    if status in _DEAD_ORDER_STATUSES and filled < quantity:
        if filled:
            _book_partial_exit(position, filled, fill_price)
        await _replace_protective_sl(fyers_client, position)
        return await refuse(f"close order {order_id} ended with {filled}/{quantity} filled")

    return await finish(fill_price or exit_price, reason)


# FYERS order-book statuses.
_LIVE_ORDER_STATUSES = frozenset({4, 6})      # in transit, pending
_DEAD_ORDER_STATUSES = frozenset({1, 5, 7})   # cancelled, rejected, expired
_CLOSE_FILL_POLLS = 6
_CLOSE_FILL_POLL_SECONDS = 0.5


def _book_partial_exit(position: Position, quantity: int, price: float) -> None:
    """Move ``quantity`` of an open position into its partial-exit fields."""
    prev_qty = getattr(position, "partial_exit_qty", None) or 0
    prev_price = float(getattr(position, "partial_exit_price", None) or 0)
    total = prev_qty + quantity
    position.partial_exit_price = round((prev_qty * prev_price + quantity * price) / total, 4)
    position.partial_exit_qty = total
    position.partial_exit_time = datetime.now(IST)
    position.quantity -= quantity
    logger.warning("%s: %d exited @ %.2f, %d still open",
                   position.symbol, quantity, price, position.quantity)


def _broker_net_qty(fyers_client, symbol: str) -> int | None:
    """Net open quantity for symbol at the broker; None if it can't be read."""
    try:
        resp = fyers_client._fyers_model.positions()
    except Exception as exc:
        logger.warning("Broker position check failed for %s: %s", symbol, exc)
        return None
    if not isinstance(resp, dict) or resp.get("s") != "ok":
        return None
    for p in resp.get("netPositions") or []:
        if p.get("symbol") == symbol:
            return int(p.get("netQty", 0))
    return 0


def _order_state(fyers_client, order_id: str) -> tuple[int, float, int | None] | None:
    """(filled quantity, average price, status) of an order.

    None when the order book can't be read or doesn't list the order — i.e.
    unknown, which is not the same as unfilled.
    """
    try:
        resp = fyers_client._fyers_model.orderbook()
    except Exception as exc:
        logger.warning("Order book unreadable: %s", exc)
        return None
    if not isinstance(resp, dict) or resp.get("s") != "ok":
        return None
    for o in resp.get("orderBook") or []:
        if str(o.get("id")) == str(order_id):
            return (int(o.get("filledQty") or 0), float(o.get("tradedPrice") or 0),
                    o.get("status"))
    return None


async def _replace_protective_sl(fyers_client, position: Position) -> None:
    """Re-place the SL that was cancelled before a close order that failed."""
    from backend.core.live_executor import _build_sl_order
    req = LiveTradeRequest(
        account_id=str(position.account_id), symbol=position.symbol,
        timeframe=position.timeframe or "", direction=position.direction,
        quantity=int(position.quantity), entry_price=float(position.entry_price),
        stop_loss_price=float(position.sl_price), pattern_name="SL_RESTORE",
        confidence_score=0,
    )
    try:
        resp = await fyers_client.place_order(_build_sl_order(req))
    except Exception as exc:
        resp = None
        err = str(exc)
    else:
        err = resp.message
    if resp is not None and resp.success and resp.order_id:
        position.sl_order_id = resp.order_id
        logger.critical(
            "Close failed for %s — protective SL re-placed: order_id=%s sl=%.2f",
            position.symbol, resp.order_id, float(position.sl_price),
        )
    else:
        await send_critical_alert(
            f"unprotected:{position.account_id}:{position.symbol}",
            f"{position.symbol} (account {position.account_id}) has NO STOP-LOSS at the "
            f"broker: re-placing it failed ({err}). Manual action required.",
        )


# Arbitrary constant: the pg advisory lock that makes scans exclusive.
_SCAN_LOCK_KEY = 7_401_915
_scan_lock = asyncio.Lock()


def _exclusive_scan(fn):
    """Run at most one scan at a time, across this process and any other.

    The manual "run scan" button and the 5-minute job both end up here; two
    overlapping scans would each see "no open position" and both trade.
    """
    @functools.wraps(fn)
    async def wrapper():
        if _scan_lock.locked():
            logger.warning("Scan skipped: another scan is still running")
            return
        async with _scan_lock:
            _scan_status["running"] = True
            try:
                async with get_async_session() as lock_session:
                    # Transaction-scoped: released when this session closes,
                    # even if the process dies mid-scan.
                    got = (await lock_session.execute(
                        text("SELECT pg_try_advisory_xact_lock(:k)"),
                        {"k": _SCAN_LOCK_KEY},
                    )).scalar()
                    if not got:
                        logger.warning("Scan skipped: another process is scanning")
                        return
                    await fn()
            finally:
                _scan_status["running"] = False

    return wrapper


async def _claim_signal(
    mode: str, symbol: str, timeframe: str, pattern: str, direction: str, candle_time,
) -> bool:
    """Claim a signal for trading; True only for the first claim ever made.

    Fails closed: if the claim can't be recorded, don't trade.
    """
    key = f"{mode}|{symbol}|{timeframe}|{pattern}|{direction}|{candle_time}"
    try:
        async with get_async_session() as session:
            row = (await session.execute(
                text("INSERT INTO signal_claims (signal_key) VALUES (:k) "
                     "ON CONFLICT DO NOTHING RETURNING signal_key"), {"k": key},
            )).scalar()
            await session.commit()
        return row is not None
    except Exception as exc:
        logger.error("Signal claim failed, not trading (%s): %s", key, exc)
        return False


# Scan stages in order. Per symbol up to "fetched"; per pattern after that.
FUNNEL_STAGES = (
    "universe", "fetched", "patterns_raw", "patterns_unique", "after_bans",
    "after_volume", "after_regime_event", "confidence_ok", "after_mtf",
    "after_risk", "placed",
)


@_exclusive_scan
async def _execute_paper_scan():
    """Background task: multi-timeframe scan with full indicator scoring."""
    IST = timezone(timedelta(hours=5, minutes=30))
    scan_result = {
        "symbols_scanned": 0,
        "symbols_total": 0,
        "fetch_failures": 0,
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
        # How many candidates survive each stage, in order (see _log_funnel).
        "funnel": dict.fromkeys(FUNNEL_STAGES, 0),
        "score_histogram": {},
    }
    funnel = scan_result["funnel"]

    try:
        fyers_client = _get_fyers_client()
        owner_account_id = _get_data_account_id()
        if not fyers_client:
            scan_result["errors"].append("No authenticated FYERS account")
            await _alert_unmanaged_live_positions("Scan")
            return

        # Market calendar gate — skip the entire scan on weekends/NSE holidays.
        # Phantom trades on closed days (data artifacts) won't be created.
        from datetime import time as _dt_time
        now_ist_check = _now_ist()
        if not is_trading_day(now_ist_check):
            scan_result["errors"].append(
                f"Non-trading day ({now_ist_check.strftime('%Y-%m-%d %A')}) — scan skipped"
            )
            logger.info("Paper scan: skipped — non-trading day (%s)",
                        now_ist_check.strftime('%Y-%m-%d %A'))
            return

        # HARDCODED end-of-day cutoff for new entries — independent of the
        # configurable time_filter. Prevents the race where the 5-min scan
        # cron (hour=9-15) fires AT 15:20 just as auto_squareoff is closing
        # everything and opens new trades that immediately get stranded.
        # New entries cease at 15:00 IST; only the scan's POSITION-UPDATE
        # phase runs after that.
        END_OF_DAY_CUTOFF = _dt_time(15, 0)
        new_entries_blocked_eod = now_ist_check.time() >= END_OF_DAY_CUTOFF
        if new_entries_blocked_eod:
            logger.info(
                "Paper scan at %s IST: past 15:00 cutoff — managing existing only",
                now_ist_check.strftime('%H:%M:%S'),
            )

        from backend.services.stock_universe import EXPANDED_UNIVERSE, FNO_MIDCAP_ADDITIONS
        from backend.core.pattern_detector import PatternDetector
        from backend.core.dimension_integration_engine import DimensionIntegrationEngine
        from backend.core.timeframe_scanner import TimeframeScanner

        detector = PatternDetector()
        dim_engine = DimensionIntegrationEngine()
        scanner = TimeframeScanner(detector)

        # Load scan_universe_mode from DB: "30" = F&O midcaps only, "80" = full universe
        try:
            _umode_db = get_async_session()
            async with _umode_db as _umode_session:
                _umode_row = await _umode_session.execute(
                    text("SELECT parameter_value FROM system_config WHERE parameter_name='scan_universe_mode'")
                )
                scan_universe_mode = (_umode_row.scalar() or "80").strip()
        except Exception:
            scan_universe_mode = "80"

        base_universe = FNO_MIDCAP_ADDITIONS if scan_universe_mode == "30" else EXPANDED_UNIVERSE
        symbols = [s for s in base_universe if s not in BANNED_SYMBOLS]
        # Scan today's 9:10 stock-selection picks first. With the FYERS data
        # budget a full scan takes ~2 minutes; this puts the strongest
        # candidates at the front so they are checked within seconds of the
        # candle close. Nothing is added or dropped — only the order changes.
        symbols = await _prioritise_watchlist(symbols)
        logger.info(
            "Symbol universe: mode=%s, %d symbols (%d banned)",
            scan_universe_mode, len(symbols), len(BANNED_SYMBOLS),
        )

        # --- TRADE-QUALITY FILTERS: load config + compute one-shot decisions ---
        # Capital base for sizing, drawdown, cooldown — sourced from system_config
        # (row paper_capital). Without it there are no new entries this scan,
        # but open positions are still managed: stops must keep working.
        PAPER_CAPITAL: float | None = None
        try:
            async with get_async_session() as pc_session:
                PAPER_CAPITAL = await _load_paper_capital(pc_session)
            logger.info("Paper scan using capital=₹%.0f", PAPER_CAPITAL)
        except Exception as exc:
            logger.critical("Scan: no new entries, paper_capital unavailable: %s", exc)
            scan_result["errors"].append(f"paper_capital unavailable: {str(exc)[:100]}")
        tq_cfg = None
        blocklist_decisions: dict = {}
        try:
            db_cfg = get_async_session()
            async with db_cfg as cfg_session:
                tq_cfg = await load_trade_quality_config(cfg_session)
                # Pre-compute pattern blocklist once per scan
                if tq_cfg.blocklist.enabled:
                    stats = await fetch_pattern_stats(cfg_session, tq_cfg.blocklist)
                    blocklist_decisions = BlocklistEngine(tq_cfg.blocklist).evaluate_batch(stats)
                    blocked_count = sum(1 for d in blocklist_decisions.values() if d.blocked)
                    logger.info(
                        "Adaptive blocklist: %d/%d (pattern,timeframe) pairs blocked",
                        blocked_count, len(blocklist_decisions),
                    )
        except Exception as exc:
            logger.warning("Trade-quality config load failed: %s; using defaults", exc)

        if tq_cfg is None:
            from backend.core.trade_quality_config import TradeQualityConfig
            tq_cfg = TradeQualityConfig.defaults()

        # Load live-trading config — controls paper-vs-live branching at order time.
        # Kept conservative: live_trading_enabled defaults to false until operator
        # explicitly enables AND has met the success criteria.
        live_cfg = None
        try:
            db_lc = get_async_session()
            async with db_lc as lc_session:
                live_cfg = await load_preflight_config(lc_session)
        except Exception as exc:
            logger.warning("Live preflight config load failed: %s", exc)
        live_mode_active = bool(live_cfg and live_cfg.enabled)
        if live_mode_active:
            logger.warning("LIVE TRADING MODE ACTIVE — real broker orders will be placed")
        # All authenticated accounts — live trades execute on each in parallel
        all_live_clients: dict = {}
        live_account_id_for_orders: str | None = None
        try:
            all_live_clients = _get_all_fyers_clients()
            if all_live_clients:
                live_account_id_for_orders = next(iter(all_live_clients))
                logger.info("Live clients available: %d account(s)", len(all_live_clients))
        except Exception as exc:
            logger.debug("Could not resolve live accounts: %s", exc)
        # Cached kill-switch flag for the scan
        try:
            from backend.core.kill_switch import get_kill_switch_manager
            ks = get_kill_switch_manager()
            kill_switch_active = (
                ks.is_account_stopped(live_account_id_for_orders)
                if live_account_id_for_orders else False
            )
        except Exception:
            kill_switch_active = False

        # Time-of-day filter — early return if outside entry window
        time_check = check_entry_time(tq_cfg.time_filter, now=_now_ist())
        if not time_check.allowed:
            logger.info("Paper scan: blocked by time filter (%s)", time_check.reason)
            scan_result["skipped_reasons"].append(f"time_filter: {time_check.reason}")
            # Continue to PHASE 1 (manage existing) but skip PHASE 4 (new entries)
            new_entries_allowed_by_time = False
        else:
            new_entries_allowed_by_time = True

        # Daily drawdown circuit breaker
        new_entries_allowed_by_drawdown = True
        try:
            db_dd = get_async_session()
            async with db_dd as dd_session:
                today_pnl = await fetch_today_pnl(dd_session)
            dd = evaluate_drawdown(today_pnl, PAPER_CAPITAL or 0, tq_cfg.drawdown)
            if dd.warning:
                logger.warning(
                    "Daily drawdown %s: pnl=₹%.0f loss=%.2f%%",
                    dd.reason, dd.daily_pnl, dd.loss_pct * 100,
                )
            if dd.blocked:
                logger.warning("Paper scan: drawdown circuit breaker tripped (%s)", dd.reason)
                scan_result["skipped_reasons"].append(f"drawdown: {dd.reason}")
                new_entries_allowed_by_drawdown = False
        except Exception as exc:
            logger.warning("Drawdown check failed: %s", exc)

        # Event-aware gate: high-impact events block; medium-impact resize.
        # Decision is made once per scan since we use scan-wide trade time.
        event_gate_decision = None
        event_size_multiplier = 1.0
        try:
            db_ev = get_async_session()
            async with db_ev as ev_session:
                event_gate_decision = await evaluate_events(
                    ev_session,
                    now=_now_ist(),
                    symbol=None,                      # global scan-wide check
                    config=EventGateConfig.defaults(),
                )
            if event_gate_decision.action == "BLOCK":
                logger.warning("Paper scan: blocked by event gate (%s)",
                               event_gate_decision.reason)
                scan_result["skipped_reasons"].append(
                    f"event: {event_gate_decision.reason}"
                )
                new_entries_allowed_by_drawdown = False  # reuse global gate flag
            elif event_gate_decision.action == "RESIZE":
                event_size_multiplier = event_gate_decision.size_multiplier
                logger.info("Event gate: %s — sizing × %.2f",
                            event_gate_decision.reason, event_size_multiplier)
        except Exception as exc:
            logger.warning("Event gate check failed: %s", exc)

        # --- PHASE 1: Update positions — price, SL, profit targets, trailing ---
        try:
            db_upd = get_async_session()
            async with db_upd as session:
                open_positions = await session.execute(
                    select(PaperPosition).where(PaperPosition.status == "OPEN")
                )
                open_pos = open_positions.scalars().all()
                paper_ltps = _batch_ltps(fyers_client, [p.symbol for p in open_pos])

                for pos in open_pos:
                    try:
                        ltp = paper_ltps.get(pos.symbol)
                        if ltp is None:
                            continue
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
                                        owner_account_id=pos.owner_account_id,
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
                        # Also reuses fetched candles for SMART_TIME_STOP momentum check.
                        recent_candles_5m: list = []
                        if current_r >= 1.0 or tq_cfg.smart_time_stop.enabled:
                            try:
                                candle_data = fyers_client.history(data={
                                    "symbol": pos.symbol, "resolution": "5",
                                    "date_format": "1",
                                    "range_from": str(date.today()),
                                    "range_to": str(date.today()),
                                    "cont_flag": "1",
                                })
                                recent_candles_5m = candle_data.get("candles", []) or []
                                if recent_candles_5m and len(recent_candles_5m) >= 2 and current_r >= 1.0:
                                    prev_candle = recent_candles_5m[-2]
                                    if pos.direction == "LONG":
                                        trail_sl = float(round_stop(pos.symbol, prev_candle[3], "LONG"))
                                        if trail_sl > pos.stop_loss:
                                            pos.stop_loss = trail_sl
                                    else:
                                        trail_sl = float(round_stop(pos.symbol, prev_candle[2], "SHORT"))
                                        if trail_sl < pos.stop_loss:
                                            pos.stop_loss = trail_sl
                            except Exception:
                                pass  # Trailing is best-effort

                        # ===== EXIT CHECK 4: SMART TIME-STOP (momentum-confirmed dead trade) =====
                        if (
                            tq_cfg.smart_time_stop.enabled
                            and recent_candles_5m
                            and len(recent_candles_5m) >= 30
                            and pos.entry_time is not None
                        ):
                            try:
                                # candles_open: count of completed 5M candles since entry
                                entry_ts = pos.entry_time.timestamp()
                                candles_after_entry = [
                                    c for c in recent_candles_5m if c[0] >= entry_ts
                                ]
                                candles_open_n = max(0, len(candles_after_entry) - 1)

                                closes = [float(c[4]) for c in recent_candles_5m]

                                # RSI gradient (last - prior)
                                from backend.core.indicators.rsi_engine import RSICalculator
                                from backend.core.indicators.macd_engine import MACDCalculator
                                rsi_vals = RSICalculator().calculate_rsi(closes, 14)
                                rsi_grad = (
                                    rsi_vals[-1] - rsi_vals[-2]
                                    if rsi_vals and len(rsi_vals) >= 2 else None
                                )
                                # MACD histogram (last value)
                                _, _, hist = MACDCalculator().calculate_macd(closes)
                                macd_hist = hist[-1] if hist else None

                                sts_decision = evaluate_smart_time_stop(
                                    direction=pos.direction,
                                    entry_price=float(pos.entry_price),
                                    current_price=float(ltp),
                                    sl_distance=float(sl_distance),
                                    candles_open=candles_open_n,
                                    rsi_gradient=rsi_grad,
                                    macd_histogram=macd_hist,
                                    config=tq_cfg.smart_time_stop,
                                )
                                if sts_decision.should_exit:
                                    pos.status = "CLOSED"
                                    pos.exit_time = datetime.now(IST)
                                    pos.exit_price = float(ltp)
                                    pos.exit_reason = "SMART_TIME_STOP"
                                    pos.pnl = round(pnl_per_share * pos.quantity, 2)
                                    scan_result["positions_closed"] += 1
                                    logger.info(
                                        "SMART_TIME_STOP: %s %s P&L=%.0f (%s)",
                                        pos.symbol, pos.direction, pos.pnl, sts_decision.reason,
                                    )
                                    continue
                            except Exception as exc:
                                logger.debug("Smart time-stop check failed for %s: %s", pos.symbol, exc)

                        scan_result["positions_updated"] += 1

                    except Exception as e:
                        logger.debug("Position update failed for %s: %s", pos.symbol, e)

                await session.commit()
        except Exception as e:
            scan_result["errors"].append(f"Position update: {str(e)[:100]}")

        # --- PHASE 1B: Update live Position records — check SL, 2R target, trailing ---
        if live_mode_active:
            try:
                db_live_upd = get_async_session()
                async with db_live_upd as live_session:
                    live_pos_result = await live_session.execute(
                        select(Position).where(Position.status == "OPEN")
                    )
                    live_open_pos = live_pos_result.scalars().all()

                    for lpos in live_open_pos:
                        try:
                            live_fyers = await _own_account_client(
                                lpos, all_live_clients, "Live monitoring"
                            )
                            if live_fyers is None:
                                continue

                            quote = live_fyers._fyers_model.quotes(data={"symbols": lpos.symbol})
                            if quote.get("s") != "ok" or not quote.get("d"):
                                continue

                            ltp = float(quote["d"][0]["v"]["lp"])
                            entry = float(lpos.entry_price)
                            sl = float(lpos.sl_price)

                            if lpos.direction == "LONG":
                                pnl_per_share = ltp - entry
                            else:
                                pnl_per_share = entry - ltp

                            sl_distance = abs(entry - sl)
                            if sl_distance <= 0:
                                sl_distance = entry * 0.003
                            current_r = pnl_per_share / sl_distance if sl_distance > 0 else 0

                            # EXIT CHECK 1: STOP LOSS
                            sl_hit = (
                                (lpos.direction == "LONG" and ltp <= sl)
                                or (lpos.direction == "SHORT" and ltp >= sl)
                            )
                            if sl_hit:
                                if not await _close_live_position(
                                    live_fyers, lpos, "STOP_LOSS", sl, live_session
                                ):
                                    continue  # still open (SL restored); retry next scan
                                scan_result["positions_closed"] += 1
                                logger.warning(
                                    "LIVE SL HIT: %s %s ltp=%.2f sl=%.2f",
                                    lpos.symbol, lpos.direction, ltp, sl,
                                )
                                continue

                            # EXIT CHECK 2: TARGET at 2R
                            if current_r >= 2.0:
                                if not await _close_live_position(
                                    live_fyers, lpos, "TARGET_2R", ltp, live_session
                                ):
                                    continue  # still open (SL restored); retry next scan
                                scan_result["positions_closed"] += 1
                                logger.warning(
                                    "LIVE TARGET 2R: %s %s ltp=%.2f R=%.1f",
                                    lpos.symbol, lpos.direction, ltp, current_r,
                                )
                                continue

                            # TRAILING SL (after 1R)
                            if current_r >= 1.0:
                                try:
                                    trail_data = live_fyers._fyers_model.history(data={
                                        "symbol": lpos.symbol, "resolution": "5",
                                        "date_format": "1",
                                        "range_from": str(date.today()),
                                        "range_to": str(date.today()),
                                        "cont_flag": "1",
                                    })
                                    trail_candles = trail_data.get("candles", []) or []
                                    if trail_candles and len(trail_candles) >= 2:
                                        prev = trail_candles[-2]
                                        if lpos.direction == "LONG":
                                            new_sl = float(round_stop(lpos.symbol, prev[3], "LONG"))  # prev candle low
                                            if new_sl > float(lpos.sl_price):
                                                # Update DB
                                                lpos.sl_price = new_sl
                                                # Update broker SL order
                                                if lpos.sl_order_id:
                                                    mod_resp = await live_fyers.modify_order({
                                                        "id": lpos.sl_order_id,
                                                        "type": 3,  # SL-MKT
                                                        "stopPrice": float(new_sl),
                                                    })
                                                    if mod_resp.success:
                                                        logger.info(
                                                            "LIVE TRAIL SL updated: %s sl=%.2f→%.2f",
                                                            lpos.symbol, sl, new_sl,
                                                        )
                                                    else:
                                                        logger.warning(
                                                            "LIVE TRAIL SL modify failed: %s %s",
                                                            lpos.symbol, mod_resp.message,
                                                        )
                                        else:
                                            new_sl = float(round_stop(lpos.symbol, prev[2], "SHORT"))  # prev candle high
                                            if new_sl < float(lpos.sl_price):
                                                lpos.sl_price = new_sl
                                                if lpos.sl_order_id:
                                                    mod_resp = await live_fyers.modify_order({
                                                        "id": lpos.sl_order_id,
                                                        "type": 3,
                                                        "stopPrice": float(new_sl),
                                                    })
                                                    if mod_resp.success:
                                                        logger.info(
                                                            "LIVE TRAIL SL updated: %s sl=%.2f→%.2f",
                                                            lpos.symbol, sl, new_sl,
                                                        )
                                                    else:
                                                        logger.warning(
                                                            "LIVE TRAIL SL modify failed: %s %s",
                                                            lpos.symbol, mod_resp.message,
                                                        )
                                except Exception as trail_exc:
                                    logger.debug("Trail SL update failed for %s: %s", lpos.symbol, trail_exc)

                            scan_result["positions_updated"] += 1

                        except Exception as exc:
                            logger.debug("Live position update failed for %s: %s", lpos.symbol, exc)

                    await live_session.commit()
            except Exception as exc:
                scan_result["errors"].append(f"Live position update: {str(exc)[:100]}")

        # --- PHASE 2: Check existing open symbols (skip scanning them) ---
        db_check = get_async_session()
        async with db_check as session:
            open_result = await session.execute(
                select(PaperPosition.symbol).where(PaperPosition.status == "OPEN")
            )
            open_symbols = {r[0] for r in open_result.fetchall()}

        # --- PHASE 3: Capital limit only (₹5L total).
        #
        # Pre-cap (commit before d911d73) used: quantity = max(1, int(5000 / sl_dist))
        # with NO per-trade cap and NO position-count cap. The R-multiple math
        # works the same at any scale — we just enforce a total notional cap of
        # ₹5L so the strategy can run as it always did, scaled to the available
        # capital. No per-trade percentage cap, no position-count cap. The
        # capital cap is the only structural limit; safety filters above
        # provide the rest.
        db_cap = get_async_session()
        async with db_cap as cap_session:
            inv_result = await cap_session.execute(
                select(func.coalesce(func.sum(PaperPosition.entry_price * PaperPosition.quantity), 0))
                .where(PaperPosition.status == "OPEN")
            )
            current_invested = float(inv_result.scalar() or 0)

        remaining_capital = max(0.0, (PAPER_CAPITAL or 0) - current_invested)
        if PAPER_CAPITAL is not None and remaining_capital <= 0:
            logger.info(
                "Paper scan: no capital remaining (₹%.0f invested of ₹%.0f)",
                current_invested, PAPER_CAPITAL,
            )

        min_confidence = get_settings().min_confidence
        now_ist = _now_ist()

        # --- Task 6: Load high-impact event times for 30-min blackout filter ---
        event_times_today: list = []
        try:
            from sqlalchemy import text as _ev_text
            db_ev_task6 = get_async_session()
            async with db_ev_task6 as ev_task6_session:
                ev_result = await ev_task6_session.execute(
                    _ev_text(
                        "SELECT event_time FROM upcoming_events "
                        "WHERE event_date = CURRENT_DATE AND impact = 'HIGH'"
                    )
                )
                event_times_today = [row[0] for row in ev_result.fetchall() if row[0] is not None]
        except Exception as _ev_exc:
            logger.debug("Event times load failed (Task 6): %s", _ev_exc)
            event_times_today = []

        # Skip new-entry phase if global gates already failed
        if PAPER_CAPITAL is None:
            logger.critical("Paper scan: skipping new entries (paper_capital unavailable)")
            symbols = []
        elif new_entries_blocked_eod:
            logger.info("Paper scan: skipping new entries (past 15:00 IST cutoff)")
            symbols = []
        elif not new_entries_allowed_by_time:
            logger.info("Paper scan: skipping new entries (time filter)")
            symbols = []
        elif not new_entries_allowed_by_drawdown:
            logger.info("Paper scan: skipping new entries (drawdown circuit breaker)")
            symbols = []

        # Get current regime — used by regime-pattern adjustment IF enabled.
        # No longer used as a hard SHORT-in-uptrend / LONG-in-downtrend block;
        # that hack was rejecting valid counter-trend reversal patterns.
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

        # FII/DII institutional-flow bias — market-wide, computed once per scan
        # and turned into the 6th scoring dimension per trade direction.
        fii_bias, fii_adjuster = await _load_fii_dii_bias()

        # Snapshot of currently open positions for sector-limit checks
        open_positions_snapshot: list[dict] = []
        try:
            db_snap = get_async_session()
            async with db_snap as snap_session:
                snap_result = await snap_session.execute(
                    select(PaperPosition.symbol, PaperPosition.direction)
                    .where(PaperPosition.status == "OPEN")
                )
                open_positions_snapshot = [
                    {"symbol": r[0], "direction": r[1]} for r in snap_result.fetchall()
                ]
        except Exception as exc:
            logger.warning("Open positions snapshot fetch failed: %s", exc)

        scan_result["symbols_total"] = len(symbols)
        funnel["universe"] = len(symbols)
        for symbol in symbols:
            if symbol in open_symbols:
                continue  # Already have an open position

            # Per-symbol loss cooldown
            if tq_cfg.symbol_cooldown.enabled:
                try:
                    db_co = get_async_session()
                    async with db_co as co_session:
                        loss_pnl, loss_r, loss_at = await fetch_last_big_loss(
                            co_session, symbol, tq_cfg.symbol_cooldown, PAPER_CAPITAL,
                        )
                    co_decision = evaluate_cooldown(
                        symbol=symbol,
                        last_big_loss_pnl=loss_pnl,
                        last_big_loss_r=loss_r,
                        last_loss_at=loss_at,
                        capital=PAPER_CAPITAL,
                        config=tq_cfg.symbol_cooldown,
                    )
                    if co_decision.blocked:
                        scan_result["trades_skipped"] += 1
                        scan_result["skipped_reasons"].append(
                            f"{symbol}: {co_decision.reason}"
                        )
                        continue
                except Exception as exc:
                    logger.debug("Symbol cooldown check failed for %s: %s", symbol, exc)

            try:
                # One FYERS call per symbol (15M/1H/4H resampled from 5M), in a
                # worker thread so the rate limiter can pace it off the loop.
                tf_candles_map, fetch_error = await asyncio.to_thread(
                    _fetch_scan_candles, fyers_client, symbol
                )
                if fetch_error:
                    scan_result["fetch_failures"] += 1
                    logger.warning("Candle fetch failed for %s: %s", symbol, fetch_error)
                    continue
                candles_5m = tf_candles_map["5M"]
                candles_15m = tf_candles_map["15M"]
                candles_1h = tf_candles_map["1H"]
                ltp = tf_candles_map.get("LTP")

                if len(candles_5m) < 5 or not ltp:
                    continue

                scan_result["symbols_scanned"] += 1
                funnel["fetched"] += 1

                # Detect patterns on all timeframes, prioritize 1H > 15M > 5M
                all_patterns = []

                for tf_candles, tf_label in [
                    (candles_1h, "1H"), (candles_15m, "15M"), (candles_5m, "5M")
                ]:
                    if len(tf_candles) < 3:
                        continue
                    # Scan the last 3 completed candles (the in-progress one was
                    # already dropped, by timestamp, in _fetch_scan_candles).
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
                            all_patterns.append((p, tf_candles, tf_label, tf_candles[idx].timestamp))

                if not all_patterns:
                    continue

                # Deduplicate: keep highest timeframe per direction
                seen_directions = set()
                best_patterns = []
                tf_priority = {"1H": 3, "15M": 2, "5M": 1}
                all_patterns.sort(key=lambda x: tf_priority.get(x[2], 0), reverse=True)
                for pat, candles, tf, candle_time in all_patterns:
                    key = (pat.direction.value, pat.name)
                    if key not in seen_directions:
                        seen_directions.add(key)
                        best_patterns.append((pat, candles, tf, candle_time))

                scan_result["patterns_found"] += len(best_patterns)
                funnel["patterns_raw"] += len(all_patterns)
                funnel["patterns_unique"] += len(best_patterns)

                # Score each pattern
                for pattern, tf_candles, tf_label, candle_time in best_patterns:
                    if pattern.entry_price <= 0 or pattern.stop_loss <= 0:
                        scan_result["trades_skipped"] += 1
                        scan_result["skipped_reasons"].append(
                            f"{symbol} {pattern.name}({tf_label}): invalid entry/SL price"
                        )
                        continue
                    if pattern.direction.value == "NEUTRAL":
                        scan_result["trades_skipped"] += 1
                        scan_result["skipped_reasons"].append(
                            f"{symbol} {pattern.name}({tf_label}): NEUTRAL direction"
                        )
                        continue

                    # Static bans from cost analysis (permanent, data-proven)
                    if pattern.name in BANNED_PATTERNS:
                        scan_result["trades_skipped"] += 1
                        scan_result["skipped_reasons"].append(
                            f"{symbol} {pattern.name}({tf_label}): banned pattern"
                        )
                        continue
                    if tf_label in BANNED_TIMEFRAMES:
                        scan_result["trades_skipped"] += 1
                        scan_result["skipped_reasons"].append(
                            f"{symbol} {pattern.name}({tf_label}): banned timeframe"
                        )
                        continue

                    # Adaptive blocklist (rolling-stats per pattern+timeframe).
                    if blocklist_decisions:
                        bl_blocked, bl_reason = is_pattern_blocked(
                            blocklist_decisions, pattern.name, tf_label,
                        )
                        if bl_blocked:
                            scan_result["trades_skipped"] += 1
                            scan_result["skipped_reasons"].append(
                                f"{symbol} {pattern.name}({tf_label}): {bl_reason}"
                            )
                            continue

                    funnel["after_bans"] += 1

                    # ── Task 4: Volume confirmation filter ───────────────────────────
                    # [-1] is the last completed candle; compare it with the
                    # 10-candle average before it.
                    volumes_tf = [c.volume for c in tf_candles]
                    if len(volumes_tf) >= 11:
                        avg_vol_10 = sum(volumes_tf[-11:-1]) / 10
                        signal_vol = volumes_tf[-1]
                        if avg_vol_10 > 0 and signal_vol < 1.5 * avg_vol_10:
                            scan_result["trades_skipped"] += 1
                            scan_result["skipped_reasons"].append(
                                f"{symbol}: low volume ({signal_vol:.0f} < 1.5x avg {avg_vol_10:.0f})"
                            )
                            continue

                    funnel["after_volume"] += 1

                    # ── Task 5: Regime as hard directional gate ──────────────────────
                    # Block counter-trend trades: no SHORT in BULLISH regime, no LONG
                    # in BEARISH regime.  NEUTRAL = all directions allowed.
                    if current_regime_dir == "BULLISH" and pattern.direction.value == "SHORT":
                        scan_result["trades_skipped"] += 1
                        scan_result["skipped_reasons"].append(
                            f"{symbol}: SHORT blocked in BULLISH regime"
                        )
                        continue
                    if current_regime_dir == "BEARISH" and pattern.direction.value == "LONG":
                        scan_result["trades_skipped"] += 1
                        scan_result["skipped_reasons"].append(
                            f"{symbol}: LONG blocked in BEARISH regime"
                        )
                        continue

                    # ── Task 6: 30-minute event blackout ────────────────────────────
                    if event_times_today:
                        now_time_t6 = now_ist_check.time()
                        near_event = any(
                            abs(
                                (
                                    datetime.combine(date.today(), et)
                                    - datetime.combine(date.today(), now_time_t6)
                                ).total_seconds()
                            ) < 1800
                            for et in event_times_today
                        )
                        if near_event:
                            scan_result["trades_skipped"] += 1
                            scan_result["skipped_reasons"].append(
                                f"{symbol}: within 30 min of high-impact event"
                            )
                            continue

                    funnel["after_regime_event"] += 1

                    try:
                        indicators = _compute_indicators(tf_candles, pattern.direction.value)
                    except Exception as e:
                        logger.warning("Indicator calc failed for %s: %s", symbol, e)
                        continue

                    # Order-flow score: try real-time OBI from depth WS / REST,
                    # fall back to OHLCV candle proxy if depth is unavailable.
                    obi_service = get_obi_service()
                    obi_result = obi_service.get_score(
                        symbol=symbol,
                        direction=pattern.direction.value,
                        fyers_client=fyers_client,
                    )
                    if obi_result.source in ("websocket", "rest", "rest_cache"):
                        of_score = obi_result.score
                        logger.debug(
                            "OBI %s for %s: score=%.1f obi=%.3f signal=%s",
                            obi_result.source, symbol, of_score,
                            obi_result.obi_value, obi_result.signal,
                        )
                    else:
                        of_score = _candle_order_flow_score(tf_candles, pattern.direction.value)

                    score = dim_engine.integrate(
                        symbol=symbol, timeframe=tf_label,
                        order_flow=of_score,
                        ema=indicators["ema"], rsi=indicators["rsi"],
                        macd=indicators["macd"], sr_vwap=indicators["sr_vwap"],
                        fii_dii=_fii_dii_points(fii_bias, fii_adjuster, pattern.direction.value),
                    )

                    # Apply regime-conditional confidence adjustment
                    final_score = score.final_score
                    if tq_cfg.regime_pattern.enabled:
                        final_score, regime_adj = apply_regime_adjustment(
                            score.final_score, pattern.name, current_regime_dir,
                            tq_cfg.regime_pattern,
                        )
                        if regime_adj.delta != 0:
                            logger.debug(
                                "Regime adj for %s in %s: %d → %d (%s)",
                                pattern.name, current_regime_dir,
                                score.final_score, final_score, regime_adj.reason,
                            )

                    # Apply per-sector FII flow alignment (soft signal ±5)
                    try:
                        sf_cfg = SectorFlowConfig.defaults()
                        if sf_cfg.enabled:
                            db_sf = get_async_session()
                            async with db_sf as sf_session:
                                flow_cr = await fetch_latest_sector_flow(
                                    sf_session, symbol, sf_cfg,
                                )
                            sf_adj = compute_sector_flow_adjustment(
                                symbol, pattern.direction.value, flow_cr, sf_cfg,
                            )
                            if sf_adj.delta != 0:
                                final_score = max(0, min(100, final_score + sf_adj.delta))
                                logger.debug(
                                    "Sector flow adj for %s: %+d (%s)",
                                    symbol, sf_adj.delta, sf_adj.reason,
                                )
                    except Exception as exc:
                        logger.debug("Sector-flow check failed for %s: %s", symbol, exc)

                    # Volume-profile target-zone check (soft signal -10..+5).
                    # Detect "fake breakouts into HVN" before opening the trade.
                    try:
                        vp_cfg = VolumeProfileConfig.defaults()
                        if vp_cfg.enabled and len(tf_candles) >= 20:
                            profile = build_profile(tf_candles, vp_cfg)
                            # Estimate 1R target from pattern's stop-loss distance
                            entry_p = float(pattern.entry_price)
                            sl_p = float(pattern.stop_loss)
                            sl_distance_pat = abs(entry_p - sl_p)
                            if pattern.direction.value == "LONG":
                                target_p = entry_p + sl_distance_pat
                            else:
                                target_p = entry_p - sl_distance_pat
                            vp_decision = evaluate_target_zone(
                                pattern.direction.value, entry_p, target_p,
                                profile, vp_cfg,
                            )
                            if vp_decision.confidence_delta != 0:
                                final_score = max(0, min(100,
                                    final_score + vp_decision.confidence_delta))
                                logger.debug(
                                    "Volume profile adj for %s: %+d (%s)",
                                    symbol, vp_decision.confidence_delta,
                                    vp_decision.reason,
                                )
                    except Exception as exc:
                        logger.debug("Volume-profile check failed for %s: %s", symbol, exc)

                    bucket = f"{int(final_score) // 10 * 10:02d}s"
                    hist = scan_result["score_histogram"]
                    hist[bucket] = hist.get(bucket, 0) + 1

                    if final_score < min_confidence:
                        scan_result["trades_skipped"] += 1
                        scan_result["skipped_reasons"].append(
                            f"{symbol} {pattern.name}({tf_label}): {final_score} < {min_confidence}"
                        )
                        continue

                    funnel["confidence_ok"] += 1

                    # MTF confirmation for 5M and 15M trades
                    if tq_cfg.mtf.enabled and tf_label in ("5M", "15M"):
                        try:
                            one_h_closes = [float(c.close) for c in candles_1h]
                            if len(one_h_closes) >= 20:
                                from backend.core.indicators.ema_engine import EMACalculator
                                ema_fast_arr = EMACalculator().calculate_ema(one_h_closes, 9)
                                ema_slow_arr = EMACalculator().calculate_ema(one_h_closes, 20)
                                ema_fast_v = ema_fast_arr[-1] if ema_fast_arr else None
                                ema_slow_v = ema_slow_arr[-1] if ema_slow_arr else None
                            else:
                                ema_fast_v = ema_slow_v = None

                            # Use 1H candle indicators to compute a 1H confidence proxy
                            one_h_conf = None
                            if len(one_h_closes) >= 20:
                                one_h_ind = _compute_indicators(candles_1h, pattern.direction.value)
                                one_h_score = dim_engine.integrate(
                                    symbol=symbol, timeframe="1H",
                                    ema=one_h_ind["ema"], rsi=one_h_ind["rsi"],
                                    macd=one_h_ind["macd"], sr_vwap=one_h_ind["sr_vwap"],
                                    fii_dii=_fii_dii_points(fii_bias, fii_adjuster, pattern.direction.value),
                                )
                                one_h_conf = one_h_score.final_score

                            mtf_result = check_mtf_confirmation(
                                timeframe=tf_label,
                                direction=pattern.direction.value,
                                one_h_ema_fast=ema_fast_v,
                                one_h_ema_slow=ema_slow_v,
                                one_h_confidence=one_h_conf,
                                config=tq_cfg.mtf,
                            )
                            if not mtf_result.allowed:
                                scan_result["trades_skipped"] += 1
                                scan_result["skipped_reasons"].append(
                                    f"{symbol} {pattern.name}({tf_label}): {mtf_result.reason}"
                                )
                                continue
                        except Exception as exc:
                            logger.debug("MTF check failed for %s: %s", symbol, exc)

                    # ── Task 8: 4H trend confirmation for 1H signals ─────────────────
                    # For 1H signals, require that price is above 20-EMA on the 4H
                    # chart (LONG) or below (SHORT).  Misaligned signals are skipped.
                    if tf_label == "1H":
                        try:
                            candles_4h = tf_candles_map["4H"]  # ~30 days, ~40 bars
                            if len(candles_4h) >= 20:
                                closes_4h = [float(c.close) for c in candles_4h]
                                from backend.core.indicators.ema_engine import EMACalculator as _EMACalc4H
                                ema20_4h_arr = _EMACalc4H().calculate_ema(closes_4h, 20)
                                if ema20_4h_arr:
                                    ema20_4h = ema20_4h_arr[-1]
                                    last_close_4h = closes_4h[-1]
                                    if pattern.direction.value == "LONG" and last_close_4h < ema20_4h:
                                        scan_result["trades_skipped"] += 1
                                        scan_result["skipped_reasons"].append(
                                            f"{symbol}: 1H LONG rejected — 4H price below EMA20"
                                        )
                                        continue
                                    if pattern.direction.value == "SHORT" and last_close_4h > ema20_4h:
                                        scan_result["trades_skipped"] += 1
                                        scan_result["skipped_reasons"].append(
                                            f"{symbol}: 1H SHORT rejected — 4H price above EMA20"
                                        )
                                        continue
                        except Exception as exc:
                            logger.debug("4H MTF check failed for %s: %s", symbol, exc)
                            # If 4H fetch fails, proceed without MTF confirmation

                    funnel["after_mtf"] += 1

                    # Sector concentration limit
                    if tq_cfg.sector.enabled:
                        sec_check = check_sector_limits(
                            candidate_symbol=symbol,
                            candidate_direction=pattern.direction.value,
                            open_positions=open_positions_snapshot,
                            config=tq_cfg.sector,
                        )
                        if not sec_check.allowed:
                            scan_result["trades_skipped"] += 1
                            scan_result["skipped_reasons"].append(
                                f"{symbol} {pattern.name}({tf_label}): {sec_check.reason}"
                            )
                            continue

                    # Stop if total ₹5L is already deployed
                    if remaining_capital <= 0:
                        break

                    # Entry at current market price (not pattern theoretical price)
                    # — the last completed candle can be up to an hour old.
                    current_price = ltp
                    stop_price = float(round_stop(symbol, pattern.stop_loss, pattern.direction.value))
                    sl_dist = abs(current_price - stop_price)
                    if sl_dist <= 0:
                        continue

                    # Minimum SL distance: 0.5% of price.
                    # Backtest showed that without this floor, tight-SL setups produce
                    # large positions that hit the 30% per-trade cap and consume the
                    # ₹5L total capital faster, blocking later trades. Keep production
                    # sizing rules to preserve the trade-cycling behaviour.
                    min_sl_dist = current_price * 0.005
                    if sl_dist < min_sl_dist:
                        sl_dist = min_sl_dist

                    # Position sizing — production parameters preserved.
                    # 1% risk per trade = ₹5,000. 30% per-trade ceiling = ₹1.5L.
                    # The 30% cap is essential at ₹5L scale: it diversifies across
                    # multiple trades per day instead of one giant trade eating most
                    # of the capital.
                    risk_amount = PAPER_CAPITAL * 0.01           # ₹5,000
                    max_position_value = PAPER_CAPITAL * 0.30    # ₹1,50,000 per trade
                    quantity = max(1, int(risk_amount / sl_dist))
                    # Apply event-aware size multiplier (1.0 = no event, 0.5 = MEDIUM event)
                    if event_size_multiplier < 1.0:
                        quantity = max(1, int(quantity * event_size_multiplier))
                    position_value = quantity * current_price

                    # Cap at min(per-trade ceiling, remaining capital)
                    effective_max = min(max_position_value, remaining_capital)
                    if position_value > effective_max:
                        quantity = max(1, int(effective_max / current_price))
                        position_value = quantity * current_price
                        if position_value > effective_max or quantity < 1:
                            continue

                    # Minimum position value gate — below ₹30K the fixed broker
                    # cost (₹54/round-trip) exceeds typical intraday profit.
                    if position_value < MIN_POSITION_VALUE:
                        scan_result["trades_skipped"] += 1
                        scan_result["skipped_reasons"].append(
                            f"{symbol}: pos ₹{position_value:.0f} < min ₹{MIN_POSITION_VALUE:.0f}"
                        )
                        continue

                    # ----------------------------------------------------------------
                    # ORDER PLACEMENT — branches on paper-vs-live
                    # ----------------------------------------------------------------
                    funnel["after_risk"] += 1
                    if live_mode_active and all_live_clients:
                        # ====== LIVE PATH — execute on every authenticated account ======
                        any_success = False
                        for live_acct_id, live_fyers in all_live_clients.items():
                            try:
                                from backend.core.kill_switch import get_kill_switch_manager
                                acct_ks = get_kill_switch_manager().is_account_stopped(live_acct_id)
                            except Exception:
                                acct_ks = False

                            try:
                                db_pf = get_async_session()
                                async with db_pf as pf_session:
                                    pf_result = await evaluate_preflight(
                                        pf_session,
                                        account_id=live_acct_id,
                                        candidate_confidence=final_score,
                                        candidate_position_value=position_value,
                                        is_account_authenticated=True,
                                        is_kill_switch_active=acct_ks,
                                        config=live_cfg,
                                    )
                            except Exception as exc:
                                logger.error("Preflight error acct=%s sym=%s: %s", live_acct_id, symbol, exc)
                                continue

                            if not pf_result.allowed:
                                logger.info("LIVE preflight blocked %s acct=%s: %s", symbol, live_acct_id, pf_result.reason)
                                continue

                            if not await _claim_signal(
                                f"LIVE:{live_acct_id}", symbol, tf_label, pattern.name,
                                pattern.direction.value, candle_time,
                            ):
                                logger.info("LIVE duplicate signal skipped: %s acct=%s", symbol, live_acct_id)
                                continue

                            live_request = LiveTradeRequest(
                                account_id=live_acct_id,
                                symbol=symbol,
                                timeframe=tf_label,
                                direction=pattern.direction.value,
                                quantity=quantity,
                                entry_price=current_price,
                                stop_loss_price=stop_price,
                                pattern_name=f"{pattern.name} ({tf_label})",
                                confidence_score=final_score,
                            )
                            db_live = get_async_session()
                            async with db_live as session:
                                exec_result = await execute_live_trade(live_fyers, live_request, session)

                            if exec_result.success:
                                any_success = True
                                logger.warning(
                                    "LIVE TRADE: acct=%s %s %s entry=%.2f sl=%.2f qty=%d oid=%s",
                                    live_acct_id, symbol, pattern.direction.value,
                                    current_price, float(pattern.stop_loss), quantity,
                                    exec_result.entry_order_id,
                                )
                            else:
                                logger.error("LIVE TRADE FAILED: acct=%s %s reason=%s", live_acct_id, symbol, exec_result.error_code)

                        if any_success:
                            scan_result["trades_opened"] += 1
                            remaining_capital -= position_value
                            open_positions_snapshot.append({
                                "symbol": symbol, "direction": pattern.direction.value,
                            })
                        else:
                            scan_result["trades_skipped"] += 1
                    else:
                        # ====== PAPER PATH (default) ======
                        if not await _claim_signal(
                            "PAPER", symbol, tf_label, pattern.name,
                            pattern.direction.value, candle_time,
                        ):
                            scan_result["trades_skipped"] += 1
                            scan_result["skipped_reasons"].append(
                                f"{symbol} {pattern.name}({tf_label}): duplicate signal"
                            )
                            continue
                        db_trade = get_async_session()
                        async with db_trade as session:
                            paper_pos = PaperPosition(
                                owner_account_id=owner_account_id,
                                symbol=symbol,
                                timeframe=tf_label,
                                direction=pattern.direction.value,
                                quantity=quantity,
                                entry_price=current_price,
                                current_price=current_price,
                                stop_loss=stop_price,
                                confidence_score=final_score,
                                pattern_name=f"{pattern.name} ({tf_label})",
                                status="OPEN",
                                pnl=0.0,
                                pnl_percent=0.0,
                                slippage_applied=0.05,
                            )
                            session.add(paper_pos)
                            await session.commit()
                            scan_result["trades_opened"] += 1
                            remaining_capital -= position_value
                            open_positions_snapshot.append({
                                "symbol": symbol,
                                "direction": pattern.direction.value,
                            })
                            logger.info(
                                "Paper trade: %s %s %s(%s) entry=%.2f sl=%.2f conf=%d qty=%d invested=%.0f remaining=%.0f",
                                symbol, pattern.direction.value, pattern.name, tf_label,
                                current_price, float(pattern.stop_loss), final_score, quantity,
                                position_value, remaining_capital,
                            )
                    open_symbols.add(symbol)  # keeps the ORB check below off it
                    break  # One trade per symbol

                # ── Task 7: ORB breakout signal ──────────────────────────────────
                # Fires only when symbol is within ORB window (09:45–11:30 IST)
                # and no pattern-based trade was already opened for this symbol.
                if symbol not in open_symbols and remaining_capital > 0:
                    try:
                        _orb_window_start = now_ist.replace(hour=9, minute=45, second=0, microsecond=0)
                        _orb_window_end = now_ist.replace(hour=11, minute=30, second=0, microsecond=0)
                        if _orb_window_start <= now_ist <= _orb_window_end:
                            from sqlalchemy import text as _orb_text
                            db_orb = get_async_session()
                            async with db_orb as orb_session:
                                orb_row = await orb_session.execute(
                                    _orb_text(
                                        "SELECT orb_high, orb_low FROM orb_ranges "
                                        "WHERE symbol = :sym AND trade_date = CURRENT_DATE AND is_valid = TRUE"
                                    ),
                                    {"sym": symbol},
                                )
                                orb_data = orb_row.fetchone()

                            if orb_data:
                                orb_high = float(orb_data[0])
                                orb_low = float(orb_data[1])
                                orb_cur_price = ltp

                                orb_direction: str | None = None
                                # Breakout long: price > ORB high + 0.2%
                                if orb_cur_price > orb_high * 1.002:
                                    orb_direction = "LONG"
                                # Breakdown short: price < ORB low - 0.2%
                                elif orb_cur_price < orb_low * 0.998:
                                    orb_direction = "SHORT"

                                if orb_direction:
                                    # Volume confirmation on 1H: signal candle >= 1.5× avg
                                    orb_vols = [c.volume for c in candles_1h]
                                    orb_vol_ok = True
                                    if len(orb_vols) >= 11:
                                        orb_avg_vol = sum(orb_vols[-11:-1]) / 10
                                        if orb_avg_vol > 0 and orb_vols[-1] < 1.5 * orb_avg_vol:
                                            orb_vol_ok = False

                                    orb_conf = 70  # ORB setups carry a fixed score
                                    if (
                                        orb_vol_ok and remaining_capital > 0
                                        and orb_conf >= min_confidence
                                    ):
                                        # ATR for stop loss
                                        from backend.core.indicators.atr_engine import ATRCalculator as _ATRCalcOrb
                                        _orb_highs = [float(c.high) for c in candles_1h]
                                        _orb_lows = [float(c.low) for c in candles_1h]
                                        _orb_closes = [float(c.close) for c in candles_1h]
                                        _orb_atr_vals = _ATRCalcOrb().calculate_atr(_orb_highs, _orb_lows, _orb_closes, 14)
                                        orb_atr = _orb_atr_vals[-1] if _orb_atr_vals else orb_cur_price * 0.01

                                        if orb_direction == "LONG":
                                            orb_sl = orb_cur_price - orb_atr
                                        else:
                                            orb_sl = orb_cur_price + orb_atr
                                        orb_sl = float(round_stop(symbol, orb_sl, orb_direction))
                                        orb_sl_dist = abs(orb_cur_price - orb_sl)
                                        if orb_sl_dist <= 0:
                                            orb_sl_dist = orb_cur_price * 0.005

                                        # Regime gate applies to ORB too
                                        if current_regime_dir == "BULLISH" and orb_direction == "SHORT":
                                            pass
                                        elif current_regime_dir == "BEARISH" and orb_direction == "LONG":
                                            pass
                                        else:
                                            orb_risk = PAPER_CAPITAL * 0.01
                                            orb_max_pos = PAPER_CAPITAL * 0.30
                                            orb_qty = max(1, int(orb_risk / orb_sl_dist))
                                            orb_pos_val = orb_qty * orb_cur_price
                                            effective_orb_max = min(orb_max_pos, remaining_capital)
                                            if orb_pos_val > effective_orb_max:
                                                orb_qty = max(1, int(effective_orb_max / orb_cur_price))
                                                orb_pos_val = orb_qty * orb_cur_price

                                            if orb_pos_val >= MIN_POSITION_VALUE and await _claim_signal(
                                                "PAPER", symbol, "1H", "ORB Breakout",
                                                orb_direction, now_ist.date(),
                                            ):
                                                db_orb_trade = get_async_session()
                                                async with db_orb_trade as orb_trade_session:
                                                    orb_pos = PaperPosition(
                                                        owner_account_id=owner_account_id,
                                                        symbol=symbol,
                                                        timeframe="1H",
                                                        direction=orb_direction,
                                                        quantity=orb_qty,
                                                        entry_price=orb_cur_price,
                                                        current_price=orb_cur_price,
                                                        stop_loss=orb_sl,
                                                        confidence_score=float(orb_conf),
                                                        pattern_name="ORB Breakout (1H)",
                                                        status="OPEN",
                                                        pnl=0.0,
                                                        pnl_percent=0.0,
                                                        slippage_applied=0.05,
                                                    )
                                                    orb_trade_session.add(orb_pos)
                                                    await orb_trade_session.commit()
                                                scan_result["trades_opened"] += 1
                                                remaining_capital -= orb_pos_val
                                                open_positions_snapshot.append({
                                                    "symbol": symbol, "direction": orb_direction,
                                                })
                                                logger.info(
                                                    "ORB trade: %s %s entry=%.2f sl=%.2f qty=%d invested=%.0f",
                                                    symbol, orb_direction, orb_cur_price,
                                                    orb_sl, orb_qty, orb_pos_val,
                                                )
                    except Exception as _orb_exc:
                        logger.debug("ORB check failed for %s: %s", symbol, _orb_exc)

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
            "Paper scan: %d/%d scanned (%d fetch failures), %d patterns, %d opened, %d skipped, %d updated, %d closed",
            scan_result["symbols_scanned"], scan_result["symbols_total"],
            scan_result["fetch_failures"], scan_result["patterns_found"],
            scan_result["trades_opened"], scan_result["trades_skipped"],
            scan_result["positions_updated"], scan_result["positions_closed"],
        )
        funnel["placed"] = scan_result["trades_opened"]
        logger.info(
            "Scan funnel: %s | scores: %s",
            " > ".join(f"{k}={funnel[k]}" for k in FUNNEL_STAGES),
            dict(sorted(scan_result["score_histogram"].items())),
        )
        # Log skip reason breakdown so we can diagnose blocked trades
        if scan_result.get("skipped_reasons"):
            from collections import Counter
            reason_categories: dict[str, int] = Counter()
            for reason in scan_result["skipped_reasons"]:
                # Extract the category part after the symbol info
                # e.g. "RELIANCE: low volume (...)" → "low volume"
                # e.g. "RELIANCE HAMMER(5M): 45 < 50" → "confidence below threshold"
                # e.g. "RELIANCE: SHORT blocked in BULLISH regime" → "regime blocked"
                r_lower = reason.lower()
                if "duplicate signal" in r_lower:
                    reason_categories["duplicate_signal"] += 1
                elif "banned pattern" in r_lower:
                    reason_categories["banned_pattern"] += 1
                elif "banned timeframe" in r_lower:
                    reason_categories["banned_timeframe"] += 1
                elif "blocklist" in r_lower or "adaptive" in r_lower:
                    reason_categories["adaptive_blocklist"] += 1
                elif "low volume" in r_lower:
                    reason_categories["low_volume"] += 1
                elif "regime" in r_lower and "blocked" in r_lower:
                    reason_categories["regime_blocked"] += 1
                elif "event" in r_lower:
                    reason_categories["event_blackout"] += 1
                elif "< " in reason and any(c.isdigit() for c in reason.split("< ")[-1][:3]):
                    reason_categories["confidence_below_threshold"] += 1
                elif "mtf" in r_lower or "MTF" in reason:
                    reason_categories["mtf_rejected"] += 1
                elif "4h" in r_lower or "4H" in reason:
                    reason_categories["4h_trend_rejected"] += 1
                elif "sector" in r_lower:
                    reason_categories["sector_limit"] += 1
                elif "cooldown" in r_lower:
                    reason_categories["symbol_cooldown"] += 1
                elif "min ₹" in reason or "pos ₹" in reason:
                    reason_categories["position_too_small"] += 1
                elif "drawdown" in r_lower:
                    reason_categories["drawdown_breaker"] += 1
                elif "time_filter" in r_lower:
                    reason_categories["time_filter"] += 1
                else:
                    reason_categories["other"] += 1
            logger.warning(
                "Paper scan SKIP BREAKDOWN: %s",
                " | ".join(f"{k}={v}" for k, v in sorted(reason_categories.items(), key=lambda x: -x[1])),
            )
            # Log first 10 individual reasons for debugging detail
            for reason in scan_result["skipped_reasons"][:10]:
                logger.info("  skip: %s", reason)


# --- Orchestrator callback functions ---


async def _execute_auto_squareoff():
    """Close all open paper AND live positions at current market prices."""
    fyers_client = _get_fyers_client()

    # --- Paper positions ---
    db_session = get_async_session()
    async with db_session as session:
        result = await session.execute(
            select(PaperPosition).where(PaperPosition.status == "OPEN")
        )
        open_positions = result.scalars().all()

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
        if closed or open_positions:
            logger.info("Auto square-off (paper): %d/%d positions closed", closed, len(open_positions))

    # --- Live positions: each closed through its own account's client ---
    live_closed, live_total = await close_live_positions("AUTO_SQUAREOFF")
    if live_total:
        logger.warning("Auto square-off (live): %d/%d positions closed", live_closed, live_total)
    elif not closed:
        logger.info("Auto square-off: no open positions")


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
    fetch_failures = 0
    for symbol in NIFTY_50_FALLBACK:
        try:
            # Worker thread: the FYERS rate limiter waits for a free slot
            # there instead of failing fast as it does on the event loop.
            data = await asyncio.to_thread(fyers_client.history, data={
                "symbol": symbol, "resolution": "D",
                "date_format": "1", "range_from": str(start_date),
                "range_to": str(end_date), "cont_flag": "1",
            })
            if data.get("s") != "ok":
                fetch_failures += 1
                logger.warning("Stock selection fetch failed for %s: %s",
                               symbol, data.get("message"))
                continue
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

    logger.info("Stock selection: %d symbols selected for today (%d fetch failures)",
                len(watchlist), fetch_failures)
    return len(watchlist)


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
    from backend.core.candle_aggregator import closed_only
    candles = closed_only(data.get("candles", []) or [], 15, _now_ist())
    if len(candles) < 20:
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
