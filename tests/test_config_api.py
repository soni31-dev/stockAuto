"""
Tests for Configuration API — Story 14.3.

Story 14.3: Configuration Panel with 150+ Parameters
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import jwt as pyjwt
import pytest
from httpx import ASGITransport, AsyncClient

from backend.main import app

_TEST_SECRET = "test-jwt-secret-key-at-least-32-chars-long"


@pytest.fixture
def mock_settings():
    mock = MagicMock()
    mock.jwt_secret_key = _TEST_SECRET
    mock.jwt_algorithm = "HS256"
    mock.jwt_expiration_hours = 24
    mock.admin_username = "admin"
    mock.admin_password_hash = "unused"
    return mock


def _make_token(sub="admin", secret=_TEST_SECRET, hours=24):
    payload = {
        "sub": sub,
        "exp": datetime.now(timezone.utc) + timedelta(hours=hours),
        "iat": datetime.now(timezone.utc),
    }
    return pyjwt.encode(payload, secret, algorithm="HS256")


def _make_config_row(
    id=1,
    parameter_name="risk_per_trade_pct",
    parameter_value="1.0",
    data_type="float",
    category="risk_management",
    min_value=Decimal("0.5"),
    max_value=Decimal("2.0"),
    default_value="1.0",
    description="Risk per trade as % of capital",
    is_editable=True,
):
    row = MagicMock()
    row.id = id
    row.parameter_name = parameter_name
    row.parameter_value = parameter_value
    row.data_type = data_type
    row.category = category
    row.min_value = min_value
    row.max_value = max_value
    row.default_value = default_value
    row.description = description
    row.is_editable = is_editable
    row.created_at = datetime(2026, 3, 1, tzinfo=timezone.utc)
    row.updated_at = datetime(2026, 3, 1, tzinfo=timezone.utc)
    return row


def _mock_config_params():
    """Create mock config parameters across categories."""
    return [
        _make_config_row(
            id=1, parameter_name="risk_per_trade_pct", parameter_value="1.0",
            data_type="float", category="risk_management",
            min_value=Decimal("0.5"), max_value=Decimal("2.0"), default_value="1.0",
            description="Risk per trade as % of capital",
        ),
        _make_config_row(
            id=2, parameter_name="max_open_positions", parameter_value="3",
            data_type="int", category="risk_management",
            min_value=Decimal("1"), max_value=Decimal("10"), default_value="3",
            description="Maximum concurrent open positions",
        ),
        _make_config_row(
            id=3, parameter_name="environment", parameter_value="development",
            data_type="string", category="system",
            min_value=None, max_value=None, default_value="development",
            description="Runtime environment", is_editable=False,
        ),
    ]


@pytest.fixture
def config_client(mock_settings):
    """Async test client with mocked settings and DB returning config params."""
    from backend.api.dependencies import get_db

    async def override_get_db():
        session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = _mock_config_params()
        session.execute = AsyncMock(return_value=mock_result)
        yield session

    app.dependency_overrides[get_db] = override_get_db

    with patch("backend.api.auth.get_settings", return_value=mock_settings):
        yield

    app.dependency_overrides.clear()


@pytest.fixture
def config_update_client(mock_settings):
    """Client for testing config updates with mock DB that simulates get and update."""
    from backend.api.dependencies import get_db

    async def override_get_db():
        session = AsyncMock()
        # For scalar_one_or_none (single param lookup)
        param = _make_config_row()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = param
        session.execute = AsyncMock(return_value=mock_result)
        session.commit = AsyncMock()
        yield session

    app.dependency_overrides[get_db] = override_get_db

    with patch("backend.api.auth.get_settings", return_value=mock_settings):
        yield

    app.dependency_overrides.clear()


@pytest.fixture
def config_non_editable_client(mock_settings):
    """Client for testing non-editable config rejection."""
    from backend.api.dependencies import get_db

    async def override_get_db():
        session = AsyncMock()
        param = _make_config_row(
            parameter_name="environment", is_editable=False,
            data_type="string", min_value=None, max_value=None,
        )
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = param
        session.execute = AsyncMock(return_value=mock_result)
        yield session

    app.dependency_overrides[get_db] = override_get_db

    with patch("backend.api.auth.get_settings", return_value=mock_settings):
        yield

    app.dependency_overrides.clear()


@pytest.fixture
def config_reset_client(mock_settings):
    """Client for testing config reset."""
    from backend.api.dependencies import get_db

    async def override_get_db():
        session = AsyncMock()
        params = [
            _make_config_row(id=1, parameter_name="risk_per_trade_pct", parameter_value="1.5"),
            _make_config_row(id=2, parameter_name="max_open_positions", parameter_value="5",
                             data_type="int", min_value=Decimal("1"), max_value=Decimal("10"),
                             default_value="3"),
        ]
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = params
        session.execute = AsyncMock(return_value=mock_result)
        session.commit = AsyncMock()
        yield session

    app.dependency_overrides[get_db] = override_get_db

    with patch("backend.api.auth.get_settings", return_value=mock_settings):
        yield

    app.dependency_overrides.clear()


# --- GET Config Tests ---


class TestGetConfig:
    """Tests for GET /api/v1/config."""

    @pytest.mark.asyncio
    async def test_returns_grouped_parameters(self, config_client):
        """AC #1: Parameters grouped by category."""
        token = _make_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get(
                "/api/v1/config",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert response.status_code == 200
        data = response.json()
        assert "categories" in data
        # Should have risk_management and system categories
        categories = data["categories"]
        assert "risk_management" in categories
        assert "system" in categories

    @pytest.mark.asyncio
    async def test_parameter_fields_present(self, config_client):
        """AC #2: Each parameter shows name, value, type, constraints, description."""
        token = _make_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get(
                "/api/v1/config",
                headers={"Authorization": f"Bearer {token}"},
            )

        data = response.json()
        param = data["categories"]["risk_management"][0]
        assert "parameter_name" in param
        assert "parameter_value" in param
        assert "data_type" in param
        assert "min_value" in param
        assert "max_value" in param
        assert "description" in param
        assert "is_editable" in param
        assert "default_value" in param

    @pytest.mark.asyncio
    async def test_401_without_token(self, config_client):
        """JWT required."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get("/api/v1/config")

        assert response.status_code in (401, 403)


# --- PUT Config Tests ---


class TestUpdateConfig:
    """Tests for PUT /api/v1/config."""

    @pytest.mark.asyncio
    async def test_update_valid_parameter(self, config_update_client):
        """AC #4: Valid changes saved successfully."""
        token = _make_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.put(
                "/api/v1/config",
                json={"parameters": [{"parameter_name": "risk_per_trade_pct", "parameter_value": "1.5"}]},
                headers={"Authorization": f"Bearer {token}"},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["updated_count"] == 1

    @pytest.mark.asyncio
    async def test_rejects_non_editable_parameter(self, config_non_editable_client):
        """AC #6: Non-editable parameters cannot be changed."""
        token = _make_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.put(
                "/api/v1/config",
                json={"parameters": [{"parameter_name": "environment", "parameter_value": "production"}]},
                headers={"Authorization": f"Bearer {token}"},
            )

        assert response.status_code == 400
        assert "not editable" in response.json()["detail"].lower()

    @pytest.mark.asyncio
    async def test_rejects_out_of_range_value(self, config_update_client):
        """AC #3: Validation prevents invalid values."""
        token = _make_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.put(
                "/api/v1/config",
                json={"parameters": [{"parameter_name": "risk_per_trade_pct", "parameter_value": "99.0"}]},
                headers={"Authorization": f"Bearer {token}"},
            )

        assert response.status_code == 400
        assert "range" in response.json()["detail"].lower() or "max" in response.json()["detail"].lower()

    @pytest.mark.asyncio
    async def test_401_without_token_put(self, config_update_client):
        """JWT required for updates."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.put(
                "/api/v1/config",
                json={"parameters": [{"parameter_name": "risk_per_trade_pct", "parameter_value": "1.0"}]},
            )

        assert response.status_code in (401, 403)


# --- POST Config Reset Tests ---


class TestResetConfig:
    """Tests for POST /api/v1/config/reset."""

    @pytest.mark.asyncio
    async def test_reset_category_to_defaults(self, config_reset_client):
        """AC #7: Reset restores default values."""
        token = _make_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.post(
                "/api/v1/config/reset",
                json={"category": "risk_management"},
                headers={"Authorization": f"Bearer {token}"},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["reset_count"] >= 1

    @pytest.mark.asyncio
    async def test_401_without_token_reset(self, config_reset_client):
        """JWT required for reset."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.post(
                "/api/v1/config/reset",
                json={"category": "risk_management"},
            )

        assert response.status_code in (401, 403)
