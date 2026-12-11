"""Orders FYERS never confirmed, and the user's answer to what became of them."""

import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend.api.dependencies import get_current_user, require_admin
from backend.core.config import get_settings
from backend.services import orders
from backend.services.account_auth_manager import get_account_auth_manager
from backend.services.order_recovery import resolve_by_user

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/orders", tags=["orders"])

CONFIRM_PHRASE = "I CHECKED FYERS"


class ResolveRequest(BaseModel):
    # "arrived": FYERS got it (whatever came of it). "never_arrived": it didn't.
    outcome: Literal["arrived", "never_arrived"]
    confirm: str


@router.get("/unresolved")
async def list_unresolved(username: str = Depends(get_current_user)):
    """Orders in doubt. Their symbols take no new trades."""
    window = get_settings().order_reconcile_seconds
    return {"orders": [{
        "tag": i.tag,
        "account_id": i.account_id,
        "symbol": i.symbol,
        "purpose": i.purpose,
        "sent_at": i.created_at.isoformat(),
        "quantity": (i.payload or {}).get("qty"),
        "side": "BUY" if (i.payload or {}).get("side") == 1 else "SELL",
        # Until the window is over, it is still being looked for.
        "needs_you": i.age >= window,
    } for i in await orders.store.unfinished()
        if i.status != orders.ACCEPTED and not orders.being_placed(i.tag)
        and not orders.being_placed(i.parent_tag)]}


@router.post("/{tag}/resolve")
async def resolve(tag: str, body: ResolveRequest, username: str = Depends(require_admin)):
    """Record what the user found at FYERS. Sends no order in its place."""
    if body.confirm != CONFIRM_PHRASE:
        raise HTTPException(status_code=400, detail=f"Requires confirm='{CONFIRM_PHRASE}'")
    intent = await orders.store.get(tag)
    if intent is None or intent.status not in (
            orders.CREATED, orders.SENDING, orders.UNKNOWN):
        raise HTTPException(status_code=404, detail="That order is not waiting to be resolved")
    if intent.age < get_settings().order_reconcile_seconds:
        raise HTTPException(status_code=409, detail="Still looking for it; try again in a minute")
    client = get_account_auth_manager()._managers.get(intent.account_id)
    if client is not None and not getattr(client, "_fyers_model", None):
        client = None
    try:
        await resolve_by_user(intent, client, body.outcome == "arrived", username)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return {"resolved": tag, "outcome": body.outcome}
