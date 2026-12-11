"""
Tests for Story 5.1: Event Calendar Database and Management API.

Covers:
- SQLAlchemy EventCalendar ORM model
- Pydantic request/response schemas
- API CRUD endpoints (create, list, list with filters, upcoming, get, update, soft-delete)
- JWT auth requirement
- Schema validation (event_type, risk_level, ranges)
"""

import pytest
from datetime import date, time, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

from pydantic import ValidationError

from backend.models.event_calendar import EventCalendar
from backend.schemas.event_calendar import (
    EventCreate,
    EventListResponse,
    EventResponse,
    EventUpdate,
)


# ============================================================================
# ORM Model Tests
# ============================================================================


class TestEventCalendarModel:
    """Test SQLAlchemy EventCalendar ORM model."""

    def test_model_creation_with_defaults(self):
        """EventCalendar instance has correct default values."""
        event = EventCalendar(
            event_type="RBI_POLICY",
            event_date=date(2026, 4, 1),
        )
        assert event.event_type == "RBI_POLICY"
        assert event.event_date == date(2026, 4, 1)
        assert event.event_time is None
        assert event.symbol is None
        assert event.risk_level == "MEDIUM"
        assert event.confidence_adjustment == 0
        assert event.position_size_multiplier == Decimal("1.0")
        assert event.trading_enabled is True
        assert event.notes is None
        assert event.is_recurring is False
        assert event.recurrence_pattern is None
        assert event.is_deleted is False

    def test_model_creation_with_all_fields(self):
        """EventCalendar instance with all fields explicitly set."""
        event = EventCalendar(
            event_type="US_FED_DECISION",
            event_date=date(2026, 6, 15),
            event_time=time(14, 30),
            symbol="NIFTY50",
            risk_level="HIGH",
            confidence_adjustment=15,
            position_size_multiplier=Decimal("0.50"),
            trading_enabled=False,
            notes="Fed rate decision expected",
            is_recurring=True,
            recurrence_pattern="8_per_year",
            is_deleted=False,
        )
        assert event.event_type == "US_FED_DECISION"
        assert event.event_date == date(2026, 6, 15)
        assert event.event_time == time(14, 30)
        assert event.symbol == "NIFTY50"
        assert event.risk_level == "HIGH"
        assert event.confidence_adjustment == 15
        assert event.position_size_multiplier == Decimal("0.50")
        assert event.trading_enabled is False
        assert event.notes == "Fed rate decision expected"
        assert event.is_recurring is True
        assert event.recurrence_pattern == "8_per_year"

    def test_tablename(self):
        """Model maps to correct table name."""
        assert EventCalendar.__tablename__ == "event_calendar"


# ============================================================================
# Pydantic Schema Tests
# ============================================================================


