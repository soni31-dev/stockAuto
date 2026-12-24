"""Positions REST and WebSocket endpoints — Stories 14.1 & 14.2."""

import asyncio
import logging
from types import SimpleNamespace
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.auth import verify_token
from backend.api.dependencies import get_current_user, get_db
from backend.database import get_async_session
from backend.models.audit_log import AuditLog
from backend.models.position import Position

from backend.services.loss_limit import OUTSIDE_SECONDS

logger = logging.getLogger(__name__)

router = APIRouter(tags=["positions"])
ws_router = APIRouter(tags=["positions-ws"])

# Statuses that represent an open/active position
_OPEN_STATUSES = ["OPEN", "ACTIVE", "PARTIAL_EXIT"]


# --- Pydantic Schemas ---


class PositionResponse(BaseModel):
    """Single position response with all dashboard-required fields."""

    id: int
    symbol: str
    timeframe: str
    direction: str
    entry_price: float
    current_price: float | None = None
    quantity: int
    unrealized_pnl: float | None = None
    realized_pnl: float | None = None
    sl_price: float
    confidence_score: float | None = None
    pattern_detected: str | None = None
    status: str
    account_id: str
    # The stop-loss actually working at FYERS (see order_recovery.live_stop_ids).
    # sl_price above is only the planned price.
    stop_loss_live: bool = False
    stop_loss_order_id: str | None = None
    # What FYERS last showed for it (the safety monitor reads it every 20 s):
    # 3 = SL-M, 4 = stop-limit with this limit. None until first read.
    stop_loss_type: int | None = None
    stop_loss_limit: float | None = None
    # A stop-loss the user placed by hand in the FYERS app: working, not ours,
    # never touched by this app (see order_recovery.manual_stops).
    stop_loss_manual: bool = False

    model_config = {"from_attributes": True}


class OutsideOrder(BaseModel):
    """A working FYERS order that is not this app's: shown, never touched."""

    account_id: str
    order_id: str
    symbol: str
    side: str
    quantity: int
    price: float | None = None      # its trigger, else its limit; None: at market


class PositionListResponse(BaseModel):
    """List of positions with count."""

    positions: list[PositionResponse]
    count: int
    # Working FYERS orders this app did not place.
    outside_orders: list[OutsideOrder] = []


class DimensionScores(BaseModel):
    """Individual dimension scores (normalized 0-100)."""

    order_flow: float | None = None
    ema: float | None = None
    rsi: float | None = None
    macd: float | None = None
    sr_vwap: float | None = None
    fii_dii: float | None = None


class ConfidenceBreakdownResponse(BaseModel):
    """6-dimension confidence breakdown for a position."""

    position_id: int
    final_score: int
    dimension_breakdown: DimensionScores
    dimension_weights: DimensionScores
    raw_scores: DimensionScores
    dimensions_available: int
    dimensions_missing: list[str]
    pattern_detected: str | None = None
    entry_reasoning: str | None = None


# --- Helpers ---


async def _live_stops(positions) -> dict[int, str | None]:
    """Each position's live stop-loss order id. If that can't be read, none is
    shown as live: better a false alarm than a false all-clear."""
    from backend.services.order_recovery import live_stop_ids
    try:
        return await live_stop_ids(positions)
    except Exception as exc:
        logger.error("Live stop-losses unreadable: %s", exc)
        return {p.id: None for p in positions}


async def _manual_stops(positions, stops) -> dict[int, str | None]:
    """The stop-loss placed by hand at FYERS, for each position without one of ours."""
    from backend.services.order_recovery import manual_stop_ids
    try:
        return await manual_stop_ids([p for p in positions if stops[p.id] is None])
    except Exception as exc:
        logger.error("Manual stop-losses unreadable: %s", exc)
        return {}


def _number(value, kind):
    """The value as int/float if the row holds a number (NULL until the stop is first read)."""
    return kind(value) if isinstance(value, (int, float, Decimal)) else None


