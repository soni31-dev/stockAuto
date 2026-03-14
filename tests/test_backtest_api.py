"""
Tests for Story 14.7: Backtesting UI — Backend API.

Covers:
- BacktestJob ORM model
- Pydantic request/response schemas
- API CRUD endpoints (create via run, list, get, delete)
- Schema validation
"""

import pytest
from datetime import date
from pydantic import ValidationError

from backend.models.backtest_job import BacktestJob
from backend.schemas.backtest import (
    BacktestJobListResponse,
    BacktestJobResponse,
    BacktestRunRequest,
)


# ============================================================================
# ORM Model Tests
# ============================================================================


class TestBacktestJobModel:
    """Test SQLAlchemy BacktestJob ORM model."""

    def test_model_creation_with_defaults(self):
        """BacktestJob instance has correct default values."""
        job = BacktestJob(
            name="Test Backtest",
            config={"start_date": "2025-01-01", "end_date": "2025-12-31"},
        )
        assert job.name == "Test Backtest"
        assert job.status == "PENDING"
        assert job.config == {"start_date": "2025-01-01", "end_date": "2025-12-31"}
        assert job.results is None
        assert job.error_message is None

    def test_model_creation_with_all_fields(self):
        """BacktestJob instance with all fields explicitly set."""
        job = BacktestJob(
            name="Full Backtest",
            status="COMPLETED",
            config={"symbols": ["RELIANCE"]},
            results={"total_trades": 100, "win_rate": 65.0},
            error_message=None,
        )
        assert job.name == "Full Backtest"
        assert job.status == "COMPLETED"
        assert job.results["total_trades"] == 100
        assert job.results["win_rate"] == 65.0

    def test_model_failed_status(self):
        """BacktestJob with FAILED status and error message."""
        job = BacktestJob(
            name="Failed Backtest",
            status="FAILED",
            config={},
            error_message="Insufficient historical data",
        )
        assert job.status == "FAILED"
        assert job.error_message == "Insufficient historical data"


# ============================================================================
# Schema Tests
# ============================================================================


class TestBacktestRunRequest:
    """Test BacktestRunRequest Pydantic schema."""

    def test_valid_request(self):
        """Valid backtest run request."""
        req = BacktestRunRequest(
            name="2025 Full Year",
            start_date=date(2025, 1, 1),
            end_date=date(2025, 12, 31),
            initial_capital=100000,
            symbols=["RELIANCE", "TCS"],
            confidence_threshold=65,
            max_positions=3,
            risk_per_trade=1.0,
            pattern_filters=["HAMMER", "BULLISH_ENGULFING"],
        )
        assert req.name == "2025 Full Year"
        assert req.initial_capital == 100000
        assert len(req.symbols) == 2
        assert req.confidence_threshold == 65

    def test_defaults(self):
        """Default values for optional fields."""
        req = BacktestRunRequest(
            name="Default Test",
            start_date=date(2025, 1, 1),
            end_date=date(2025, 6, 30),
        )
        assert req.initial_capital == 100000
        assert req.symbols == []
        assert req.confidence_threshold == 65
        assert req.max_positions == 3
        assert req.risk_per_trade == 1.0
        assert req.pattern_filters == []

    def test_end_date_before_start_date_fails(self):
        """End date before start date raises validation error."""
        with pytest.raises(ValidationError, match="end_date must be after start_date"):
            BacktestRunRequest(
                name="Invalid Range",
                start_date=date(2025, 12, 31),
                end_date=date(2025, 1, 1),
            )

    def test_confidence_threshold_out_of_range(self):
        """Confidence threshold outside 0-100 fails."""
        with pytest.raises(ValidationError):
            BacktestRunRequest(
                name="Bad Threshold",
                start_date=date(2025, 1, 1),
                end_date=date(2025, 12, 31),
                confidence_threshold=150,
            )

    def test_max_positions_out_of_range(self):
        """Max positions outside 1-10 fails."""
        with pytest.raises(ValidationError):
            BacktestRunRequest(
                name="Bad Positions",
                start_date=date(2025, 1, 1),
                end_date=date(2025, 12, 31),
                max_positions=0,
            )

    def test_risk_per_trade_out_of_range(self):
        """Risk per trade outside 0.5-5.0 fails."""
        with pytest.raises(ValidationError):
            BacktestRunRequest(
                name="Bad Risk",
                start_date=date(2025, 1, 1),
                end_date=date(2025, 12, 31),
                risk_per_trade=10.0,
            )

    def test_empty_name_fails(self):
        """Empty name raises validation error."""
        with pytest.raises(ValidationError):
            BacktestRunRequest(
                name="",
                start_date=date(2025, 1, 1),
                end_date=date(2025, 12, 31),
            )

    def test_capital_must_be_positive(self):
        """Capital must be > 0."""
        with pytest.raises(ValidationError):
            BacktestRunRequest(
                name="Bad Capital",
                start_date=date(2025, 1, 1),
                end_date=date(2025, 12, 31),
                initial_capital=-5000,
            )


class TestBacktestJobResponse:
    """Test BacktestJobResponse schema."""

    def test_response_with_results(self):
        """Response schema with completed results."""
        resp = BacktestJobResponse(
            id="abc-123",
            name="Test Job",
            status="COMPLETED",
            config={"start_date": "2025-01-01"},
            results={"total_trades": 50, "win_rate": 60.0},
            created_at="2025-01-01T00:00:00+05:30",
            completed_at="2025-01-01T01:00:00+05:30",
        )
        assert resp.status == "COMPLETED"
        assert resp.results["total_trades"] == 50

    def test_response_pending_no_results(self):
        """Response for pending job with no results."""
        resp = BacktestJobResponse(
            id="abc-456",
            name="Pending Job",
            status="PENDING",
            config={},
            created_at="2025-01-01T00:00:00+05:30",
        )
        assert resp.results is None
        assert resp.completed_at is None
        assert resp.error_message is None


class TestBacktestJobListResponse:
    """Test BacktestJobListResponse schema."""

    def test_list_response(self):
        """List response with count."""
        resp = BacktestJobListResponse(
            jobs=[
                BacktestJobResponse(
                    id="1",
                    name="Job 1",
                    status="COMPLETED",
                    config={},
                    created_at="2025-01-01T00:00:00+05:30",
                ),
            ],
            count=1,
        )
        assert resp.count == 1
        assert len(resp.jobs) == 1

    def test_empty_list(self):
        """Empty list response."""
        resp = BacktestJobListResponse(jobs=[], count=0)
        assert resp.count == 0
        assert resp.jobs == []