class TestEventSchemas:
    """Test Pydantic request/response schemas."""

    def test_event_create_minimal(self):
        """EventCreate with only required fields."""
        event = EventCreate(
            event_type="FO_EXPIRY",
            event_date=date(2026, 3, 26),
        )
        assert event.event_type == "FO_EXPIRY"
        assert event.event_date == date(2026, 3, 26)
        assert event.risk_level == "MEDIUM"
        assert event.confidence_adjustment == 0
        assert event.position_size_multiplier == Decimal("1.0")
        assert event.trading_enabled is True

    def test_event_create_all_fields(self):
        """EventCreate with all fields."""
        event = EventCreate(
            event_type="RBI_POLICY",
            event_date=date(2026, 4, 1),
            event_time=time(10, 0),
            symbol="NIFTY50",
            risk_level="HIGH",
            confidence_adjustment=15,
            position_size_multiplier=Decimal("0.5"),
            trading_enabled=False,
            notes="Rate decision",
            is_recurring=True,
            recurrence_pattern="quarterly",
        )
        assert event.event_type == "RBI_POLICY"
        assert event.symbol == "NIFTY50"
        assert event.confidence_adjustment == 15

    def test_event_create_invalid_event_type(self):
        """EventCreate rejects invalid event_type."""
        with pytest.raises(ValidationError, match="Invalid event_type"):
            EventCreate(
                event_type="INVALID_TYPE",
                event_date=date(2026, 4, 1),
            )

    def test_event_create_invalid_risk_level(self):
        """EventCreate rejects invalid risk_level."""
        with pytest.raises(ValidationError, match="Invalid risk_level"):
            EventCreate(
                event_type="FO_EXPIRY",
                event_date=date(2026, 4, 1),
                risk_level="CRITICAL",
            )

    def test_event_create_confidence_adjustment_too_high(self):
        """EventCreate rejects confidence_adjustment > 20."""
        with pytest.raises(ValidationError):
            EventCreate(
                event_type="FO_EXPIRY",
                event_date=date(2026, 4, 1),
                confidence_adjustment=25,
            )

    def test_event_create_confidence_adjustment_too_low(self):
        """EventCreate rejects confidence_adjustment < -20."""
        with pytest.raises(ValidationError):
            EventCreate(
                event_type="FO_EXPIRY",
                event_date=date(2026, 4, 1),
                confidence_adjustment=-25,
            )

    def test_event_create_position_size_multiplier_too_high(self):
        """EventCreate rejects position_size_multiplier > 1."""
        with pytest.raises(ValidationError):
            EventCreate(
                event_type="FO_EXPIRY",
                event_date=date(2026, 4, 1),
                position_size_multiplier=Decimal("1.5"),
            )

    def test_event_create_position_size_multiplier_negative(self):
        """EventCreate rejects negative position_size_multiplier."""
        with pytest.raises(ValidationError):
            EventCreate(
                event_type="FO_EXPIRY",
                event_date=date(2026, 4, 1),
                position_size_multiplier=Decimal("-0.1"),
            )

    def test_event_update_partial(self):
        """EventUpdate accepts partial fields."""
        update = EventUpdate(risk_level="HIGH", confidence_adjustment=10)
        data = update.model_dump(exclude_unset=True)
        assert data == {"risk_level": "HIGH", "confidence_adjustment": 10}
        assert "event_type" not in data

    def test_event_update_invalid_risk_level(self):
        """EventUpdate rejects invalid risk_level."""
        with pytest.raises(ValidationError, match="Invalid risk_level"):
            EventUpdate(risk_level="SUPER_HIGH")

    def test_event_update_invalid_event_type(self):
        """EventUpdate rejects invalid event_type."""
        with pytest.raises(ValidationError, match="Invalid event_type"):
            EventUpdate(event_type="BOGUS")

    def test_event_response_fields(self):
        """EventResponse has expected fields."""
        resp = EventResponse(
            id="abc-123",
            event_type="FO_EXPIRY",
            event_date="2026-03-26",
            event_time=None,
            symbol=None,
            risk_level="MEDIUM",
            confidence_adjustment=0,
            position_size_multiplier=Decimal("1.0"),
            trading_enabled=True,
            notes=None,
            is_recurring=False,
            recurrence_pattern=None,
            created_at="2026-03-10T12:00:00+00:00",
            updated_at="2026-03-10T12:00:00+00:00",
        )
        assert resp.id == "abc-123"
        assert resp.event_type == "FO_EXPIRY"

    def test_event_list_response(self):
        """EventListResponse wraps events and count."""
        resp = EventListResponse(events=[], count=0)
        assert resp.events == []
        assert resp.count == 0

    def test_all_valid_event_types(self):
        """All 9 event types are accepted."""
        valid_types = [
            "RBI_POLICY", "FO_EXPIRY", "UNION_BUDGET", "ELECTION_RESULTS",
            "US_FED_DECISION", "EARNINGS_SEASON", "QUARTERLY_RESULTS",
            "CORPORATE_ACTION", "CUSTOM",
        ]
        for et in valid_types:
            event = EventCreate(event_type=et, event_date=date(2026, 1, 1))
            assert event.event_type == et

    def test_all_valid_risk_levels(self):
        """All 3 risk levels are accepted."""
        for rl in ["HIGH", "MEDIUM", "LOW"]:
            event = EventCreate(
                event_type="CUSTOM",
                event_date=date(2026, 1, 1),
                risk_level=rl,
            )
            assert event.risk_level == rl

    def test_event_update_rejects_null_event_type(self):
        """EventUpdate rejects explicit null for event_type (NOT NULL field)."""
        with pytest.raises(ValidationError, match="event_type cannot be set to null"):
            EventUpdate(event_type=None)

    def test_event_update_rejects_null_event_date(self):
        """EventUpdate rejects explicit null for event_date (NOT NULL field)."""
        with pytest.raises(ValidationError, match="event_date cannot be set to null"):
            EventUpdate(event_date=None)

    def test_event_update_rejects_null_risk_level(self):
        """EventUpdate rejects explicit null for risk_level (NOT NULL field)."""
        with pytest.raises(ValidationError, match="risk_level cannot be set to null"):
            EventUpdate(risk_level=None)

    def test_confidence_adjustment_boundary_values(self):
        """Boundary values -20 and +20 are accepted."""
        e1 = EventCreate(
            event_type="CUSTOM", event_date=date(2026, 1, 1),
            confidence_adjustment=-20,
        )
        assert e1.confidence_adjustment == -20
        e2 = EventCreate(
            event_type="CUSTOM", event_date=date(2026, 1, 1),
            confidence_adjustment=20,
        )
        assert e2.confidence_adjustment == 20


