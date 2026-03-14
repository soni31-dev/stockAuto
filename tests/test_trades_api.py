"""
Tests for Trade History and System Status API — Story 14.4.

Story 14.4: Trade History with Pagination and Filters & System Status Monitoring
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


def _make_closed_position(
    id=1,
    symbol="RELIANCE",
    timeframe="15M",
    direction="LONG",
    entry_price=Decimal("2380.50"),
    exit_price=Decimal("2432.30"),
    quantity=25,
    sl_price=Decimal("2350.00"),
    status="CLOSED",
    exit_reason="TARGET",
    opened_at=None,
    closed_at=None,
    account_id="test-account-id",
):
    now = datetime.now(timezone.utc)
    row = MagicMock()
    row.id = id
    row.symbol = symbol
    row.timeframe = timeframe
    row.direction = direction
    row.entry_price = entry_price
    row.exit_price = exit_price
    row.quantity = quantity
    row.sl_price = sl_price
    row.status = status
    row.exit_reason = exit_reason
    row.opened_at = opened_at or now - timedelta(hours=2)
    row.closed_at = closed_at or now - timedelta(hours=1)
    row.account_id = account_id
    row.trailing_sl_active = False
    row.peak_profit = Decimal("0")
    row.initial_sl_distance = None
    row.partial_exit_qty = None
    row.partial_exit_price = None
    row.partial_exit_time = None
    return row


def _make_audit_entry(
    id=1,
    event_type="TRADE_DECISION",
    symbol="RELIANCE",
    timeframe="15M",
    pattern_detected="Bullish Engulfing",
    confidence_score=85,
    trade_executed=True,
    decision_reasoning="Strong EMA alignment",
    all_dimension_scores=None,
    logged_at=None,
):
    row = MagicMock()
    row.id = id
    row.event_type = event_type
    row.event_description = f"Pattern '{pattern_detected}' detected on {symbol}"
    row.symbol = symbol
    row.timeframe = timeframe
    row.pattern_detected = pattern_detected
    row.confidence_score = confidence_score
    row.trade_executed = trade_executed
    row.decision_reasoning = decision_reasoning
    row.all_dimension_scores = all_dimension_scores or {"order_flow": 25, "ema": 20}
    row.logged_at = logged_at or datetime.now(timezone.utc) - timedelta(hours=2)
    return row


@pytest.fixture
def trades_client(mock_settings):
    """Client for testing GET /trades with mock closed positions."""
    from backend.api.dependencies import get_db

    async def override_get_db():
        session = AsyncMock()
        positions = [
            _make_closed_position(id=1, symbol="RELIANCE", direction="LONG"),
            _make_closed_position(id=2, symbol="TCS", direction="SHORT",
                                  entry_price=Decimal("3234.20"), exit_price=Decimal("3180.45"),
                                  exit_reason="STOP_LOSS"),
        ]

        # Track call count to differentiate between position query and audit queries
        call_count = [0]

        async def mock_execute(query, *args, **kwargs):
            call_count[0] += 1
            mock_result = MagicMock()
            if call_count[0] == 1:
                # First call: positions query
                mock_result.scalars.return_value.all.return_value = positions
            else:
                # Subsequent calls: audit log lookup (return None = no audit entry)
                mock_result.scalar_one_or_none.return_value = None
            return mock_result

        session.execute = mock_execute
        yield session

    app.dependency_overrides[get_db] = override_get_db

    with patch("backend.api.auth.get_settings", return_value=mock_settings):
        yield

    app.dependency_overrides.clear()


@pytest.fixture
def trade_detail_client(mock_settings):
    """Client for testing GET /trades/{id} with mock position + audit."""
    from backend.api.dependencies import get_db

    async def override_get_db():
        session = AsyncMock()
        position = _make_closed_position()
        audit = _make_audit_entry()

        call_count = [0]

        async def mock_execute(query, *args, **kwargs):
            call_count[0] += 1
            mock_result = MagicMock()
            if call_count[0] == 1:
                # Position lookup
                mock_result.scalar_one_or_none.return_value = position
            else:
                # Audit lookup
                mock_result.scalar_one_or_none.return_value = audit
            return mock_result

        session.execute = mock_execute
        yield session

    app.dependency_overrides[get_db] = override_get_db

    with patch("backend.api.auth.get_settings", return_value=mock_settings):
        yield

    app.dependency_overrides.clear()


@pytest.fixture
def status_client(mock_settings):
    """Client for testing enhanced system status."""
    from backend.api.dependencies import get_db

    async def override_get_db():
        session = AsyncMock()
        mock_result = MagicMock()
        # For SELECT 1 (db health check)
        # For daily PNL query - return empty list
        mock_result.scalars.return_value.all.return_value = []
        # For open positions count
        mock_result.scalar.return_value = 2
        session.execute = AsyncMock(return_value=mock_result)
        session.commit = AsyncMock()
        yield session

    app.dependency_overrides[get_db] = override_get_db

    with patch("backend.api.auth.get_settings", return_value=mock_settings):
        yield

    app.dependency_overrides.clear()


@pytest.fixture
def alerts_client(mock_settings):
    """Client for testing GET /system/alerts."""
    from backend.api.dependencies import get_db

    async def override_get_db():
        session = AsyncMock()
        alerts = [
            _make_audit_entry(id=1, event_type="TRADE_DECISION"),
            _make_audit_entry(id=2, event_type="CONFIG_CHANGE",
                              symbol=None, pattern_detected=None),
        ]
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = alerts
        session.execute = AsyncMock(return_value=mock_result)
        yield session

    app.dependency_overrides[get_db] = override_get_db

    with patch("backend.api.auth.get_settings", return_value=mock_settings):
        yield

    app.dependency_overrides.clear()


# --- GET /trades Tests ---


class TestGetTrades:
    """Tests for GET /api/v1/trades."""

    @pytest.mark.asyncio
    async def test_returns_paginated_trades(self, trades_client):
        """AC #1: Paginated trade history from closed positions."""
        token = _make_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get(
                "/api/v1/trades",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert response.status_code == 200
        data = response.json()
        assert "trades" in data
        assert "total_count" in data
        assert "page" in data
        assert "page_size" in data
        assert "total_pages" in data
        assert data["total_count"] == 2
        assert data["page"] == 1
        assert data["page_size"] == 50

    @pytest.mark.asyncio
    async def test_trade_fields_present(self, trades_client):
        """AC #2: Each trade row shows required columns."""
        token = _make_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get(
                "/api/v1/trades",
                headers={"Authorization": f"Bearer {token}"},
            )

        data = response.json()
        trade = data["trades"][0]
        assert "id" in trade
        assert "symbol" in trade
        assert "timeframe" in trade
        assert "direction" in trade
        assert "entry_price" in trade
        assert "exit_price" in trade
        assert "pnl" in trade
        assert "pnl_pct" in trade
        assert "duration_seconds" in trade
        assert "exit_reason" in trade
        assert "opened_at" in trade
        assert "closed_at" in trade

    @pytest.mark.asyncio
    async def test_401_without_token(self, trades_client):
        """JWT required."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get("/api/v1/trades")

        assert response.status_code in (401, 403)


# --- GET /trades/{id} Tests ---


class TestGetTradeDetail:
    """Tests for GET /api/v1/trades/{id}."""

    @pytest.mark.asyncio
    async def test_returns_trade_with_confidence(self, trade_detail_client):
        """AC #5: Trade detail includes confidence breakdown."""
        token = _make_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get(
                "/api/v1/trades/1",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["symbol"] == "RELIANCE"
        assert "dimension_breakdown" in data
        assert "entry_reasoning" in data
        assert data["dimension_breakdown"] is not None
        assert data["entry_reasoning"] is not None


# --- GET /trades/export Tests ---


class TestExportTrades:
    """Tests for GET /api/v1/trades/export."""

    @pytest.mark.asyncio
    async def test_returns_csv(self, trades_client):
        """AC #4: CSV export of filtered trades."""
        token = _make_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get(
                "/api/v1/trades/export",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert response.status_code == 200
        assert "text/csv" in response.headers["content-type"]
        assert "attachment" in response.headers.get("content-disposition", "")
        # Verify CSV has header row + data rows
        lines = response.text.strip().split("\n")
        assert len(lines) >= 2  # header + at least 1 data row
        assert "Symbol" in lines[0]


# --- Enhanced System Status Tests ---


class TestEnhancedSystemStatus:
    """Tests for enhanced GET /api/v1/system/status."""

    @pytest.mark.asyncio
    async def test_status_includes_new_fields(self, status_client):
        """AC #6: Status includes daily P&L and open positions count."""
        token = _make_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get(
                "/api/v1/system/status",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert response.status_code == 200
        data = response.json()
        # Original fields still present
        assert "status" in data
        assert "version" in data
        assert "uptime_seconds" in data
        assert "database" in data
        # New fields
        assert "daily_pnl" in data
        assert "open_positions_count" in data
        assert "database_health" in data
        assert "broker_api" in data
        assert "market_data_ws" in data


# --- GET /system/alerts Tests ---


class TestGetAlerts:
    """Tests for GET /api/v1/system/alerts."""

    @pytest.mark.asyncio
    async def test_returns_recent_alerts(self, alerts_client):
        """AC #9: Alert history with last 50 entries."""
        token = _make_token()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get(
                "/api/v1/system/alerts",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert response.status_code == 200
        data = response.json()
        assert "alerts" in data
        assert "count" in data
        assert data["count"] == 2
        alert = data["alerts"][0]
        assert "event_type" in alert
        assert "event_description" in alert
        assert "logged_at" in alert

    @pytest.mark.asyncio
    async def test_401_without_token_alerts(self, alerts_client):
        """JWT required for alerts."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get("/api/v1/system/alerts")

        assert response.status_code in (401, 403)
