"""Pydantic request/response schemas for account management."""

from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class AccountCreate(BaseModel):
    """Schema for creating a new broker account."""

    account_name: str = Field(..., min_length=1, max_length=100)
    broker: str = Field(default="fyers")
    fyers_app_id: str = Field(..., min_length=1)
    api_key: str = Field(..., min_length=1)
    api_secret: str = Field(..., min_length=1)
    fyers_id: str = Field(default="", description="FYERS Client ID for auto-login")
    totp_secret: str = Field(default="", description="TOTP secret for auto-login")
    pin: str = Field(default="", description="4-digit FYERS PIN for auto-login")
    capital_amount: Decimal = Field(..., gt=0)

    @field_validator("broker")
    @classmethod
    def broker_must_be_fyers(cls, v: str) -> str:
        if v.lower() != "fyers":
            raise ValueError("Only 'fyers' broker is supported")
        return v.lower()


class AccountUpdate(BaseModel):
    """Schema for updating an existing broker account."""

    account_name: Optional[str] = Field(None, min_length=1, max_length=100)
    fyers_app_id: Optional[str] = None
    api_key: Optional[str] = Field(None, min_length=1)
    api_secret: Optional[str] = Field(None, min_length=1)
    fyers_id: Optional[str] = None
    totp_secret: Optional[str] = None
    pin: Optional[str] = None
    refresh_token: Optional[str] = Field(None, min_length=1)
    capital_amount: Optional[Decimal] = Field(None, gt=0)
    is_active: Optional[bool] = None


class AccountResponse(BaseModel):
    """Schema for account API responses — credentials always masked."""

    id: str
    account_name: str
    broker: str
    fyers_app_id: str
    api_key: str
    api_secret: str
    capital_amount: Decimal
    is_active: bool
    auth_status: str
    fyers_id: str
    has_totp: bool
    has_refresh_token: bool
    created_at: str
    updated_at: str

    model_config = {"from_attributes": True}


class AccountListResponse(BaseModel):
    """Schema for listing accounts."""

    accounts: list[AccountResponse]
    count: int
