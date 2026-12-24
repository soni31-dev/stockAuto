"""Pydantic request/response schemas for backtesting job management."""

from datetime import date
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator


VALID_STATUSES = {"PENDING", "RUNNING", "COMPLETED", "FAILED"}


class BacktestRunRequest(BaseModel):
    """Schema for creating a new backtest job.

    Capital, sizing, limits and confidence are not asked for: a backtest uses the
    account's saved Paper profile, as paper trading does.
    """

    name: str = Field(..., min_length=1, max_length=200)
    start_date: date = Field(...)
    end_date: date = Field(...)
    symbols: list[str] = Field(default_factory=list)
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