def _position_to_dict(p: Position, live_stop: str | None = None) -> dict:
    """Convert a Position ORM object to a dict for JSON serialization."""
    return {
        "id": p.id,
        "symbol": p.symbol,
        "timeframe": p.timeframe,
        "direction": p.direction,
        "entry_price": float(p.entry_price) if p.entry_price is not None else None,
        "current_price": None,
        "quantity": p.quantity,
        "unrealized_pnl": None,
        "realized_pnl": None,
        "sl_price": float(p.sl_price) if p.sl_price is not None else None,
        "confidence_score": None,
        "pattern_detected": None,
        "status": p.status,
        "account_id": str(p.account_id),
        "stop_loss_live": live_stop is not None,
        "stop_loss_order_id": live_stop,
        "stop_loss_type": _number(getattr(p, "sl_order_type", None), int),
        "stop_loss_limit": _number(getattr(p, "sl_limit_price", None), float),
    }


# --- REST Endpoint (Task 1) ---


@router.get("/positions", response_model=PositionListResponse)
async def get_positions(
    db: AsyncSession = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    """Return all active/partial-exit positions (DB + broker)."""
    # DB positions
    result = await db.execute(
        select(Position).where(Position.status.in_(_OPEN_STATUSES))
    )
    db_positions = result.scalars().all()
    stops = await _live_stops(db_positions)
    manual = await _manual_stops(db_positions, stops)
    recorded = [f for f in PositionResponse.model_fields
                if f not in ("stop_loss_live", "stop_loss_order_id", "stop_loss_manual")]
    all_positions = [PositionResponse.model_validate({
        **{f: getattr(p, f, None) for f in recorded},
        "stop_loss_live": stops[p.id] is not None, "stop_loss_order_id": stops[p.id],
        "stop_loss_manual": manual.get(p.id) is not None,
    }) for p in db_positions]

    # FYERS positions we have no record of (ours are listed above already).
    all_positions.extend(_not_ours(_fetch_broker_positions(), db_positions))

    return PositionListResponse(
        positions=all_positions,
        count=len(all_positions),
        outside_orders=await _outside_orders(),
    )


# Broker positions are shared by every dashboard's /ws/positions loop (one
# tick per second each) and the REST endpoint. Polling FYERS on every tick
# spent the account's per-minute API budget on its own (2 dashboards = 120
# calls/min against a 50/min plan) and starved the scan, so serve a cached
# copy and refresh it at most once per TTL.
BROKER_POSITIONS_TTL_SECONDS = 15.0
_broker_positions_cache: dict = {"at": 0.0, "positions": []}


def _not_ours(broker: list[PositionResponse], ours) -> list[PositionResponse]:
    """What FYERS holds beyond our records. Listing ours twice showed each live
    position again, as if it had no stop-loss; shares held on top of ours are the
    user's and are listed."""
    from backend.services.order_recovery import outside_part
    mine = {(str(p.account_id), p.symbol):
            p.quantity if p.direction == "LONG" else -p.quantity for p in ours}
    out = []
    for b in broker:
        key = (str(b.account_id), b.symbol)
        if key not in mine:
            out.append(b)
            continue
        extra = outside_part(b.quantity if b.direction == "LONG" else -b.quantity, mine[key])
        if extra:       # FYERS' P&L is for the whole holding, so none is shown
            out.append(b.model_copy(update={
                "quantity": abs(extra), "direction": "LONG" if extra > 0 else "SHORT",
                "unrealized_pnl": None, "realized_pnl": None}))
    return out


def _fetch_broker_positions() -> list[PositionResponse]:
    """Open FYERS positions for all connected accounts (cached, see TTL above)."""
    import time
    now = time.monotonic()
    if now - _broker_positions_cache["at"] < BROKER_POSITIONS_TTL_SECONDS:
        return list(_broker_positions_cache["positions"])
    # Stamp before fetching so concurrent ticks reuse the old copy meanwhile;
    # on failure the stale copy is served until the next TTL window.
    _broker_positions_cache["at"] = now
    positions = _fetch_broker_positions_uncached()
    if positions is not None:
        _broker_positions_cache["positions"] = positions
    return list(_broker_positions_cache["positions"])


async def _outside_orders() -> list[OutsideOrder]:
    """Working FYERS orders that are not ours, read once per OUTSIDE_SECONDS. A
    failed read keeps the last list rather than showing the orders as gone."""
    import time

    from backend.services.account_auth_manager import get_account_auth_manager
    from backend.services.order_recovery import foreign_orders, not_in_our_records
    cache, now = _broker_positions_cache, time.monotonic()
    if now - cache.get("orders_at", -OUTSIDE_SECONDS) < OUTSIDE_SECONDS:
        return cache.get("outside", [])
    cache["orders_at"] = now
    try:
        mgr = get_account_auth_manager()
        out = []
        for account_id in (mgr.authenticated_account_ids or []):
            client = mgr._managers.get(account_id)
            if not client or not client._fyers_model:
                continue
            rows = foreign_orders(client)
            if rows is None:
                return cache.get("outside", [])
            out += [OutsideOrder(
                account_id=str(account_id), order_id=str(o.get("id")),
                symbol=o.get("symbol") or "",
                side="BUY" if int(o.get("side") or 0) > 0 else "SELL",
                quantity=int(o.get("qty") or 0),
                price=float(o.get("stopPrice") or o.get("limitPrice") or 0) or None,
            ) for o in await not_in_our_records(account_id, rows)]
        cache["outside"] = out
    except Exception as exc:
        logger.warning("Outside orders not listed: %s", exc)
    return cache.get("outside", [])


def _fetch_broker_positions_uncached() -> list[PositionResponse] | None:
    """Fetch open positions from FYERS for all connected accounts.

    Returns None if any account's fetch failed, so the caller keeps its last
    good copy rather than showing positions as vanished.
    """
    from backend.services.account_auth_manager import get_account_auth_manager

    mgr = get_account_auth_manager()
    positions = []

    # No lazy re-authentication here on purpose.
    #
    # This used to run authenticate_account() via asyncio.run() on a worker
    # thread when no manager was registered. Two problems: it drove a full TOTP
    # broker login from a read path hit on every dashboard poll and every
    # WebSocket tick (a rate-limit hazard), and it used the module-global async
    # engine from a second event loop, which corrupted the shared asyncpg pool
    # ("attached to a different loop", then InternalClientError on unrelated
    # queries).
    #
    # Authentication belongs to startup and the explicit reconnect endpoint. If
    # nothing is authenticated we simply report no broker positions.
    if not mgr.authenticated_account_ids:
        logger.debug("No authenticated accounts — skipping broker position fetch")
        return positions

    failed = False
    for account_id in (mgr.authenticated_account_ids or []):
        fyers_model = mgr._managers.get(account_id)
        if not fyers_model or not fyers_model._fyers_model:
            continue

        try:
            resp = fyers_model._fyers_model.positions()
            if not isinstance(resp, dict) or resp.get("s") != "ok":
                logger.warning("FYERS positions fetch failed for %s: %s", account_id, resp)
                failed = True
                continue

            net_positions = resp.get("netPositions", resp.get("data", []))
            if not isinstance(net_positions, list):
                continue

            for p in net_positions:
                net_qty = p.get("netQty", 0)
                if net_qty == 0:
                    continue  # Skip closed/flat positions

                positions.append(PositionResponse(
                    id=hash(f"{account_id}:{p.get('symbol', '')}") % 2147483647,
                    symbol=p.get("symbol", ""),
                    timeframe="BROKER",
                    direction="LONG" if net_qty > 0 else "SHORT",
                    entry_price=float(p.get("buyAvg", 0) if net_qty > 0 else p.get("sellAvg", 0)),
                    current_price=float(p.get("ltp", 0)) if p.get("ltp") else None,
                    quantity=abs(net_qty),
                    unrealized_pnl=float(p.get("unrealized_profit", 0)) if p.get("unrealized_profit") is not None else None,
                    realized_pnl=float(p.get("realized_profit", 0)) if p.get("realized_profit") is not None else None,
                    sl_price=0.0,
                    confidence_score=None,
                    pattern_detected=p.get("productType", None),
                    status="ACTIVE",
                    account_id=account_id,
                ))
        except Exception as e:
            logger.error("Error fetching FYERS positions for %s: %s", account_id, e)
            failed = True

    return None if failed else positions


# --- Confidence Breakdown Endpoint (Story 14.2) ---


@router.get("/positions/{position_id}/confidence", response_model=ConfidenceBreakdownResponse)
async def get_confidence_breakdown(
    position_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    """Return 6-dimension confidence breakdown for a position."""
    position = await db.get(Position, position_id)
    if not position:
        raise HTTPException(status_code=404, detail="Position not found")

    result = await db.execute(
        select(AuditLog)
        .where(
            AuditLog.symbol == position.symbol,
            AuditLog.timeframe == position.timeframe,
            AuditLog.all_dimension_scores.isnot(None),
            AuditLog.event_type == "TRADE_ENTRY",
        )
        .order_by(AuditLog.logged_at.desc())
        .limit(1)
    )
    audit = result.scalar_one_or_none()
    if not audit or not audit.all_dimension_scores:
        raise HTTPException(status_code=404, detail="No confidence breakdown data")

    scores = audit.all_dimension_scores
    return ConfidenceBreakdownResponse(
        position_id=position_id,
        final_score=scores.get("final_score", 0),
        dimension_breakdown=scores.get("dimension_breakdown", {}),
        dimension_weights=scores.get("dimension_weights", {}),
        raw_scores=scores.get("raw_scores", {}),
        dimensions_available=scores.get("dimensions_available", 0),
        dimensions_missing=scores.get("dimensions_missing", []),
        pattern_detected=audit.pattern_detected,
        entry_reasoning=audit.decision_reasoning,
    )


# --- WebSocket Endpoint (Task 2) ---


@ws_router.websocket("/ws/positions")
async def websocket_positions(
    websocket: WebSocket,
    token: str = Query(default=None),
):
    """Broadcast active positions every 1 second over WebSocket."""
    if not token:
        await websocket.close(code=1008)
        return
    try:
        verify_token(token)
    except Exception:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    try:
        while True:
            # Query DB for current positions
            positions_data: list[dict] = []
            try:
                session = get_async_session()
                try:
                    result = await session.execute(
                        select(Position).where(Position.status.in_(_OPEN_STATUSES))
                    )
                    rows = result.scalars().all()
                    stops = await _live_stops(rows)
                    positions_data = [_position_to_dict(p, stops[p.id]) for p in rows]
                finally:
                    await session.close()
            except Exception:
                logger.exception("Error querying positions for WebSocket")

            # Add FYERS positions we have no record of
            try:
                ours = [SimpleNamespace(**d) for d in positions_data]
                for bp in _not_ours(_fetch_broker_positions(), ours):
                    positions_data.append(bp.model_dump())
            except Exception:
                pass  # Don't break WebSocket if broker fetch fails

            await websocket.send_json({
                "positions": positions_data,
                "outside_orders": [o.model_dump() for o in await _outside_orders()],
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })
            # Use receive with timeout to detect client disconnect quickly
            try:
                await asyncio.wait_for(websocket.receive_text(), timeout=1.0)
            except asyncio.TimeoutError:
                continue
    except WebSocketDisconnect:
        logger.info("WebSocket client disconnected from /ws/positions")
    except Exception:
        pass
