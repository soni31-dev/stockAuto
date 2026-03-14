"""Per-account configuration API endpoints.

GET /api/v1/accounts/{id}/config — effective config (merged account + system defaults)
PATCH /api/v1/accounts/{id}/config — create/update per-account config override
"""

import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.dependencies import get_current_user, get_db
from backend.models.account import Account
from backend.models.account_config import AccountConfig
from backend.schemas.account_config import (
    AccountConfigResponse,
    AccountConfigUpdate,
    AccountConfigUpdateResponse,
)
from backend.services.config_resolver import ConfigResolver, PER_ACCOUNT_PARAMETERS

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/accounts", tags=["account-config"])

_resolver = ConfigResolver()


@router.get("/{account_id}/config", response_model=AccountConfigResponse)
async def get_account_config(
    account_id: str,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return effective configuration for an account (overrides + system defaults)."""
    # Verify account exists
    result = await db.execute(select(Account).where(Account.id == account_id))
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    parameters = await _resolver.get_all_effective_config(account_id, db)

    return AccountConfigResponse(
        account_id=account_id,
        parameters=parameters,
    )


@router.patch("/{account_id}/config", response_model=AccountConfigUpdateResponse)
async def update_account_config(
    account_id: str,
    payload: AccountConfigUpdate,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create or update a per-account config override."""
    # Verify account exists
    result = await db.execute(select(Account).where(Account.id == account_id))
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    # Verify parameter is per-account
    if payload.parameter_name not in PER_ACCOUNT_PARAMETERS:
        raise HTTPException(
            status_code=400,
            detail=f"'{payload.parameter_name}' is not a per-account parameter. "
            f"Only these parameters can be overridden per-account: {PER_ACCOUNT_PARAMETERS}",
        )

    # Get system_config metadata for validation
    stmt = text(
        "SELECT data_type, min_value, max_value FROM system_config "
        "WHERE parameter_name = :name"
    )
    result = await db.execute(stmt, {"name": payload.parameter_name})
    sys_meta = result.one_or_none()

    if sys_meta is None:
        raise HTTPException(
            status_code=400,
            detail=f"Parameter '{payload.parameter_name}' not found in system_config",
        )

    data_type = sys_meta.data_type
    min_value = sys_meta.min_value
    max_value = sys_meta.max_value

    # Validate value type
    try:
        if data_type == "int":
            numeric_val = int(payload.parameter_value)
        elif data_type == "float":
            numeric_val = float(payload.parameter_value)
        elif data_type == "bool":
            if payload.parameter_value.lower() not in ("true", "false", "1", "0"):
                raise ValueError("Must be true/false")
            numeric_val = None
        else:
            numeric_val = None
    except (ValueError, TypeError) as e:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid value for type '{data_type}': {payload.parameter_value}",
        )

    # Validate range
    if numeric_val is not None:
        if min_value is not None and numeric_val < float(min_value):
            raise HTTPException(
                status_code=400,
                detail=f"Value {numeric_val} below minimum {min_value}",
            )
        if max_value is not None and numeric_val > float(max_value):
            raise HTTPException(
                status_code=400,
                detail=f"Value {numeric_val} above maximum {max_value}",
            )

    # Upsert: check if override exists
    stmt = select(AccountConfig).where(
        AccountConfig.account_id == account_id,
        AccountConfig.parameter_name == payload.parameter_name,
    )
    result = await db.execute(stmt)
    existing = result.scalar_one_or_none()

    if existing:
        existing.parameter_value = payload.parameter_value
        existing.data_type = data_type
    else:
        new_config = AccountConfig(
            account_id=account_id,
            parameter_name=payload.parameter_name,
            parameter_value=payload.parameter_value,
            data_type=data_type,
        )
        db.add(new_config)

    await db.commit()

    logger.info(
        "Account config updated: account=%s, param=%s, value=%s",
        account_id, payload.parameter_name, payload.parameter_value,
    )

    return AccountConfigUpdateResponse(
        parameter_name=payload.parameter_name,
        parameter_value=payload.parameter_value,
        account_id=account_id,
    )
