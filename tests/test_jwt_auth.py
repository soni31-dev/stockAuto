"""
Tests for JWT authentication (Story 1.10).
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import jwt as pyjwt
import pytest
from httpx import ASGITransport, AsyncClient
from passlib.context import CryptContext

from backend.main import app

# Generate a test bcrypt hash for "testpass123"
_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
_TEST_PASSWORD = "testpass123"
_TEST_PASSWORD_HASH = _pwd_context.hash(_TEST_PASSWORD)
_TEST_SECRET = "test-jwt-secret-key-at-least-32-chars-long"


@pytest.fixture
def mock_settings():
    """Override get_settings for auth tests."""
    mock = MagicMock()
    mock.jwt_secret_key = _TEST_SECRET
    mock.jwt_algorithm = "HS256"
    mock.jwt_expiration_hours = 24
    mock.admin_username = "admin"
    mock.admin_password_hash = _TEST_PASSWORD_HASH
    return mock


@pytest.fixture
def auth_client(mock_settings):
    """Async test client with mocked settings and DB."""
    from backend.api.dependencies import get_db

    async def override_get_db():
        session = AsyncMock()
        session.execute = AsyncMock(return_value=MagicMock())
        yield session

    app.dependency_overrides[get_db] = override_get_db

    with patch("backend.api.routes.auth.get_settings", return_value=mock_settings), \
         patch("backend.api.auth.get_settings", return_value=mock_settings):
        yield

    app.dependency_overrides.clear()


def _make_token(sub="admin", secret=_TEST_SECRET, hours=24):
    """Helper to create a JWT token for testing."""
    payload = {
        "sub": sub,
        "exp": datetime.now(timezone.utc) + timedelta(hours=hours),
        "iat": datetime.now(timezone.utc),
    }
    return pyjwt.encode(payload, secret, algorithm="HS256")


def _make_expired_token(sub="admin", secret=_TEST_SECRET):
    """Helper to create an expired JWT token."""
    payload = {
        "sub": sub,
        "exp": datetime.now(timezone.utc) - timedelta(hours=1),
        "iat": datetime.now(timezone.utc) - timedelta(hours=25),
    }
    return pyjwt.encode(payload, secret, algorithm="HS256")


# --- Login Endpoint Tests (AC: #2, #5) ---


class TestLoginEndpoint:
    """Tests for POST /api/v1/auth/token."""

    @pytest.mark.asyncio
    async def test_login_valid_credentials(self, auth_client):
        """Login with correct credentials should return access token."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.post(
                "/api/v1/auth/token",
                json={"username": "admin", "password": _TEST_PASSWORD},
            )

        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"
        assert data["expires_in"] == 86400

    @pytest.mark.asyncio
    async def test_login_wrong_password(self, auth_client):
        """Login with wrong password should return 401."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.post(
                "/api/v1/auth/token",
                json={"username": "admin", "password": "wrongpass"},
            )

        assert response.status_code == 401
        assert "Invalid credentials" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_login_wrong_username(self, auth_client):
        """Login with wrong username should return 401."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.post(
                "/api/v1/auth/token",
                json={"username": "hacker", "password": _TEST_PASSWORD},
            )

        assert response.status_code == 401
        assert "Invalid credentials" in response.json()["detail"]


# --- Protected Endpoint Tests (AC: #1) ---


