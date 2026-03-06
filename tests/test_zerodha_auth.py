"""
Zerodha Kite Failover Authentication Tests.
Tests ZerodhaAuthManager, BrokerManager failover, and integration.
"""

import pytest
from unittest.mock import MagicMock, AsyncMock
from datetime import datetime, timezone, timedelta

from backend.utils.encryption import CredentialManager
from backend.services.broker_api import (
    AuthenticationError,
    AuthResult,
    BrokerName,
    BrowserAuthRequired,
)
from backend.services.zerodha_client import ZerodhaAuthManager
from backend.services.broker_manager import BrokerManager


# === ZerodhaAuthManager Tests ===


class TestZerodhaAuthManager:
    """Tests for Zerodha Kite authentication manager."""

    def test_init_with_valid_credentials(self):
        """ZerodhaAuthManager initializes with valid api_key and api_secret."""
        manager = ZerodhaAuthManager(
            api_key="test_api_key",
            api_secret="test_api_secret",
        )
        assert manager.broker_name == BrokerName.ZERODHA
        assert not manager.is_authenticated()
        assert manager.get_access_token() is None

    def test_init_empty_api_key_raises(self):
        """Empty api_key raises ValueError."""
        with pytest.raises(ValueError, match="api_key cannot be empty"):
            ZerodhaAuthManager(api_key="", api_secret="secret")

    def test_init_empty_api_secret_raises(self):
        """Empty api_secret raises ValueError."""
        with pytest.raises(ValueError, match="api_secret cannot be empty"):
            ZerodhaAuthManager(api_key="key", api_secret="")

    def test_from_encrypted_credentials(self):
        """Create ZerodhaAuthManager from encrypted database credentials."""
        key = CredentialManager.generate_key()
        cm = CredentialManager(key)

        encrypted_api_key = cm.encrypt_credential("my_api_key")
        encrypted_api_secret = cm.encrypt_credential("my_api_secret")

        manager = ZerodhaAuthManager.from_encrypted_credentials(
            encrypted_api_key=encrypted_api_key,
            encrypted_api_secret=encrypted_api_secret,
            credential_manager=cm,
        )

        assert manager.broker_name == BrokerName.ZERODHA
        assert not manager.is_authenticated()

    def test_is_authenticated_false_when_no_token(self):
        """is_authenticated returns False when no token set."""
        manager = ZerodhaAuthManager(api_key="key", api_secret="secret")
        assert not manager.is_authenticated()

    def test_is_authenticated_true_with_recent_token(self):
        """is_authenticated returns True with a recent token."""
        manager = ZerodhaAuthManager(api_key="key", api_secret="secret")
        manager._access_token = "test_token"
        manager._token_timestamp = datetime.now(timezone.utc)
        assert manager.is_authenticated()

    def test_is_authenticated_false_with_expired_token(self):
        """is_authenticated returns False when token is older than 14 hours."""
        manager = ZerodhaAuthManager(api_key="key", api_secret="secret")
        manager._access_token = "test_token"
        manager._token_timestamp = datetime.now(timezone.utc) - timedelta(hours=15)
        assert not manager.is_authenticated()

    def test_get_access_token_returns_none_when_not_authenticated(self):
        """get_access_token returns None when not authenticated."""
        manager = ZerodhaAuthManager(api_key="key", api_secret="secret")
        assert manager.get_access_token() is None

    def test_get_access_token_returns_token_when_authenticated(self):
        """get_access_token returns token when authenticated."""
        manager = ZerodhaAuthManager(api_key="key", api_secret="secret")
        manager._access_token = "valid_token"
        manager._token_timestamp = datetime.now(timezone.utc)
        assert manager.get_access_token() == "valid_token"

    @pytest.mark.asyncio
    async def test_authenticate_without_kiteconnect_raises(self):
        """authenticate raises AuthenticationError when kiteconnect not installed."""
        manager = ZerodhaAuthManager(api_key="key", api_secret="secret")

        import sys
        original = sys.modules.get("kiteconnect")
        sys.modules["kiteconnect"] = None
        try:
            with pytest.raises(AuthenticationError, match="kiteconnect package not installed"):
                await manager.authenticate()
        finally:
            if original is not None:
                sys.modules["kiteconnect"] = original
            else:
                sys.modules.pop("kiteconnect", None)

    @pytest.mark.asyncio
    async def test_authenticate_raises_browser_auth_when_no_request_token(self):
        """authenticate raises BrowserAuthRequired when no request token is stored."""
        manager = ZerodhaAuthManager(api_key="test_key", api_secret="test_secret")

        mock_kite_class = MagicMock()
        mock_kite_instance = MagicMock()
        mock_kite_class.return_value = mock_kite_instance
        mock_kite_instance.login_url.return_value = "https://kite.zerodha.com/connect/login"

        mock_package = MagicMock()
        mock_package.KiteConnect = mock_kite_class

        import sys
        original = sys.modules.get("kiteconnect")
        sys.modules["kiteconnect"] = mock_package
        try:
            with pytest.raises(BrowserAuthRequired):
                await manager.authenticate()
        finally:
            if original is not None:
                sys.modules["kiteconnect"] = original
            else:
                sys.modules.pop("kiteconnect", None)

    @pytest.mark.asyncio
    async def test_authenticate_success_with_request_token(self):
        """authenticate succeeds with request token and mocked kiteconnect SDK."""
        manager = ZerodhaAuthManager(api_key="test_key", api_secret="test_secret")
        manager.set_request_token("stored_request_token")

        mock_kite_class = MagicMock()
        mock_kite_instance = MagicMock()
        mock_kite_class.return_value = mock_kite_instance
        mock_kite_instance.generate_session.return_value = {
            "access_token": "valid_zerodha_token_xyz",
        }

        mock_package = MagicMock()
        mock_package.KiteConnect = mock_kite_class

        import sys
        original = sys.modules.get("kiteconnect")
        sys.modules["kiteconnect"] = mock_package
        try:
            result = await manager.authenticate()
        finally:
            if original is not None:
                sys.modules["kiteconnect"] = original
            else:
                sys.modules.pop("kiteconnect", None)

        assert result.success is True
        assert result.access_token == "valid_zerodha_token_xyz"
        assert result.broker == BrokerName.ZERODHA
        assert manager.is_authenticated()
        mock_kite_instance.generate_session.assert_called_once_with(
            "stored_request_token", api_secret="test_secret"
        )

    @pytest.mark.asyncio
    async def test_authenticate_failure_raises_error(self):
        """authenticate raises AuthenticationError on SDK failure."""
        manager = ZerodhaAuthManager(api_key="test_key", api_secret="test_secret")
        manager.set_request_token("bad_token")

        mock_kite_class = MagicMock()
        mock_kite_instance = MagicMock()
        mock_kite_class.return_value = mock_kite_instance
        mock_kite_instance.generate_session.side_effect = Exception("Invalid request token")

        mock_package = MagicMock()
        mock_package.KiteConnect = mock_kite_class

        import sys
        original = sys.modules.get("kiteconnect")
        sys.modules["kiteconnect"] = mock_package
        try:
            with pytest.raises(AuthenticationError, match="Invalid request token"):
                await manager.authenticate()
        finally:
            if original is not None:
                sys.modules["kiteconnect"] = original
            else:
                sys.modules.pop("kiteconnect", None)

    def test_set_request_token(self):
        """set_request_token stores token for authentication."""
        manager = ZerodhaAuthManager(api_key="key", api_secret="secret")
        manager.set_request_token("my_request_token")
        assert manager._request_token == "my_request_token"

    def test_set_request_token_empty_raises(self):
        """set_request_token raises ValueError for empty token."""
        manager = ZerodhaAuthManager(api_key="key", api_secret="secret")
        with pytest.raises(ValueError, match="request_token cannot be empty"):
            manager.set_request_token("")

    @pytest.mark.asyncio
    async def test_validate_token_returns_false_when_no_kite(self):
        """validate_token returns False when no kite instance exists."""
        manager = ZerodhaAuthManager(api_key="key", api_secret="secret")
        result = await manager.validate_token()
        assert result is False

    def test_generate_login_url(self):
        """generate_login_url returns URL from kiteconnect."""
        manager = ZerodhaAuthManager(api_key="test_key", api_secret="test_secret")

        mock_kite_class = MagicMock()
        mock_kite_instance = MagicMock()
        mock_kite_class.return_value = mock_kite_instance
        mock_kite_instance.login_url.return_value = "https://kite.zerodha.com/connect/login?api_key=test_key"

        mock_package = MagicMock()
        mock_package.KiteConnect = mock_kite_class

        import sys
        original = sys.modules.get("kiteconnect")
        sys.modules["kiteconnect"] = mock_package
        try:
            url = manager.generate_login_url()
        finally:
            if original is not None:
                sys.modules["kiteconnect"] = original
            else:
                sys.modules.pop("kiteconnect", None)

        assert "kite.zerodha.com" in url


