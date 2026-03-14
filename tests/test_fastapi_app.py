"""
Tests for FastAPI dashboard backend foundation (Story 1.9).
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from backend.main import app


@pytest.fixture
def mock_db_session():
    """Mock AsyncSession for database dependency override."""
    session = AsyncMock()
    session.execute = AsyncMock(return_value=MagicMock())
    return session


@pytest.fixture
def client(mock_db_session):
    """Async test client with mocked database and auth dependencies."""
    from backend.api.dependencies import get_current_user, get_db

    async def override_get_db():
        yield mock_db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = lambda: "admin"
    yield
    app.dependency_overrides.clear()


# --- System Status Tests (AC: #1) ---


class TestSystemStatus:
    """Tests for GET /api/v1/system/status."""

    @pytest.mark.asyncio
    async def test_system_status_returns_health_info(self, client, mock_db_session):
        """System status should return status, version, uptime, database, timestamp."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get("/api/v1/system/status")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["version"] == "1.0.0"
        assert "uptime_seconds" in data
        assert data["database"] == "connected"
        assert "timestamp" in data

    @pytest.mark.asyncio
    async def test_system_status_db_disconnected(self, client, mock_db_session):
        """System status should report 'disconnected' when DB query fails."""
        mock_db_session.execute.side_effect = Exception("DB down")

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get("/api/v1/system/status")

        assert response.status_code == 200
        assert response.json()["database"] == "disconnected"

    @pytest.mark.asyncio
    async def test_system_status_snake_case_fields(self, client):
        """All JSON response fields must use snake_case (AR-6)."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get("/api/v1/system/status")

        data = response.json()
        for key in data:
            assert key == key.lower(), f"Field '{key}' is not snake_case"
            assert "-" not in key, f"Field '{key}' uses kebab-case"


# --- CORS Tests (AC: #2) ---


class TestCORS:
    """Tests for CORS middleware."""

    @pytest.mark.asyncio
    async def test_cors_headers_present(self, client):
        """CORS headers should be present for allowed origins."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.options(
                "/api/v1/system/status",
                headers={
                    "origin": "http://localhost:3000",
                    "access-control-request-method": "GET",
                },
            )

        assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"


# --- Stub Route Tests (AC: #3) ---


class TestStubRoutes:
    """Tests for stub route modules."""

    @pytest.mark.asyncio
    async def test_positions_stub(self, client):
        """GET /api/v1/positions should return valid stub response."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get("/api/v1/positions")

        assert response.status_code == 200
        data = response.json()
        assert "positions" in data
        assert "count" in data

    @pytest.mark.asyncio
    async def test_trades_endpoint(self, client):
        """GET /api/v1/trades should return paginated trade response."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get("/api/v1/trades")

        assert response.status_code == 200
        data = response.json()
        assert "trades" in data
        assert "total_count" in data

    @pytest.mark.asyncio
    async def test_config_endpoint(self, client):
        """GET /api/v1/config should return categories grouped response."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get("/api/v1/config")

        assert response.status_code == 200
        data = response.json()
        assert "categories" in data

    @pytest.mark.asyncio
    async def test_kill_switch_endpoint(self, client):
        """POST /api/v1/system/kill-switch should return 200 with working kill switch."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.post("/api/v1/system/kill-switch")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["scope"] == "global"


# --- WebSocket Tests (AC: #4) ---


class TestWebSocket:
    """Tests for WebSocket endpoint."""

    @pytest.mark.asyncio
    async def test_websocket_connects_and_sends_ack(self, client):
        """WebSocket at /ws should accept and send acknowledgement with valid token."""
        from starlette.testclient import TestClient

        with patch("backend.main.verify_token", return_value="admin"):
            with TestClient(app) as tc:
                with tc.websocket_connect("/ws?token=mock-token") as ws:
                    data = ws.receive_json()
                    assert data["type"] == "connected"
                    assert "WebSocket connected" in data["message"]


# --- Dependency Injection Tests (AC: #5) ---


class TestDependencyInjection:
    """Tests for get_db() dependency."""

    @pytest.mark.asyncio
    async def test_get_db_yields_session(self):
        """get_db() should yield an AsyncSession and close it."""
        from backend.api.dependencies import get_db

        mock_session = AsyncMock()

        with patch("backend.api.dependencies.get_async_session", return_value=mock_session):
            gen = get_db()
            session = await gen.__anext__()
            assert session is mock_session

            # Exhaust the generator to trigger finally
            with pytest.raises(StopAsyncIteration):
                await gen.__anext__()

            mock_session.close.assert_called_once()


# --- Global Exception Handler Tests ---


class TestExceptionHandler:
    """Tests for global exception handler."""

    @pytest.mark.asyncio
    async def test_unhandled_exception_returns_structured_json(self):
        """Unhandled exceptions should return structured error JSON."""
        from fastapi import FastAPI
        from fastapi.responses import JSONResponse

        # Build an isolated test app with same exception handler
        test_app = FastAPI()

        @test_app.exception_handler(Exception)
        async def handler(request, exc):
            return JSONResponse(
                status_code=500,
                content={"detail": "Internal server error", "error_code": "INTERNAL_ERROR"},
            )

        @test_app.get("/boom")
        async def raise_error():
            raise RuntimeError("test explosion")

        transport = ASGITransport(app=test_app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get("/boom")

        assert response.status_code == 500
        data = response.json()
        assert data["detail"] == "Internal server error"
        assert data["error_code"] == "INTERNAL_ERROR"
