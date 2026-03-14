"""Positions REST and WebSocket endpoints — Stories 14.1 & 14.2."""

import asyncio
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.auth import verify_token
from backend.api.dependencies import get_current_user, get_db
from backend.database import get_async_session
from backend.models.audit_log import AuditLog
from backend.models.position import Position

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

    model_config = {"from_attributes": True}


class PositionListResponse(BaseModel):
    """List of positions with count."""

    positions: list[PositionResponse]
    count: int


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


def _position_to_dict(p: Position) -> dict:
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
    }


# --- REST Endpoint (Task 1) ---


@router.get("/positions", response_model=PositionListResponse)
async def get_positions(
    db: AsyncSession = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    """Return all active/partial-exit positions."""
    result = await db.execute(
        select(Position).where(Position.status.in_(_OPEN_STATUSES))
    )
    positions = result.scalars().all()
    return PositionListResponse(
        positions=[PositionResponse.model_validate(p) for p in positions],
        count=len(positions),
    )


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
                    positions_data = [
                        _position_to_dict(p) for p in result.scalars().all()
                    ]
                finally:
                    await session.close()
            except Exception:
                logger.exception("Error querying positions for WebSocket")

            await websocket.send_json({
                "positions": positions_data,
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
