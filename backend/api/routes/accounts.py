"""Account management CRUD and per-account trading control endpoints.

Story 4.8: Per-account kill switch and resume endpoints.
"""

import asyncio
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func as sqlfunc
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.dependencies import get_current_user, get_db
from backend.core.config import get_settings
from backend.core.kill_switch import (
    audit_kill_switch_event,
    get_kill_switch_manager,
    notify_kill_switch_event,
)
from backend.models.account import Account
from backend.schemas.account import (
    AccountCreate,
    AccountListResponse,
    AccountResponse,
    AccountUpdate,
)
from backend.utils.encryption import CredentialManager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/accounts", tags=["accounts"])

MAX_ACCOUNTS = 5


def _get_credential_manager() -> CredentialManager:
    """Create a CredentialManager using the configured Fernet key."""
    settings = get_settings()
    return CredentialManager(settings.fernet_key)


def _mask_credential(value: str) -> str:
    """Mask a credential for safe API response."""
    if not value:
        return ""
    return CredentialManager.mask_credential(value)


def _account_to_response(account: Account, cm: Optional[CredentialManager] = None) -> AccountResponse:
    """Convert Account ORM instance to response with masked credentials."""
    # Decrypt then mask for display, or just mask if no CredentialManager
    if cm and account.api_key_encrypted:
        try:
            decrypted_key = cm.decrypt_credential(account.api_key_encrypted)
            masked_key = _mask_credential(decrypted_key)
        except Exception:
            masked_key = "***"
    else:
        masked_key = "" if not account.api_key_encrypted else "***"

    if cm and account.api_secret_encrypted:
        try:
            decrypted_secret = cm.decrypt_credential(account.api_secret_encrypted)
            masked_secret = _mask_credential(decrypted_secret)
        except Exception:
            masked_secret = "***"
    else:
        masked_secret = "" if not account.api_secret_encrypted else "***"

    return AccountResponse(
        id=str(account.id),
        account_name=account.account_name,
        broker=account.broker,
        fyers_app_id=account.fyers_app_id,
        api_key=masked_key,
        api_secret=masked_secret,
        fyers_id=account.fyers_id or "",
        has_totp=bool(account.totp_secret_encrypted),
        capital_amount=account.capital_amount,
        is_active=account.is_active,
        auth_status=account.auth_status,
        has_refresh_token=bool(account.refresh_token_encrypted),
        created_at=account.created_at.isoformat() if account.created_at else "",
        updated_at=account.updated_at.isoformat() if account.updated_at else "",
    )