class TestProtectedEndpoints:
    """Tests for JWT-protected routes."""

    @pytest.mark.asyncio
    async def test_no_token_returns_401(self, auth_client):
        """Request without Authorization header should return 401/403."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get("/api/v1/system/status")

        assert response.status_code in (401, 403)

    @pytest.mark.asyncio
    async def test_valid_token_returns_200(self, auth_client):
        """Request with valid token should succeed."""
        token = _make_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get(
                "/api/v1/system/status",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_expired_token_returns_401(self, auth_client):
        """Request with expired token should return 401."""
        token = _make_expired_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get(
                "/api/v1/system/status",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert response.status_code == 401
        assert "expired" in response.json()["detail"].lower()

    @pytest.mark.asyncio
    async def test_malformed_token_returns_401(self, auth_client):
        """Request with malformed token should return 401."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get(
                "/api/v1/system/status",
                headers={"Authorization": "Bearer not-a-valid-jwt"},
            )

        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_all_stub_routes_require_auth(self, auth_client):
        """All stub routes should return 401/403 without token."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            for path in ["/api/v1/positions", "/api/v1/trades", "/api/v1/config"]:
                response = await ac.get(path)
                assert response.status_code in (401, 403), f"{path} should require auth"

    @pytest.mark.asyncio
    async def test_auth_endpoint_does_not_require_token(self, auth_client):
        """POST /api/v1/auth/token should NOT require a token."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.post(
                "/api/v1/auth/token",
                json={"username": "admin", "password": "wrong"},
            )

        # Should get 401 for wrong creds, NOT 403 for missing token
        assert response.status_code == 401
        assert "Invalid credentials" in response.json()["detail"]


# --- Token Expiration Tests (AC: #3) ---


class TestTokenExpiration:
    """Tests for JWT token expiration."""

    @pytest.mark.asyncio
    async def test_expired_token_rejected(self, auth_client):
        """Expired tokens should be rejected with appropriate message."""
        token = _make_expired_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get(
                "/api/v1/positions",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert response.status_code == 401
        assert "expired" in response.json()["detail"].lower()


# --- WebSocket Auth Tests (AC: #4) ---


class TestWebSocketAuth:
    """Tests for WebSocket token validation."""

    def test_websocket_with_valid_token(self, auth_client):
        """WebSocket with valid token should connect and send ack."""
        from starlette.testclient import TestClient

        token = _make_token()
        with TestClient(app) as tc:
            with tc.websocket_connect(f"/ws?token={token}") as ws:
                data = ws.receive_json()
                assert data["type"] == "connected"

    def test_websocket_without_token_closes(self, auth_client):
        """WebSocket without token should close with 1008."""
        from starlette.testclient import TestClient

        with TestClient(app) as tc:
            with pytest.raises(Exception):
                with tc.websocket_connect("/ws") as ws:
                    ws.receive_json()

    def test_websocket_with_invalid_token_closes(self, auth_client):
        """WebSocket with invalid token should close with 1008."""
        from starlette.testclient import TestClient

        with TestClient(app) as tc:
            with pytest.raises(Exception):
                with tc.websocket_connect("/ws?token=invalid-token") as ws:
                    ws.receive_json()


# --- JWT Utility Tests ---


class TestJWTUtilities:
    """Tests for create_access_token() and verify_token()."""

    def test_create_access_token_produces_valid_jwt(self, auth_client):
        """create_access_token should produce a decodable JWT."""
        from backend.api.auth import create_access_token

        token = create_access_token(data={"sub": "admin"})
        payload = pyjwt.decode(token, _TEST_SECRET, algorithms=["HS256"])
        assert payload["sub"] == "admin"
        assert "exp" in payload
        assert "iat" in payload

    def test_verify_token_extracts_username(self, auth_client):
        """verify_token should return the username from sub claim."""
        from backend.api.auth import verify_token

        token = _make_token(sub="testuser")
        username = verify_token(token)
        assert username == "testuser"

    def test_verify_token_raises_on_expired(self, auth_client):
        """verify_token should raise ExpiredSignatureError for expired tokens."""
        from backend.api.auth import verify_token

        token = _make_expired_token()
        with pytest.raises(pyjwt.ExpiredSignatureError):
            verify_token(token)

    def test_verify_token_raises_on_invalid(self, auth_client):
        """verify_token should raise InvalidTokenError for bad tokens."""
        from backend.api.auth import verify_token

        with pytest.raises(pyjwt.InvalidTokenError):
            verify_token("not-a-real-token")

    def test_verify_token_raises_on_missing_sub(self, auth_client):
        """verify_token should raise InvalidTokenError if sub claim is missing."""
        from backend.api.auth import verify_token

        payload = {
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
            "iat": datetime.now(timezone.utc),
        }
        token = pyjwt.encode(payload, _TEST_SECRET, algorithm="HS256")
        with pytest.raises(pyjwt.InvalidTokenError, match="sub"):
            verify_token(token)
