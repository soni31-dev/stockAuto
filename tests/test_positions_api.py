"""
Tests for Positions API — Stories 14.1 & 14.2.

Story 14.1: REST endpoint GET /api/v1/positions, WebSocket /ws/positions
Story 14.2: Confidence breakdown GET /api/v1/positions/{id}/confidence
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
    """Override get_settings for auth tests."""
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


def _make_expired_token(sub="admin", secret=_TEST_SECRET):
    payload = {
        "sub": sub,
        "exp": datetime.now(timezone.utc) - timedelta(hours=1),
        "iat": datetime.now(timezone.utc) - timedelta(hours=25),
    }
    return pyjwt.encode(payload, secret, algorithm="HS256")


def _make_position_row(
    id=1,
    symbol="RELIANCE",
    timeframe="5m",
    direction="LONG",
    entry_price=Decimal("2500.0000"),
    quantity=10,
    sl_price=Decimal("2475.0000"),
    status="ACTIVE",
    confidence_score=Decimal("75.50"),
    pattern_detected="bullish_engulfing",
    account_id="acc-1",
):
    """Create a mock Position row object."""
    row = MagicMock()
    row.id = id
    row.symbol = symbol
    row.timeframe = timeframe
    row.direction = direction
    row.entry_price = entry_price
    row.quantity = quantity
    row.sl_price = sl_price
    row.status = status
    row.confidence_score = confidence_score
    row.pattern_detected = pattern_detected
    row.account_id = account_id
    row.opened_at = datetime(2026, 3, 13, 9, 30, tzinfo=timezone.utc)
    row.closed_at = None
    row.trailing_sl_active = False
    row.peak_profit = Decimal("0")
    row.initial_sl_distance = Decimal("25.0000")
    row.exit_price = None
    row.exit_reason = None
    row.partial_exit_qty = None
    row.partial_exit_price = None
    row.partial_exit_time = None
    return row


def _mock_session_with_positions():
    """Create a mock async session that returns 2 positions."""
    session = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [
        _make_position_row(id=1, symbol="RELIANCE", status="OPEN"),
        _make_position_row(
            id=2, symbol="TCS", status="PARTIAL_EXIT",
            entry_price=Decimal("3500.0000"),
            sl_price=Decimal("3465.0000"),
            confidence_score=Decimal("82.00"),
            pattern_detected="hammer",
        ),
    ]
    session.execute = AsyncMock(return_value=mock_result)
    return session


def _mock_session_empty():
    """Create a mock async session that returns no positions."""
    session = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = []
    session.execute = AsyncMock(return_value=mock_result)
    return session


@pytest.fixture
def positions_client(mock_settings):
    """Async test client with mocked settings and DB returning positions."""
    from backend.api.dependencies import get_db

    async def override_get_db():
        yield _mock_session_with_positions()

    app.dependency_overrides[get_db] = override_get_db

    with patch("backend.api.auth.get_settings", return_value=mock_settings), \
         patch("backend.api.routes.positions.get_async_session", return_value=_mock_session_with_positions()):
        yield

    app.dependency_overrides.clear()


@pytest.fixture
def empty_positions_client(mock_settings):
    """Async test client with mocked settings and DB returning no positions."""
    from backend.api.dependencies import get_db

    async def override_get_db():
        yield _mock_session_empty()

    app.dependency_overrides[get_db] = override_get_db

    with patch("backend.api.auth.get_settings", return_value=mock_settings), \
         patch("backend.api.routes.positions.get_async_session", return_value=_mock_session_empty()):
        yield

    app.dependency_overrides.clear()


# --- Task 1: REST Endpoint Tests (AC #2, #5, #10) ---


class TestPositionsEndpoint:
    """Tests for GET /api/v1/positions."""

    @pytest.mark.asyncio
    async def test_returns_positions_with_all_fields(self, positions_client):
        """AC #5: Positions include all required display fields."""
        token = _make_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get(
                "/api/v1/positions",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 2
        assert len(data["positions"]) == 2

        pos = data["positions"][0]
        # All required fields from AC #5
        assert pos["symbol"] == "RELIANCE"
        assert pos["entry_price"] == 2500.0
        assert pos["quantity"] == 10
        assert pos["sl_price"] == 2475.0
        assert pos["confidence_score"] == 75.5
        assert pos["timeframe"] == "5m"
        assert pos["pattern_detected"] == "bullish_engulfing"
        assert pos["status"] == "OPEN"
        assert pos["direction"] == "LONG"

    @pytest.mark.asyncio
    async def test_returns_empty_list_when_no_positions(self, empty_positions_client):
        """AC #10: Empty state when no positions."""
        token = _make_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get(
                "/api/v1/positions",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 0
        assert data["positions"] == []

    @pytest.mark.asyncio
    async def test_401_without_token(self, positions_client):
        """AC #2: JWT required for access."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get("/api/v1/positions")

        assert response.status_code in (401, 403)

    @pytest.mark.asyncio
    async def test_401_with_expired_token(self, positions_client):
        """AC #3: Expired JWT returns 401."""
        token = _make_expired_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get(
                "/api/v1/positions",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_response_schema_shape(self, positions_client):
        """Response follows PositionListResponse schema."""
        token = _make_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get(
                "/api/v1/positions",
                headers={"Authorization": f"Bearer {token}"},
            )

        data = response.json()
        assert "positions" in data
        assert "count" in data
        assert isinstance(data["positions"], list)
        assert isinstance(data["count"], int)


# --- Task 2: WebSocket Tests (AC #4, #8) ---


class TestWebSocketPositions:
    """Tests for WebSocket /ws/positions endpoint."""

    def test_ws_connects_with_valid_token(self, positions_client):
        """AC #4: WebSocket connects with valid JWT."""
        from starlette.testclient import TestClient

        token = _make_token()
        with TestClient(app) as tc:
            with tc.websocket_connect(f"/ws/positions?token={token}") as ws:
                data = ws.receive_json()
                assert "positions" in data
                assert "timestamp" in data
                ws.close()

    def test_ws_rejects_without_token(self, positions_client):
        """WebSocket without token closes with 1008."""
        from starlette.testclient import TestClient

        with TestClient(app) as tc:
            with pytest.raises(Exception):
                with tc.websocket_connect("/ws/positions") as ws:
                    ws.receive_json()

    def test_ws_rejects_invalid_token(self, positions_client):
        """WebSocket with invalid token closes with 1008."""
        from starlette.testclient import TestClient

        with TestClient(app) as tc:
            with pytest.raises(Exception):
                with tc.websocket_connect("/ws/positions?token=invalid") as ws:
                    ws.receive_json()

    def test_ws_rejects_expired_token(self, positions_client):
        """WebSocket with expired token closes with 1008."""
        from starlette.testclient import TestClient

        token = _make_expired_token()
        with TestClient(app) as tc:
            with pytest.raises(Exception):
                with tc.websocket_connect(f"/ws/positions?token={token}") as ws:
                    ws.receive_json()

    def test_ws_sends_position_data_format(self, positions_client):
        """AC #4: WebSocket sends position data with required fields."""
        from starlette.testclient import TestClient

        token = _make_token()
        with TestClient(app) as tc:
            with tc.websocket_connect(f"/ws/positions?token={token}") as ws:
                data = ws.receive_json()
                assert isinstance(data["positions"], list)
                assert isinstance(data["timestamp"], str)
                # Verify positions are populated from DB
                assert len(data["positions"]) == 2
                pos = data["positions"][0]
                assert "symbol" in pos
                assert "entry_price" in pos
                assert "status" in pos
                ws.close()


# --- Story 14.2: Confidence Breakdown Tests (AC #8, #7) ---


_SAMPLE_DIMENSION_SCORES = {
    "final_score": 78,
    "dimension_breakdown": {
        "order_flow": 85.0,
        "ema": 80.0,
        "rsi": 75.0,
        "macd": 70.0,
        "sr_vwap": 65.0,
        "fii_dii": 60.0,
    },
    "dimension_weights": {
        "order_flow": 0.30,
        "ema": 0.20,
        "rsi": 0.15,
        "macd": 0.15,
        "sr_vwap": 0.10,
        "fii_dii": 0.10,
    },
    "raw_scores": {
        "order_flow": 25.5,
        "ema": 20.0,
        "rsi": 15.0,
        "macd": 14.0,
        "sr_vwap": 13.0,
        "fii_dii": 6.0,
    },
    "dimensions_available": 6,
    "dimensions_missing": [],
}


def _make_audit_log_row(
    symbol="RELIANCE",
    timeframe="5m",
    all_dimension_scores=None,
    pattern_detected="bullish_engulfing",
    decision_reasoning="All dimensions favorable",
    confidence_score=78,
):
    """Create a mock AuditLog row."""
    row = MagicMock()
    row.symbol = symbol
    row.timeframe = timeframe
    row.all_dimension_scores = all_dimension_scores or _SAMPLE_DIMENSION_SCORES
    row.pattern_detected = pattern_detected
    row.decision_reasoning = decision_reasoning
    row.confidence_score = confidence_score
    row.event_type = "TRADE_ENTRY"
    row.logged_at = datetime(2026, 3, 13, 9, 30, tzinfo=timezone.utc)
    return row


@pytest.fixture
def confidence_client(mock_settings):
    """Client with mock DB returning position + audit log for confidence."""
    from backend.api.dependencies import get_db

    async def override_get_db():
        session = AsyncMock()
        position = _make_position_row(id=1, symbol="RELIANCE", status="OPEN")

        # db.get(Position, id) returns the position
        session.get = AsyncMock(return_value=position)

        # select(AuditLog) query returns audit log with dimension scores
        audit_result = MagicMock()
        audit_result.scalar_one_or_none.return_value = _make_audit_log_row()
        session.execute = AsyncMock(return_value=audit_result)

        yield session

    app.dependency_overrides[get_db] = override_get_db

    with patch("backend.api.auth.get_settings", return_value=mock_settings):
        yield

    app.dependency_overrides.clear()


@pytest.fixture
def confidence_no_data_client(mock_settings):
    """Client with mock DB returning position but no audit log."""
    from backend.api.dependencies import get_db

    async def override_get_db():
        session = AsyncMock()
        position = _make_position_row(id=1, symbol="RELIANCE", status="OPEN")
        session.get = AsyncMock(return_value=position)

        audit_result = MagicMock()
        audit_result.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(return_value=audit_result)

        yield session

    app.dependency_overrides[get_db] = override_get_db

    with patch("backend.api.auth.get_settings", return_value=mock_settings):
        yield

    app.dependency_overrides.clear()


@pytest.fixture
def confidence_no_position_client(mock_settings):
    """Client with mock DB returning no position."""
    from backend.api.dependencies import get_db

    async def override_get_db():
        session = AsyncMock()
        session.get = AsyncMock(return_value=None)
        yield session

    app.dependency_overrides[get_db] = override_get_db

    with patch("backend.api.auth.get_settings", return_value=mock_settings):
        yield

    app.dependency_overrides.clear()


class TestConfidenceBreakdown:
    """Tests for GET /api/v1/positions/{id}/confidence."""

    @pytest.mark.asyncio
    async def test_returns_confidence_breakdown(self, confidence_client):
        """AC #8: Returns 6-dimension breakdown from audit_log."""
        token = _make_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get(
                "/api/v1/positions/1/confidence",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["position_id"] == 1
        assert data["final_score"] == 78
        assert data["dimensions_available"] == 6

        breakdown = data["dimension_breakdown"]
        assert breakdown["order_flow"] == 85.0
        assert breakdown["ema"] == 80.0
        assert breakdown["rsi"] == 75.0
        assert breakdown["macd"] == 70.0
        assert breakdown["sr_vwap"] == 65.0
        assert breakdown["fii_dii"] == 60.0

        weights = data["dimension_weights"]
        assert weights["order_flow"] == 0.30

        assert data["pattern_detected"] == "bullish_engulfing"
        assert data["entry_reasoning"] == "All dimensions favorable"

    @pytest.mark.asyncio
    async def test_404_when_no_confidence_data(self, confidence_no_data_client):
        """AC #7: Returns 404 when no confidence data available."""
        token = _make_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get(
                "/api/v1/positions/1/confidence",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_404_when_position_not_found(self, confidence_no_position_client):
        """Returns 404 when position ID doesn't exist."""
        token = _make_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get(
                "/api/v1/positions/999/confidence",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_401_without_token(self, confidence_client):
        """JWT required for confidence endpoint."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get("/api/v1/positions/1/confidence")

        assert response.status_code in (401, 403)