@router.get("", response_model=AccountListResponse)
async def list_accounts(
    active: Optional[bool] = None,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all accounts with masked credentials."""
    query = select(Account)
    if active is not None:
        query = query.where(Account.is_active == active)
    query = query.order_by(Account.created_at)

    result = await db.execute(query)
    accounts = result.scalars().all()

    try:
        cm = _get_credential_manager()
    except Exception:
        cm = None

    return AccountListResponse(
        accounts=[_account_to_response(a, cm) for a in accounts],
        count=len(accounts),
    )


@router.post("", response_model=AccountResponse, status_code=201)
async def create_account(
    payload: AccountCreate,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new broker account. Max 5 accounts allowed."""
    # Check max account limit
    count_result = await db.execute(select(sqlfunc.count(Account.id)))
    current_count = count_result.scalar()
    if current_count >= MAX_ACCOUNTS:
        raise HTTPException(
            status_code=400, detail="Maximum 5 accounts allowed"
        )

    # Check unique account_name
    existing = await db.execute(
        select(Account).where(Account.account_name == payload.account_name)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=409, detail=f"Account name '{payload.account_name}' already exists"
        )

    # Encrypt credentials
    cm = _get_credential_manager()
    encrypted_key = cm.encrypt_credential(payload.api_key)
    encrypted_secret = cm.encrypt_credential(payload.api_secret)

    account = Account(
        account_name=payload.account_name,
        broker=payload.broker,
        fyers_app_id=payload.fyers_app_id,
        api_key_encrypted=encrypted_key,
        api_secret_encrypted=encrypted_secret,
        fyers_id=payload.fyers_id or "",
        totp_secret_encrypted=cm.encrypt_credential(payload.totp_secret) if payload.totp_secret else "",
        pin_encrypted=cm.encrypt_credential(payload.pin) if payload.pin else "",
        capital_amount=payload.capital_amount,
        is_active=False,
        auth_status="disconnected",
    )
    db.add(account)
    await db.commit()
    await db.refresh(account)

    logger.info("Account created: %s (id=%s)", account.account_name, account.id)
    return _account_to_response(account, cm)


@router.get("/{account_id}", response_model=AccountResponse)
async def get_account(
    account_id: str,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a single account by ID with masked credentials."""
    result = await db.execute(select(Account).where(Account.id == account_id))
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    try:
        cm = _get_credential_manager()
    except Exception:
        cm = None

    return _account_to_response(account, cm)


@router.patch("/{account_id}", response_model=AccountResponse)
async def update_account(
    account_id: str,
    payload: AccountUpdate,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update account fields. Re-encrypts credentials if changed."""
    result = await db.execute(select(Account).where(Account.id == account_id))
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    try:
        cm = _get_credential_manager()
    except Exception:
        cm = None

    update_data = payload.model_dump(exclude_unset=True)

    if "account_name" in update_data:
        # Check uniqueness
        existing = await db.execute(
            select(Account).where(
                Account.account_name == update_data["account_name"],
                Account.id != account_id,
            )
        )
        if existing.scalar_one_or_none():
            raise HTTPException(
                status_code=409,
                detail=f"Account name '{update_data['account_name']}' already exists",
            )
        account.account_name = update_data["account_name"]

    if "fyers_app_id" in update_data and update_data["fyers_app_id"] is not None:
        account.fyers_app_id = update_data["fyers_app_id"]

    if "api_key" in update_data and update_data["api_key"] is not None:
        if not cm:
            raise HTTPException(
                status_code=500, detail="Credential encryption unavailable"
            )
        account.api_key_encrypted = cm.encrypt_credential(update_data["api_key"])

    if "api_secret" in update_data and update_data["api_secret"] is not None:
        if not cm:
            raise HTTPException(
                status_code=500, detail="Credential encryption unavailable"
            )
        account.api_secret_encrypted = cm.encrypt_credential(update_data["api_secret"])

    if "fyers_id" in update_data and update_data["fyers_id"] is not None:
        account.fyers_id = update_data["fyers_id"]

    if "totp_secret" in update_data and update_data["totp_secret"] is not None:
        if not cm:
            raise HTTPException(
                status_code=500, detail="Credential encryption unavailable"
            )
        account.totp_secret_encrypted = cm.encrypt_credential(update_data["totp_secret"])

    if "pin" in update_data and update_data["pin"] is not None:
        if not cm:
            raise HTTPException(
                status_code=500, detail="Credential encryption unavailable"
            )
        account.pin_encrypted = cm.encrypt_credential(update_data["pin"])

    if "refresh_token" in update_data and update_data["refresh_token"] is not None:
        if not cm:
            raise HTTPException(
                status_code=500, detail="Credential encryption unavailable"
            )
        account.refresh_token_encrypted = cm.encrypt_credential(update_data["refresh_token"])

    if "capital_amount" in update_data and update_data["capital_amount"] is not None:
        account.capital_amount = update_data["capital_amount"]

    if "is_active" in update_data and update_data["is_active"] is not None:
        account.is_active = update_data["is_active"]

    await db.commit()
    await db.refresh(account)

    logger.info("Account updated: %s (id=%s)", account.account_name, account.id)
    return _account_to_response(account, cm)


@router.delete("/{account_id}", status_code=200)
async def delete_account(
    account_id: str,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Soft-delete an account by setting is_active=FALSE."""
    result = await db.execute(select(Account).where(Account.id == account_id))
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    account.is_active = False
    await db.commit()

    logger.info(
        "Account soft-deleted: %s (id=%s)", account.account_name, account.id
    )
    return {"detail": f"Account '{account.account_name}' deactivated"}


@router.post("/reconnect-all")
async def reconnect_all_accounts(
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Re-run TOTP auto-login for every active account. Returns per-account outcome."""
    from backend.services.account_auth_manager import get_account_auth_manager
    from backend.database import get_async_session as _get_session

    mgr = get_account_auth_manager()
    # Include inactive accounts that have full TOTP credentials AND have never
    # been explicitly blocked (auth_status != 'error'/'blocked').
    # This auto-activates newly-configured accounts on first successful auth,
    # but skips accounts that were deliberately disabled or have bad credentials.
    result = await db.execute(
        select(Account).where(
            (Account.is_active == True)
            | (
                (Account.is_active == False)
                & (Account.fyers_id != "")
                & (Account.totp_secret_encrypted != "")
                & (Account.pin_encrypted != "")
                & (Account.auth_status == "disconnected")  # never tried yet
            )
        )
    )
    candidate_accounts = result.scalars().all()

    outcomes = []
    for acct in candidate_accounts:
        try:
            async with _get_session() as s:
                auth_result = await mgr.authenticate_account(str(acct.id), s)
            # Auto-activate account if it authenticated successfully while inactive
            was_inactive = not acct.is_active
            if auth_result.success and was_inactive:
                acct.is_active = True
                await db.commit()
                logger.info("Auto-activated account %s after successful TOTP auth", acct.account_name)
            outcomes.append({
                "account_id": str(acct.id),
                "account_name": acct.account_name,
                "success": auth_result.success,
                "has_totp": bool(acct.totp_secret_encrypted),
                "auto_activated": auth_result.success and was_inactive,
                "error": auth_result.error_message if not auth_result.success else None,
            })
        except Exception as exc:
            outcomes.append({
                "account_id": str(acct.id),
                "account_name": acct.account_name,
                "success": False,
                "has_totp": bool(acct.totp_secret_encrypted),
                "auto_activated": False,
                "error": str(exc),
            })

    connected = sum(1 for o in outcomes if o["success"])
    logger.info("reconnect-all: %d/%d accounts connected", connected, len(outcomes))
    return {"connected": connected, "total": len(outcomes), "outcomes": outcomes}


@router.post("/{account_id}/trading/kill")
async def kill_account_trading(
    account_id: str,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Stop trading for a specific account (kill switch) and exit all open positions."""
    result = await db.execute(select(Account).where(Account.id == account_id))
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    ks_manager = get_kill_switch_manager()
    ks_result = ks_manager.stop_account(str(account.id))
    await audit_kill_switch_event(ks_result)
    await notify_kill_switch_event(ks_result)

    # Close this account's positions through this account's own client.
    from backend.api.routes.paper_trading import close_live_positions
    from backend.services.account_auth_manager import get_account_auth_manager
    from backend.services.critical_alert import send_critical_alert
    try:
        await close_live_positions("KILL_SWITCH", account_id=str(account.id))
        manager = get_account_auth_manager()._managers.get(str(account.id))
        if manager and getattr(manager, "_fyers_model", None):
            # Sweep anything left at the broker that isn't in our table, once
            # the closes above have had a moment to fill.
            await asyncio.sleep(1)
            from backend.services.orders import store as order_store
            if await order_store.unresolved(account.id):
                # One of those closes may be on its way; a second could open
                # the opposite side. Recovery finishes it.
                await send_critical_alert(
                    f"kill-switch-unresolved:{account_id}",
                    f"KILL SWITCH: account {account_id} has an order in an unknown state, so "
                    f"its positions were not swept. Check FYERS now.")
            else:
                await ks_manager.trigger_emergency_exit(str(account.id), manager)
        else:
            logger.warning("Kill switch: account %s is not connected", account_id)
    except Exception as exc:
        await send_critical_alert(
            f"kill-switch-exit:{account_id}",
            f"KILL SWITCH could not close positions for account {account_id}: {exc}",
        )

    return _ks_result_to_dict(ks_result)


@router.post("/{account_id}/trading/resume")
async def resume_account_trading(
    account_id: str,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Resume trading for a specific account."""
    result = await db.execute(select(Account).where(Account.id == account_id))
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    ks_manager = get_kill_switch_manager()
    ks_result = ks_manager.resume_account(str(account.id))
    await audit_kill_switch_event(ks_result)
    await notify_kill_switch_event(ks_result)
    return _ks_result_to_dict(ks_result)


def _ks_result_to_dict(result) -> dict:
    """Convert KillSwitchResult to API response dict."""
    return {
        "account_id": result.account_id,
        "action": result.action,
        "scope": result.scope,
        "success": result.success,
        "message": result.message,
        "stopped_accounts": list(result.stopped_accounts),
    }


@router.get("/{account_id}/funds")
async def get_account_funds(
    account_id: str,
    username: str = Depends(get_current_user),
):
    """Fetch live balance/funds from FYERS for an account."""
    from backend.services.account_auth_manager import get_account_auth_manager
    mgr = get_account_auth_manager()
    manager = mgr._managers.get(account_id)
    if not manager or not getattr(manager, "_fyers_model", None):
        raise HTTPException(status_code=404, detail="Account not authenticated")
    try:
        result = manager._fyers_model.funds()
        # FYERS returns: {"s": "ok", "code": 200, "fund_limit": [...], "message": ""}
        if result.get("s") == "ok":
            funds = result.get("fund_limit", [])
            # FYERS fund_limit ids (verified against a live response):
            # 1 = Total Balance, 2 = Utilized Amount, 10 = Available Balance.
            # There is no id 11.
            def _amount(fund_id: int) -> float:
                return next(
                    (f["equityAmount"] for f in funds if f.get("id") == fund_id), 0
                )
            available = _amount(10)
            used = _amount(2)
            total = _amount(1)
            return {
                "account_id": account_id,
                "available_balance": available,
                "used_margin": used,
                "total_balance": total,
                "raw": funds,
            }
        else:
            raise HTTPException(
                status_code=502, detail=f"FYERS error: {result.get('message')}"
            )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
