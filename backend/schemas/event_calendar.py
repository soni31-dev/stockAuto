"""Pydantic request/response schemas for event calendar management."""

from datetime import date, time
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field, field_validator

VALID_EVENT_TYPES = {
    "RBI_POLICY", "FO_EXPIRY", "UNION_BUDGET", "ELECTION_RESULTS",
    "US_FED_DECISION", "EARNINGS_SEASON", "QUARTERLY_RESULTS",
    "CORPORATE_ACTION", "CUSTOM",
}

VALID_RISK_LEVELS = {"HIGH", "MEDIUM", "LOW"}


class EventCreate(BaseModel):
    """Schema for creating a new event."""

    event_type: str = Field(...)
    event_date: date = Field(...)
    event_time: Optional[time] = Field(None)
    symbol: Optional[str] = Field(None, max_length=20)
    risk_level: str = Field(default="MEDIUM")
    confidence_adjustment: int = Field(default=0, ge=-20, le=20)
    position_size_multiplier: Decimal = Field(
        default=Decimal("1.0"), ge=Decimal("0"), le=Decimal("1")
    )
    trading_enabled: bool = Field(default=True)
    notes: Optional[str] = Field(None)
    is_recurring: bool = Field(default=False)
    recurrence_pattern: Optional[str] = Field(None, max_length=50)

    @field_validator("event_type")
    @classmethod
    def validate_event_type(cls, v: str) -> str:
        if v not in VALID_EVENT_TYPES:
            raise ValueError(f"Invalid event_type: {v}")
        return v

    @field_validator("risk_level")
    @classmethod
    def validate_risk_level(cls, v: str) -> str:
        if v not in VALID_RISK_LEVELS:
            raise ValueError(f"Invalid risk_level: {v}")
        return v


class EventUpdate(BaseModel):
    """Schema for updating an existing event."""

    event_type: Optional[str] = None
    event_date: Optional[date] = None
    event_time: Optional[time] = None
    symbol: Optional[str] = Field(None, max_length=20)
    risk_level: Optional[str] = None
    confidence_adjustment: Optional[int] = Field(None, ge=-20, le=20)
    position_size_multiplier: Optional[Decimal] = Field(
        None, ge=Decimal("0"), le=Decimal("1")
    )
    trading_enabled: Optional[bool] = None
    notes: Optional[str] = None
    is_recurring: Optional[bool] = None
    recurrence_pattern: Optional[str] = Field(None, max_length=50)

    @field_validator("event_type")
    @classmethod
    def validate_event_type(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            raise ValueError("event_type cannot be set to null")
        if v not in VALID_EVENT_TYPES:
            raise ValueError(f"Invalid event_type: {v}")
        return v

    @field_validator("event_date")
    @classmethod
    def validate_event_date(cls, v: Optional[date]) -> Optional[date]:
        if v is None:
            raise ValueError("event_date cannot be set to null")
        return v

    @field_validator("risk_level")
    @classmethod
    def validate_risk_level(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            raise ValueError("risk_level cannot be set to null")
        if v not in VALID_RISK_LEVELS:
            raise ValueError(f"Invalid risk_level: {v}")
        return v


class EventResponse(BaseModel):
    """Schema for event API responses."""

    id: str
    event_type: str
    event_date: str
    event_time: Optional[str] = None
    symbol: Optional[str] = None
    risk_level: str
    confidence_adjustment: int
    position_size_multiplier: Decimal
    trading_enabled: bool
    notes: Optional[str] = None
    is_recurring: bool
    recurrence_pattern: Optional[str] = None
    created_at: str
    updated_at: str

    model_config = {"from_attributes": True}


class EventListResponse(BaseModel):
    """Schema for listing events."""

    events: list[EventResponse]
    count: int