# ============================================================================
# API Endpoint Tests
# ============================================================================


class TestEventEndpoints:
    """Test Event Calendar CRUD API endpoints using dependency overrides."""

    def setup_method(self):
        """Set up test client with mocked dependencies."""
        from backend.main import app
        from backend.api.dependencies import get_current_user, get_db

        self.mock_db = AsyncMock()
        self.mock_db.add = MagicMock()

        async def override_get_db():
            yield self.mock_db

        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_current_user] = lambda: "admin"

        from fastapi.testclient import TestClient

        self.client = TestClient(app)
        self.app = app

    def teardown_method(self):
        """Clean up dependency overrides."""
        self.app.dependency_overrides.clear()

    def _mock_event(self, **overrides):
        """Create a mock EventCalendar with all required attributes."""
        from datetime import datetime, timezone

        defaults = dict(
            id="test-uuid-123",
            event_type="FO_EXPIRY",
            event_date=date(2026, 3, 26),
            event_time=None,
            symbol=None,
            risk_level="MEDIUM",
            confidence_adjustment=0,
            position_size_multiplier=Decimal("1.0"),
            trading_enabled=True,
            notes=None,
            is_recurring=False,
            recurrence_pattern=None,
            is_deleted=False,
            created_at=datetime(2026, 3, 10, tzinfo=timezone.utc),
            updated_at=datetime(2026, 3, 10, tzinfo=timezone.utc),
        )
        defaults.update(overrides)
        mock = MagicMock()
        for k, v in defaults.items():
            setattr(mock, k, v)
        return mock

    def test_create_event_success(self):
        """POST /api/v1/events creates event and returns 201."""
        self.mock_db.commit = AsyncMock()

        async def set_db_fields(obj):
            from datetime import datetime, timezone
            obj.id = obj.id or "new-uuid"
            obj.created_at = obj.created_at or datetime(2026, 3, 10, tzinfo=timezone.utc)
            obj.updated_at = obj.updated_at or datetime(2026, 3, 10, tzinfo=timezone.utc)

        self.mock_db.refresh = AsyncMock(side_effect=set_db_fields)

        response = self.client.post(
            "/api/v1/events",
            json={
                "event_type": "RBI_POLICY",
                "event_date": "2026-04-01",
                "risk_level": "HIGH",
                "confidence_adjustment": 15,
                "position_size_multiplier": "0.50",
            },
        )
        assert response.status_code == 201
        data = response.json()
        assert data["event_type"] == "RBI_POLICY"
        assert data["risk_level"] == "HIGH"
        assert data["confidence_adjustment"] == 15

    def test_create_event_invalid_type(self):
        """POST /api/v1/events rejects invalid event_type with 422."""
        response = self.client.post(
            "/api/v1/events",
            json={
                "event_type": "INVALID",
                "event_date": "2026-04-01",
            },
        )
        assert response.status_code == 422

    def test_list_events_empty(self):
        """GET /api/v1/events returns empty list when no events."""
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.get("/api/v1/events")
        assert response.status_code == 200
        data = response.json()
        assert data["events"] == []
        assert data["count"] == 0

    def test_list_events_returns_data(self):
        """GET /api/v1/events returns events ordered by date."""
        event = self._mock_event()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [event]
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.get("/api/v1/events")
        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 1
        assert data["events"][0]["event_type"] == "FO_EXPIRY"

    def test_list_events_with_type_filter(self):
        """GET /api/v1/events?event_type=RBI_POLICY filters by type."""
        event = self._mock_event(event_type="RBI_POLICY")
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [event]
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.get("/api/v1/events?event_type=RBI_POLICY")
        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 1
        assert data["events"][0]["event_type"] == "RBI_POLICY"

    def test_list_events_with_symbol_filter(self):
        """GET /api/v1/events?symbol=NIFTY50 filters by symbol."""
        event = self._mock_event(symbol="NIFTY50")
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [event]
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.get("/api/v1/events?symbol=NIFTY50")
        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 1

    def test_list_events_with_date_range(self):
        """GET /api/v1/events?start_date=...&end_date=... filters by date range."""
        event = self._mock_event()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [event]
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.get(
            "/api/v1/events?start_date=2026-03-01&end_date=2026-03-31"
        )
        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 1

    def test_upcoming_events(self):
        """GET /api/v1/events/upcoming returns upcoming events."""
        event = self._mock_event()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [event]
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.get("/api/v1/events/upcoming")
        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 1

    def test_upcoming_events_custom_days(self):
        """GET /api/v1/events/upcoming?days=7 limits to 7 days."""
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.get("/api/v1/events/upcoming?days=7")
        assert response.status_code == 200

    def test_upcoming_events_rejects_negative_days(self):
        """GET /api/v1/events/upcoming?days=-1 returns 422."""
        response = self.client.get("/api/v1/events/upcoming?days=-1")
        assert response.status_code == 422

    def test_upcoming_events_rejects_zero_days(self):
        """GET /api/v1/events/upcoming?days=0 returns 422."""
        response = self.client.get("/api/v1/events/upcoming?days=0")
        assert response.status_code == 422

    def test_get_event_by_id(self):
        """GET /api/v1/events/{id} returns a single event."""
        event = self._mock_event()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = event
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.get("/api/v1/events/test-uuid-123")
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == "test-uuid-123"
        assert data["event_type"] == "FO_EXPIRY"

    def test_get_event_not_found(self):
        """GET /api/v1/events/{id} returns 404 for non-existent event."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.get("/api/v1/events/nonexistent-uuid")
        assert response.status_code == 404

    def test_update_event_success(self):
        """PATCH /api/v1/events/{id} updates event fields."""
        event = self._mock_event()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = event
        self.mock_db.execute = AsyncMock(return_value=mock_result)
        self.mock_db.commit = AsyncMock()
        self.mock_db.refresh = AsyncMock()

        response = self.client.patch(
            "/api/v1/events/test-uuid-123",
            json={"risk_level": "HIGH", "confidence_adjustment": 15},
        )
        assert response.status_code == 200
        assert event.risk_level == "HIGH"
        assert event.confidence_adjustment == 15

    def test_update_event_not_found(self):
        """PATCH /api/v1/events/{id} returns 404 for non-existent event."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.patch(
            "/api/v1/events/nonexistent-uuid",
            json={"risk_level": "HIGH"},
        )
        assert response.status_code == 404

    def test_soft_delete_event(self):
        """DELETE /api/v1/events/{id} sets is_deleted=True (soft-delete)."""
        event = self._mock_event()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = event
        self.mock_db.execute = AsyncMock(return_value=mock_result)
        self.mock_db.commit = AsyncMock()

        response = self.client.delete("/api/v1/events/test-uuid-123")
        assert response.status_code == 200
        assert event.is_deleted is True

    def test_delete_event_not_found(self):
        """DELETE /api/v1/events/{id} returns 404 for non-existent event."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.delete("/api/v1/events/nonexistent-uuid")
        assert response.status_code == 404


class TestEventEndpointsAuth:
    """Test that event endpoints require JWT authentication."""

    def setup_method(self):
        """Set up test client WITHOUT auth overrides."""
        from backend.main import app
        from fastapi.testclient import TestClient

        app.dependency_overrides.clear()
        self.client = TestClient(app)
        self.app = app

    def teardown_method(self):
        self.app.dependency_overrides.clear()

    def test_list_events_requires_auth(self):
        """GET /api/v1/events without auth returns 403."""
        response = self.client.get("/api/v1/events")
        assert response.status_code in (401, 403)

    def test_create_event_requires_auth(self):
        """POST /api/v1/events without auth returns 403."""
        response = self.client.post(
            "/api/v1/events",
            json={"event_type": "FO_EXPIRY", "event_date": "2026-04-01"},
        )
        assert response.status_code in (401, 403)

    def test_get_event_requires_auth(self):
        """GET /api/v1/events/{id} without auth returns 403."""
        response = self.client.get("/api/v1/events/some-uuid")
        assert response.status_code in (401, 403)

    def test_update_event_requires_auth(self):
        """PATCH /api/v1/events/{id} without auth returns 403."""
        response = self.client.patch(
            "/api/v1/events/some-uuid",
            json={"risk_level": "HIGH"},
        )
        assert response.status_code in (401, 403)

    def test_delete_event_requires_auth(self):
        """DELETE /api/v1/events/{id} without auth returns 403."""
        response = self.client.delete("/api/v1/events/some-uuid")
        assert response.status_code in (401, 403)

    def test_upcoming_events_requires_auth(self):
        """GET /api/v1/events/upcoming without auth returns 403."""
        response = self.client.get("/api/v1/events/upcoming")
        assert response.status_code in (401, 403)
