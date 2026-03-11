"""Pydantic request/response schemas for per-account configuration."""

from typing import Optional

from pydantic import BaseModel, Field


class AccountConfigUpdate(BaseModel):
    """Schema for creating/updating a per-account config override."""

    parameter_name: str = Field(..., min_length=1)
    parameter_value: str = Field(..., min_length=1)


class AccountConfigParameter(BaseModel):
    """Schema for a single parameter in the effective config response."""

    parameter_name: str
    effective_value: str
    source: str  # "account_override" or "system_default"
    data_type: str
    default_value: Optional[str] = None
    min_value: Optional[float] = None
    max_value: Optional[float] = None


class AccountConfigResponse(BaseModel):
    """Schema for GET /api/v1/accounts/{id}/config response."""

    account_id: str
    parameters: list[AccountConfigParameter]


class AccountConfigUpdateResponse(BaseModel):
    """Schema for PATCH /api/v1/accounts/{id}/config response."""

    parameter_name: str
    parameter_value: str
    account_id: str
    source: str = "account_override"
