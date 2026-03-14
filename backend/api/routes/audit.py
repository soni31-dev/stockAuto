"""Audit trail API endpoints for SEBI compliance.

Story 16.1: 5-Year Audit Trail with Immutable Logs
"""

import logging
from datetime import date
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.dependencies import get_current_user, get_db
from backend.services.audit_logger import export_audit_csv, query_audit_trail

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("")
async def list_audit_events(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    event_type: Optional[str] = Query(None),
    symbol: Optional[str] = Query(None),
    account_id: Optional[int] = Query(None),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Query audit trail with filtering and pagination."""
    records, total = await query_audit_trail(
        db,
        start_date=start_date,
        end_date=end_date,
        event_type=event_type,
        symbol=symbol,
        account_id=account_id,
        limit=limit,
        offset=offset,
    )

    return {
        "events": [
            {
                "id": r.id,
                "timestamp": r.timestamp.isoformat() if r.timestamp else None,
                "event_type": r.event_type,
                "symbol": r.symbol,
                "account_id": r.account_id,
                "actor": r.actor,
                "decision_data": r.decision_data,
                "metadata": r.metadata_,
            }
            for r in records
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/export")
async def export_audit(
    start_date: date = Query(...),
    end_date: date = Query(...),
    event_type: Optional[str] = Query(None),
    symbol: Optional[str] = Query(None),
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Export audit trail as CSV for compliance reporting."""
    if end_date < start_date:
        raise HTTPException(status_code=400, detail="end_date must be after start_date")

    csv_content = await export_audit_csv(
        db, start_date=start_date, end_date=end_date,
        event_type=event_type, symbol=symbol,
    )

    filename = f"audit_trail_{start_date}_{end_date}.csv"
    return StreamingResponse(
        iter([csv_content]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )
