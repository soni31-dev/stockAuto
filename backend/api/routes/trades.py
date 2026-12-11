"""Trade history endpoints — Story 14.4."""

import csv
import io
import logging
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.dependencies import get_current_user, get_db
from backend.core.charges import intraday_costs
from backend.models.audit_log import AuditLog
from backend.models.position import Position

logger = logging.getLogger(__name__)

router = APIRouter(tags=["trades"])


# --- Pydantic Schemas ---


class TradeResponse(BaseModel):
    id: int
    symbol: str
    timeframe: str
    direction: str
    pattern_detected: str | None = None
    confidence_score: int | None = None
    entry_price: float
    exit_price: float | None = None
    quantity: int
    pnl: float | None = None            # gross
    charges: float | None = None
    net_pnl: float | None = None        # after charges
    pnl_pct: float | None = None
    duration_seconds: float | None = None
    exit_reason: str | None = None
    opened_at: str
    closed_at: str | None = None
    account_id: str

    model_config = {"from_attributes": True}


class TradeListResponse(BaseModel):
    trades: list[TradeResponse]
    total_count: int
    page: int
    page_size: int
    total_pages: int


class TradeDetailResponse(TradeResponse):
    dimension_breakdown: dict | None = None
    entry_reasoning: str | None = None


class AlertEntryResponse(BaseModel):
    id: int
    event_type: str
    event_description: str
    symbol: str | None = None
    timeframe: str | None = None
    logged_at: str


# --- Helpers ---


def _position_to_trade(p: Position, audit: AuditLog | None = None) -> dict:
    """Convert a closed Position to a trade dict with computed fields."""
    entry = float(p.entry_price)
    exit_val = float(p.exit_price) if p.exit_price is not None else None

    pnl = charges = net = None
    pnl_pct = None
    if exit_val is not None:
        direction_mult = 1 if p.direction == "LONG" else -1
        pnl = round((exit_val - entry) * p.quantity * direction_mult, 2)
        pnl_pct = round((exit_val - entry) / entry * 100 * direction_mult, 2) if entry else None

        if p.charges is not None:
            charges = float(p.charges)
        else:
            charges = float(
                intraday_costs(entry, exit_val, p.quantity, p.direction).charges)
        net = round(pnl - charges, 2)

    duration_seconds = None
    if p.closed_at and p.opened_at:
        duration_seconds = (p.closed_at - p.opened_at).total_seconds()

    result = {
        "id": p.id,
        "symbol": p.symbol,
        "timeframe": p.timeframe,
        "direction": p.direction,
        "pattern_detected": audit.pattern_detected if audit else None,
        "confidence_score": audit.confidence_score if audit else None,
        "entry_price": entry,
        "exit_price": exit_val,
        "quantity": p.quantity,
        "pnl": pnl,
        "charges": charges,
        "net_pnl": net,
        "pnl_pct": pnl_pct,
        "duration_seconds": duration_seconds,
        "exit_reason": p.exit_reason,
        "opened_at": p.opened_at.isoformat() if p.opened_at else None,
        "closed_at": p.closed_at.isoformat() if p.closed_at else None,
        "account_id": str(p.account_id),
    }
    return result


def _build_trade_query(
    date_from: date | None,
    date_to: date | None,
    symbol: str | None,
    timeframe: str | None,
    outcome: str | None,
):
    """Build base query for closed positions with filters."""
    query = select(Position).where(Position.status == "CLOSED")

    if date_from:
        query = query.where(Position.closed_at >= datetime.combine(date_from, datetime.min.time(), tzinfo=timezone.utc))
    if date_to:
        query = query.where(Position.closed_at <= datetime.combine(date_to, datetime.max.time(), tzinfo=timezone.utc))
    if symbol:
        query = query.where(Position.symbol == symbol.upper())
    if timeframe:
        query = query.where(Position.timeframe == timeframe)

    return query


