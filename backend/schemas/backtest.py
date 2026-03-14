"""Pydantic request/response schemas for backtesting job management."""

from datetime import date
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator


VALID_STATUSES = {"PENDING", "RUNNING", "COMPLETED", "FAILED"}


class BacktestRunRequest(BaseModel):
    """Schema for creating a new backtest job."""

    name: str = Field(..., min_length=1, max_length=200)
    start_date: date = Field(...)
    end_date: date = Field(...)
    initial_capital: float = Field(default=100000, gt=0)
    symbols: list[str] = Field(default_factory=list)
    confidence_threshold: int = Field(default=65, ge=0, le=100)
    max_positions: int = Field(default=3, ge=1, le=10)
    risk_per_trade: float = Field(default=1.0, ge=0.5, le=5.0)
    pattern_filters: list[str] = Field(default_factory=list)

    @field_validator("end_date")
    @classmethod
    def validate_end_date(cls, v: date, info) -> date:
        start = info.data.get("start_date")
        if start and v < start:
            raise ValueError("end_date must be after start_date")
        return v


class BacktestJobResponse(BaseModel):
    """Schema for backtest job API responses."""

    id: str
    name: str
    status: str
    config: dict[str, Any]
    results: Optional[dict[str, Any]] = None
    error_message: Optional[str] = None
    created_at: str
    completed_at: Optional[str] = None

    model_config = {"from_attributes": True}


class BacktestJobListResponse(BaseModel):
    """Schema for listing backtest jobs."""

    jobs: list[BacktestJobResponse]
    count: int
