"""Configuration CRUD endpoints — Story 14.3."""

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.dependencies import get_current_user, get_db
from backend.models.audit_log import AuditLog
from backend.models.system_config import SystemConfig

logger = logging.getLogger(__name__)

router = APIRouter(tags=["config"])


# --- Pydantic Schemas ---


class ConfigParameterResponse(BaseModel):
    parameter_name: str
    parameter_value: str
    data_type: str
    category: str
    min_value: float | None = None
    max_value: float | None = None
    default_value: str
    description: str | None = None
    is_editable: bool

    model_config = {"from_attributes": True}


class ConfigUpdateItem(BaseModel):
    parameter_name: str
    parameter_value: str


class ConfigUpdateRequest(BaseModel):
    parameters: list[ConfigUpdateItem]


class ConfigUpdateResponse(BaseModel):
    updated_count: int
    updated_parameters: list[str]


class ConfigResetRequest(BaseModel):
    category: str


class ConfigResetResponse(BaseModel):
    reset_count: int
    category: str


# --- Helpers ---


def _param_to_dict(p: SystemConfig) -> dict:
    return {
        "parameter_name": p.parameter_name,
        "parameter_value": p.parameter_value,
        "data_type": p.data_type,
        "category": p.category,
        "min_value": float(p.min_value) if p.min_value is not None else None,
        "max_value": float(p.max_value) if p.max_value is not None else None,
        "default_value": p.default_value,
        "description": p.description,
        "is_editable": p.is_editable,
    }


def _validate_value(param: SystemConfig, new_value: str) -> str | None:
    """Validate a parameter value. Returns error message or None if valid."""
    if param.data_type == "int":
        try:
            val = int(new_value)
        except (ValueError, TypeError):
            return f"'{param.parameter_name}' requires an integer value"
        if param.min_value is not None and val < float(param.min_value):
            return f"'{param.parameter_name}' value {val} below min range {param.min_value}"
        if param.max_value is not None and val > float(param.max_value):
            return f"'{param.parameter_name}' value {val} above max range {param.max_value}"
    elif param.data_type == "float":
        try:
            val = float(new_value)
        except (ValueError, TypeError):
            return f"'{param.parameter_name}' requires a numeric value"
        if param.min_value is not None and val < float(param.min_value):
            return f"'{param.parameter_name}' value {val} below min range {param.min_value}"
        if param.max_value is not None and val > float(param.max_value):
            return f"'{param.parameter_name}' value {val} above max range {param.max_value}"
    elif param.data_type == "bool":
        if new_value.lower() not in ("true", "false", "1", "0"):
            return f"'{param.parameter_name}' requires a boolean value (true/false)"
    return None


# --- Endpoints ---


@router.get("/config")
async def get_config(
    category: str | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    """Return all configuration parameters grouped by category."""
    query = select(SystemConfig).order_by(SystemConfig.category, SystemConfig.parameter_name)
    if category:
        query = query.where(SystemConfig.category == category)

    result = await db.execute(query)
    params = result.scalars().all()

    grouped: dict[str, list[dict]] = {}
    for p in params:
        grouped.setdefault(p.category, []).append(_param_to_dict(p))

    return {"categories": grouped}


@router.put("/config", response_model=ConfigUpdateResponse)
async def update_config(
    body: ConfigUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    """Batch update configuration parameters with validation."""
    updated = []

    for item in body.parameters:
        result = await db.execute(
            select(SystemConfig).where(SystemConfig.parameter_name == item.parameter_name)
        )
        param = result.scalar_one_or_none()

        if not param:
            raise HTTPException(status_code=404, detail=f"Parameter '{item.parameter_name}' not found")

        if not param.is_editable:
            raise HTTPException(status_code=400, detail=f"Parameter '{item.parameter_name}' is not editable")

        error = _validate_value(param, item.parameter_value)
        if error:
            raise HTTPException(status_code=400, detail=error)

        # The live switch has its own admin-only, confirmed, audited route.
        if item.parameter_name == "live_trading_enabled" and (
            item.parameter_value.strip().lower() in ("true", "1", "yes")
        ):
            raise HTTPException(
                status_code=403,
                detail="Enable live trading via /paper-trading/toggle-live",
            )

        old_value = param.parameter_value
        param.parameter_value = item.parameter_value
        updated.append(item.parameter_name)

        # Audit log
        db.add(AuditLog(
            event_type="CONFIG_CHANGE",
            event_description=f"Config updated: {item.parameter_name} from '{old_value}' to '{item.parameter_value}'",
            decision_reasoning=f"Changed by {current_user}",
        ))

    await db.commit()
    return ConfigUpdateResponse(updated_count=len(updated), updated_parameters=updated)


@router.post("/config/reset", response_model=ConfigResetResponse)
async def reset_config(
    body: ConfigResetRequest,
    db: AsyncSession = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    """Reset all parameters in a category to their default values."""
    result = await db.execute(
        select(SystemConfig).where(
            SystemConfig.category == body.category,
            SystemConfig.is_editable == True,  # noqa: E712
        )
    )
    params = result.scalars().all()

    reset_count = 0
    for param in params:
        if param.parameter_value != param.default_value:
            old_value = param.parameter_value
            param.parameter_value = param.default_value
            reset_count += 1

            db.add(AuditLog(
                event_type="CONFIG_RESET",
                event_description=f"Config reset: {param.parameter_name} from '{old_value}' to default '{param.default_value}'",
                decision_reasoning=f"Category '{body.category}' reset by {current_user}",
            ))

    await db.commit()
    return ConfigResetResponse(reset_count=reset_count, category=body.category)