# === BrokerManager Tests ===


class TestBrokerManager:
    """Tests for broker failover orchestration."""

    def _make_mock_broker(self, name: BrokerName, auth_success=True, auth_error=None):
        """Helper to create a mock BrokerAPI implementation."""
        mock = MagicMock()
        mock.broker_name = name

        if auth_success:
            mock.authenticate = AsyncMock(return_value=AuthResult(
                success=True,
                access_token=f"token_{name.value.lower()}",
                broker=name,
                attempts=1,
            ))
        elif auth_error:
            mock.authenticate = AsyncMock(side_effect=auth_error)
        else:
            mock.authenticate = AsyncMock(side_effect=AuthenticationError(
                name, "Auth failed", attempts=3
            ))

        mock.get_access_token = MagicMock(return_value=f"token_{name.value.lower()}" if auth_success else None)
        mock.is_authenticated = MagicMock(return_value=auth_success)
        mock.validate_token = AsyncMock(return_value=auth_success)

        return mock

    @pytest.mark.asyncio
    async def test_primary_broker_success(self):
        """BrokerManager uses primary broker when authentication succeeds."""
        primary = self._make_mock_broker(BrokerName.FYERS, auth_success=True)
        failover = self._make_mock_broker(BrokerName.ZERODHA, auth_success=True)

        manager = BrokerManager(primary=primary, failover=failover)
        result = await manager.authenticate()

        assert result.success is True
        assert result.broker == BrokerName.FYERS
        assert manager.get_active_broker() == BrokerName.FYERS
        primary.authenticate.assert_called_once()
        failover.authenticate.assert_not_called()

    @pytest.mark.asyncio
    async def test_failover_on_primary_auth_error(self):
        """BrokerManager fails over to Zerodha when FYERS auth fails."""
        primary = self._make_mock_broker(BrokerName.FYERS, auth_success=False)
        failover = self._make_mock_broker(BrokerName.ZERODHA, auth_success=True)

        manager = BrokerManager(primary=primary, failover=failover)
        result = await manager.authenticate()

        assert result.success is True
        assert result.broker == BrokerName.ZERODHA
        assert manager.get_active_broker() == BrokerName.ZERODHA
        primary.authenticate.assert_called_once()
        failover.authenticate.assert_called_once()

    @pytest.mark.asyncio
    async def test_failover_on_browser_auth_required(self):
        """BrokerManager fails over when primary raises BrowserAuthRequired."""
        primary = self._make_mock_broker(
            BrokerName.FYERS,
            auth_success=False,
            auth_error=BrowserAuthRequired(BrokerName.FYERS, "https://fyers.in/auth"),
        )
        failover = self._make_mock_broker(BrokerName.ZERODHA, auth_success=True)

        manager = BrokerManager(primary=primary, failover=failover)
        result = await manager.authenticate()

        assert result.success is True
        assert result.broker == BrokerName.ZERODHA
        assert manager.get_active_broker() == BrokerName.ZERODHA

    @pytest.mark.asyncio
    async def test_both_brokers_fail_raises_error(self):
        """BrokerManager raises AuthenticationError when both brokers fail."""
        primary = self._make_mock_broker(BrokerName.FYERS, auth_success=False)
        failover = self._make_mock_broker(BrokerName.ZERODHA, auth_success=False)

        manager = BrokerManager(primary=primary, failover=failover)

        with pytest.raises(AuthenticationError, match="All brokers failed"):
            await manager.authenticate()

        assert manager.get_active_broker() is None

    @pytest.mark.asyncio
    async def test_delegates_get_access_token_to_active(self):
        """BrokerManager delegates get_access_token to active broker."""
        primary = self._make_mock_broker(BrokerName.FYERS, auth_success=True)
        failover = self._make_mock_broker(BrokerName.ZERODHA, auth_success=True)

        manager = BrokerManager(primary=primary, failover=failover)
        await manager.authenticate()

        token = manager.get_access_token()
        assert token == "token_fyers"
        primary.get_access_token.assert_called()

    @pytest.mark.asyncio
    async def test_delegates_is_authenticated_to_active(self):
        """BrokerManager delegates is_authenticated to active broker."""
        primary = self._make_mock_broker(BrokerName.FYERS, auth_success=True)
        failover = self._make_mock_broker(BrokerName.ZERODHA, auth_success=True)

        manager = BrokerManager(primary=primary, failover=failover)
        await manager.authenticate()

        assert manager.is_authenticated() is True
        primary.is_authenticated.assert_called()

    def test_get_active_broker_none_before_auth(self):
        """get_active_broker returns None before authentication."""
        primary = self._make_mock_broker(BrokerName.FYERS, auth_success=True)
        failover = self._make_mock_broker(BrokerName.ZERODHA, auth_success=True)

        manager = BrokerManager(primary=primary, failover=failover)
        assert manager.get_active_broker() is None

    def test_get_access_token_none_before_auth(self):
        """get_access_token returns None before authentication."""
        primary = self._make_mock_broker(BrokerName.FYERS, auth_success=True)
        failover = self._make_mock_broker(BrokerName.ZERODHA, auth_success=True)

        manager = BrokerManager(primary=primary, failover=failover)
        assert manager.get_access_token() is None

    def test_is_authenticated_false_before_auth(self):
        """is_authenticated returns False before authentication."""
        primary = self._make_mock_broker(BrokerName.FYERS, auth_success=True)
        failover = self._make_mock_broker(BrokerName.ZERODHA, auth_success=True)

        manager = BrokerManager(primary=primary, failover=failover)
        assert manager.is_authenticated() is False

    @pytest.mark.asyncio
    async def test_failover_generates_alert_payload(self):
        """BrokerManager generates alert payload on failover."""
        primary = self._make_mock_broker(BrokerName.FYERS, auth_success=False)
        failover = self._make_mock_broker(BrokerName.ZERODHA, auth_success=True)

        manager = BrokerManager(primary=primary, failover=failover)
        result = await manager.authenticate()

        alerts = manager.get_pending_alerts()
        assert len(alerts) == 1
        assert alerts[0]["event"] == "broker_failover"
        assert alerts[0]["from_broker"] == "FYERS"
        assert alerts[0]["to_broker"] == "ZERODHA"

    @pytest.mark.asyncio
    async def test_clear_pending_alerts(self):
        """clear_pending_alerts removes all stored alerts."""
        primary = self._make_mock_broker(BrokerName.FYERS, auth_success=False)
        failover = self._make_mock_broker(BrokerName.ZERODHA, auth_success=True)

        manager = BrokerManager(primary=primary, failover=failover)
        await manager.authenticate()

        assert len(manager.get_pending_alerts()) == 1
        manager.clear_pending_alerts()
        assert len(manager.get_pending_alerts()) == 0
