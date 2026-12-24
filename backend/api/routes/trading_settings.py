"""Trading Settings page: per-account PAPER and LIVE limits, and today's usage."""

import logging
import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.dependencies import get_current_user, get_db
from backend.core.config import get_settings
from backend.core.trading_settings import (
    DEFAULT_CONFIDENCE_THRESHOLD, FLAG_NAMES, LABELS, LIVE, MODES, NUMBER_NAMES, PAPER, InvalidSettings,
)
from backend.models.account import Account
from backend.services.trading_account import (
    SettingsUnavailable, _settings_row, halted_symbols, is_live_mode, load_settings, load_state,
    open_positions, save_settings,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/trading-settings", tags=["trading-settings"])

LIVE_CONFIRM_PHRASE = "UPDATE LIVE SETTINGS"


class SaveRequest(BaseModel):
    values: dict[str, bool | str | int | float | None]
    # Must be LIVE_CONFIRM_PHRASE to change a LIVE profile.
    confirm: str | None = None


class FundsUnavailable(RuntimeError):
    pass


def available_funds(account_id: str) -> Decimal:
    """Available balance FYERS reports for this account."""
    from backend.services.account_auth_manager import get_account_auth_manager
    manager = get_account_auth_manager()._managers.get(account_id)
    if not manager or not getattr(manager, "_fyers_model", None):
        raise FundsUnavailable("the account isn't connected to FYERS")
    try:
        result = manager._fyers_model.funds()
    except Exception as exc:
        raise FundsUnavailable(str(exc)) from exc
    if not isinstance(result, dict) or result.get("s") != "ok":
        raise FundsUnavailable(str((result or {}).get("message", "FYERS error")))
    for row in result.get("fund_limit") or []:
        if row.get("id") == 10:  # 10 = Available Balance
            return Decimal(str(row["equityAmount"]))
    raise FundsUnavailable("FYERS didn't report an available balance")


def _profile(row: dict | None) -> dict | None:
    if row is None:
        return None
    return {
        **{f: float(row[f]) for f in NUMBER_NAMES},
        **{f: bool(row[f]) for f in FLAG_NAMES},
        "updated_by": row["updated_by"], "updated_at": row["updated_at"].isoformat(),
    }


async def _account(db: AsyncSession, account_id: str) -> Account:
    try:
        uuid.UUID(account_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Account not found")
    account = (await db.execute(
        select(Account).where(Account.id == account_id))).scalar_one_or_none()
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    return account


def _check_mode(mode: str) -> str:
    mode = mode.upper()
    if mode not in MODES:
        raise HTTPException(status_code=404, detail="Mode must be PAPER or LIVE")
    return mode


@router.get("")
async def get_trading_settings(
    username: str = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    """Every account's two profiles, with its available FYERS funds."""
    accounts = (await db.execute(select(Account).order_by(Account.account_name))).scalars().all()
    out = []
    for account in accounts:
        account_id = str(account.id)
        try:
            funds, funds_error = float(available_funds(account_id)), None
        except FundsUnavailable as exc:
            funds, funds_error = None, str(exc)
        out.append({
            "account_id": account_id,
            "account_name": account.account_name,
            "paper": _profile(await _settings_row(db, account_id, PAPER)),
            "live": _profile(await _settings_row(db, account_id, LIVE)),
            "available_funds": funds,
            "funds_error": funds_error,
        })
    return {
        "active_mode": LIVE if await is_live_mode(db) else PAPER,
        "is_admin": username == get_settings().admin_username,
        "default_confidence": DEFAULT_CONFIDENCE_THRESHOLD,
        "labels": LABELS,
        "accounts": out,
    }


@router.get("/today")
async def get_today(
    username: str = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    """Today's net P&L, loss limit and trades used, per account (active mode)."""
    from backend.core.trade_gate import HALT_REASONS
    from backend.services.loss_limit import live_prices
    from backend.services.account_auth_manager import get_account_auth_manager

    mode = LIVE if await is_live_mode(db) else PAPER
    accounts = (await db.execute(select(Account).where(
        Account.is_active == True).order_by(Account.account_name))).scalars().all()  # noqa: E712
    out = []
    for account in accounts:
        account_id = str(account.id)
        held = sorted({p["symbol"] for p in await open_positions(db, account_id, mode)})
        marks = await live_prices(
            db, account_id, mode, get_account_auth_manager()._managers.get(account_id), held)
        state = await load_state(db, account_id, mode, marks)
        stopped = await halted_symbols(db, account_id, mode)
        try:
            s = await load_settings(db, account_id, mode)
        except SettingsUnavailable:
            s = None
        loss = max(Decimal(0), -state.net_pnl)
        out.append({
            "account_id": account_id,
            "account_name": account.account_name,
            "mode": mode,
            "settings_missing": s is None,
            # Unknown (null) while an open position has no live price.
            "pnl_known": state.pnl_known,
            "without_price": [s for s in held if s not in marks],
            "stopped_symbols": sorted(stopped),
            "net_pnl": float(state.net_pnl) if state.pnl_known else None,
            "gross_pnl": float(state.gross_pnl) if state.pnl_known else None,
            "charges": float(state.charges) if state.pnl_known else None,
            "loss_limit": float(s.daily_loss_limit) if s else None,
            "loss_limit_used": float(loss) if state.pnl_known else None,
            "trades_today": state.trades_today,
            "max_trades": s.max_trades_per_day if s else None,
            "open_positions": state.open_positions,
            "max_open_positions": s.max_open_positions if s else None,
            "halted": state.halted,
            "halt_reason": HALT_REASONS.get(state.halt_reason) if state.halted else None,
        })
    return {"mode": mode, "accounts": out}


@router.put("/{account_id}/{mode}")
async def put_trading_settings(
    account_id: str, mode: str, body: SaveRequest,
    username: str = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    """Save one profile. Applies to new trades only.

    LIVE needs the admin user, the confirmation phrase, and can't exceed the
    funds FYERS reports as available.
    """
    mode = _check_mode(mode)
    funds = None
    if mode == LIVE:
        if username != get_settings().admin_username:
            raise HTTPException(status_code=403, detail="Admin permission required")
        if body.confirm != LIVE_CONFIRM_PHRASE:
            raise HTTPException(
                status_code=400,
                detail=f"Changing live settings requires confirm='{LIVE_CONFIRM_PHRASE}'")
    await _account(db, account_id)
    if mode == LIVE:
        try:
            funds = available_funds(account_id)
        except FundsUnavailable as exc:
            raise HTTPException(
                status_code=503,
                detail=f"Can't save live settings: available funds unknown ({exc})")
    try:
        await save_settings(db, account_id, mode, body.values, username, funds)
    except InvalidSettings as exc:
        raise HTTPException(
            status_code=422, detail={"message": str(exc), "errors": exc.errors})
    logger.warning("%s trading settings for account %s saved by %s", mode, account_id, username)
    return _profile(await _settings_row(db, account_id, mode))


@router.get("/{account_id}/audit")
async def get_settings_audit(
    account_id: str, limit: int = 100,
    username: str = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    """Who changed what, newest first."""
    await _account(db, account_id)
    rows = (await db.execute(
        text("SELECT mode, field, old_value, new_value, changed_by, changed_at "
             "FROM settings_audit WHERE account_id = :a ORDER BY id DESC LIMIT :n"),
        {"a": account_id, "n": max(1, min(limit, 500))},
    )).mappings().all()
    return {"changes": [{**r, "changed_at": r["changed_at"].isoformat(),
                         "label": LABELS.get(r["field"], r["field"])} for r in rows]}