async def _get_audit_for_position(db: AsyncSession, position: Position) -> AuditLog | None:
    """Find the trade decision audit log entry for a position."""
    if not position.opened_at:
        return None

    window_start = position.opened_at - timedelta(minutes=5)
    window_end = position.opened_at + timedelta(minutes=5)

    result = await db.execute(
        select(AuditLog)
        .where(
            AuditLog.event_type == "TRADE_DECISION",
            AuditLog.symbol == position.symbol,
            AuditLog.trade_executed.is_(True),
            AuditLog.logged_at >= window_start,
            AuditLog.logged_at <= window_end,
        )
        .order_by(AuditLog.logged_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def _get_audits_for_positions(
    db: AsyncSession, positions: list[Position],
) -> dict[int, AuditLog]:
    """Bulk-fetch trade decision audit entries for a list of positions.

    Returns a dict mapping position.id → AuditLog (or missing if none found).
    Uses a single query with OR conditions instead of N+1 queries.
    """
    if not positions:
        return {}

    # Build time windows for all positions
    conditions = []
    pos_map: dict[str, list[Position]] = {}
    for p in positions:
        if not p.opened_at:
            continue
        pos_map.setdefault(p.symbol, []).append(p)

    if not pos_map:
        return {}

    # Single query: get all TRADE_DECISION entries for relevant symbols in time range
    all_symbols = list(pos_map.keys())
    min_time = min(
        p.opened_at - timedelta(minutes=5)
        for p in positions if p.opened_at
    )
    max_time = max(
        p.opened_at + timedelta(minutes=5)
        for p in positions if p.opened_at
    )

    result = await db.execute(
        select(AuditLog)
        .where(
            AuditLog.event_type == "TRADE_DECISION",
            AuditLog.symbol.in_(all_symbols),
            AuditLog.trade_executed.is_(True),
            AuditLog.logged_at >= min_time,
            AuditLog.logged_at <= max_time,
        )
        .order_by(AuditLog.logged_at.desc())
    )
    audit_entries = result.scalars().all()

    # Match each position to its closest audit entry
    result_map: dict[int, AuditLog] = {}
    for p in positions:
        if not p.opened_at:
            continue
        window_start = p.opened_at - timedelta(minutes=5)
        window_end = p.opened_at + timedelta(minutes=5)
        for audit in audit_entries:
            if (
                audit.symbol == p.symbol
                and audit.logged_at
                and window_start <= audit.logged_at <= window_end
            ):
                result_map[p.id] = audit
                break

    return result_map


def _filter_by_outcome(trades: list[dict], outcome: str | None) -> list[dict]:
    """Post-filter trades by win/loss outcome."""
    if not outcome:
        return trades
    if outcome.lower() == "win":
        return [t for t in trades if t["net_pnl"] is not None and t["net_pnl"] > 0]
    if outcome.lower() == "loss":
        return [t for t in trades if t["net_pnl"] is not None and t["net_pnl"] <= 0]
    return trades


async def _fetch_filtered_trades(
    db: AsyncSession,
    date_from: date | None,
    date_to: date | None,
    symbol: str | None,
    pattern: str | None,
    outcome: str | None,
    timeframe: str | None,
) -> list[dict]:
    """Shared logic: query positions, bulk-fetch audits, apply filters."""
    query = _build_trade_query(date_from, date_to, symbol, timeframe, outcome=None)
    query = query.order_by(Position.closed_at.desc())

    result = await db.execute(query)
    positions = result.scalars().all()

    audits = await _get_audits_for_positions(db, positions)

    all_trades = []
    for p in positions:
        audit = audits.get(p.id)
        if pattern and (not audit or audit.pattern_detected != pattern):
            continue
        all_trades.append(_position_to_trade(p, audit))

    return _filter_by_outcome(all_trades, outcome)


# --- Endpoints ---


@router.get("/trades", response_model=TradeListResponse)
async def get_trades(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    date_from: date | None = None,
    date_to: date | None = None,
    symbol: str | None = None,
    pattern: str | None = None,
    outcome: str | None = None,
    timeframe: str | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    """Return paginated trade history from closed positions."""
    all_trades = await _fetch_filtered_trades(
        db, date_from, date_to, symbol, pattern, outcome, timeframe,
    )

    total_count = len(all_trades)
    total_pages = max(1, (total_count + page_size - 1) // page_size)

    start = (page - 1) * page_size
    end = start + page_size
    page_trades = all_trades[start:end]

    return TradeListResponse(
        trades=[TradeResponse(**t) for t in page_trades],
        total_count=total_count,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/trades/export")
async def export_trades(
    date_from: date | None = None,
    date_to: date | None = None,
    symbol: str | None = None,
    pattern: str | None = None,
    outcome: str | None = None,
    timeframe: str | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    """Export filtered trades as CSV."""
    all_trades = await _fetch_filtered_trades(
        db, date_from, date_to, symbol, pattern, outcome, timeframe,
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Date", "Symbol", "Pattern", "Timeframe", "Direction",
        "Entry Price", "Exit Price", "Quantity", "Gross P&L", "P&L%", "Charges", "Net P&L",
        "Confidence", "Duration (min)", "Exit Reason",
    ])
    for t in all_trades:
        duration_min = round(t["duration_seconds"] / 60, 1) if t["duration_seconds"] is not None else ""
        writer.writerow([
            t["closed_at"] if t["closed_at"] is not None else "",
            t["symbol"],
            t["pattern_detected"] if t["pattern_detected"] is not None else "",
            t["timeframe"],
            t["direction"],
            t["entry_price"],
            t["exit_price"] if t["exit_price"] is not None else "",
            t["quantity"],
            t["pnl"] if t["pnl"] is not None else "",
            t["pnl_pct"] if t["pnl_pct"] is not None else "",
            t["charges"] if t["charges"] is not None else "",
            t["net_pnl"] if t["net_pnl"] is not None else "",
            t["confidence_score"] if t["confidence_score"] is not None else "",
            duration_min,
            t["exit_reason"] if t["exit_reason"] is not None else "",
        ])

    output.seek(0)
    from_str = date_from.isoformat() if date_from else "all"
    to_str = date_to.isoformat() if date_to else "now"
    filename = f"trades-{from_str}-to-{to_str}.csv"

    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/trades/{position_id}", response_model=TradeDetailResponse)
async def get_trade_detail(
    position_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    """Return full trade detail with confidence breakdown."""
    result = await db.execute(
        select(Position).where(Position.id == position_id, Position.status == "CLOSED")
    )
    position = result.scalar_one_or_none()

    if not position:
        raise HTTPException(status_code=404, detail="Trade not found")

    audit = await _get_audit_for_position(db, position)
    trade = _position_to_trade(position, audit)
    trade["dimension_breakdown"] = audit.all_dimension_scores if audit else None
    trade["entry_reasoning"] = audit.decision_reasoning if audit else None

    return TradeDetailResponse(**trade)
