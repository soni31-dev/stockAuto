"""
Tests for Story 3A.2: Multi-Account FYERS Authentication.

Covers:
- AccountAuthManager: authenticate_account, authenticate_all_active, error isolation
- Token storage and retrieval
- auth_status database updates
- Refresh token persistence
- Telegram alerts on auth failure
- Per-account auth API endpoints
"""

import pytest
from decimal import Decimal
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from cryptography.fernet import Fernet

from backend.utils.encryption import CredentialManager
from backend.services.broker_api import (
    AuthenticationError,
    AuthResult,
    BrokerName,
    BrowserAuthRequired,
)


# ============================================================================
# AccountAuthManager Unit Tests
# ============================================================================


class TestAccountAuthManager:
    """Test AccountAuthManager orchestration logic."""

    def setup_method(self):
        """Set up credential manager and import AccountAuthManager."""
        self.fernet_key = Fernet.generate_key().decode()
        self.cm = CredentialManager(self.fernet_key)

    def _make_mock_account(self, **overrides):
        """Create a mock Account with all required attributes."""
        defaults = dict(
            id="account-uuid-1",
            account_name="test_account",
            broker="fyers",
            fyers_app_id="TEST_APP_ID",
            api_key_encrypted=self.cm.encrypt_credential("test_api_key"),
            api_secret_encrypted=self.cm.encrypt_credential("test_secret"),
            refresh_token_encrypted="",
            fyers_id="",
            totp_secret_encrypted="",
            pin_encrypted="",
            capital_amount=Decimal("100000"),
            is_active=True,
            auth_status="disconnected",
            created_at=datetime(2026, 3, 9, tzinfo=timezone.utc),
            updated_at=datetime(2026, 3, 9, tzinfo=timezone.utc),
        )
        defaults.update(overrides)
        mock = MagicMock()
        for k, v in defaults.items():
            setattr(mock, k, v)
        return mock

    @pytest.mark.asyncio
    async def test_authenticate_account_success_with_refresh_token(self):
        """authenticate_account succeeds with refresh token, updates auth_status to 'connected'."""
        from backend.services.account_auth_manager import AccountAuthManager

        manager = AccountAuthManager()
        mock_db = AsyncMock()

        account = self._make_mock_account(
            refresh_token_encrypted=self.cm.encrypt_credential("stored_refresh"),
        )

        # Mock DB query to return account
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = account
        mock_db.execute = AsyncMock(return_value=mock_result)
        mock_db.commit = AsyncMock()

        # Mock FyersAuthManager.authenticate to succeed
        mock_auth_result = AuthResult(
            success=True,
            access_token="new_access_token",
            broker=BrokerName.FYERS,
            attempts=1,
        )

        with patch(
            "backend.services.account_auth_manager.FyersAuthManager"
        ) as MockFyers, patch(
            "backend.services.account_auth_manager.get_settings"
        ) as mock_settings, patch(
            "backend.services.account_auth_manager.CredentialManager"
        ) as MockCM:
            mock_settings.return_value.fernet_key = self.fernet_key
            mock_settings.return_value.fyers_redirect_url = "http://localhost:8000/callback"
            MockCM.return_value = self.cm

            mock_fyers_instance = AsyncMock()
            mock_fyers_instance.authenticate = AsyncMock(return_value=mock_auth_result)
            mock_fyers_instance._refresh_token = "new_refresh_token"
            MockFyers.from_account.return_value = mock_fyers_instance

            result = await manager.authenticate_account("account-uuid-1", mock_db)

        assert result.success is True
        assert result.access_token == "new_access_token"
        assert account.auth_status == "connected"

    @pytest.mark.asyncio
    async def test_authenticate_account_browser_auth_required(self):
        """authenticate_account returns auth_url when no refresh token (first-time)."""
        from backend.services.account_auth_manager import AccountAuthManager

        manager = AccountAuthManager()
        mock_db = AsyncMock()

        account = self._make_mock_account(refresh_token_encrypted="")

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = account
        mock_db.execute = AsyncMock(return_value=mock_result)
        mock_db.commit = AsyncMock()

        with patch(
            "backend.services.account_auth_manager.FyersAuthManager"
        ) as MockFyers, patch(
            "backend.services.account_auth_manager.get_settings"
        ) as mock_settings, patch(
            "backend.services.account_auth_manager.CredentialManager"
        ) as MockCM:
            mock_settings.return_value.fernet_key = self.fernet_key
            mock_settings.return_value.fyers_redirect_url = "http://localhost:8000/callback"
            MockCM.return_value = self.cm

            mock_fyers_instance = AsyncMock()
            mock_fyers_instance.authenticate = AsyncMock(
                side_effect=BrowserAuthRequired(
                    BrokerName.FYERS, "https://api.fyers.in/auth?client_id=TEST"
                )
            )
            MockFyers.from_account.return_value = mock_fyers_instance

            result = await manager.authenticate_account("account-uuid-1", mock_db)

        assert result.success is False
        assert result.auth_url is not None
        assert "https://api.fyers.in/auth" in result.auth_url

    @pytest.mark.asyncio
    async def test_authenticate_account_failure_sets_error_status(self):
        """authenticate_account sets auth_status='error' on failure."""
        from backend.services.account_auth_manager import AccountAuthManager

        manager = AccountAuthManager()
        mock_db = AsyncMock()

        account = self._make_mock_account(
            refresh_token_encrypted=self.cm.encrypt_credential("bad_token"),
        )

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = account
        mock_db.execute = AsyncMock(return_value=mock_result)
        mock_db.commit = AsyncMock()

        with patch(
            "backend.services.account_auth_manager.FyersAuthManager"
        ) as MockFyers, patch(
            "backend.services.account_auth_manager.get_settings"
        ) as mock_settings, patch(
            "backend.services.account_auth_manager.CredentialManager"
        ) as MockCM:
            mock_settings.return_value.fernet_key = self.fernet_key
            mock_settings.return_value.fyers_redirect_url = "http://localhost:8000/callback"
            MockCM.return_value = self.cm

            mock_fyers_instance = AsyncMock()
            mock_fyers_instance.authenticate = AsyncMock(
                side_effect=AuthenticationError(
                    BrokerName.FYERS, "Invalid token", attempts=3
                )
            )
            MockFyers.from_account.return_value = mock_fyers_instance

            result = await manager.authenticate_account("account-uuid-1", mock_db)

        assert result.success is False
        assert account.auth_status == "error"

    @pytest.mark.asyncio
    async def test_authenticate_account_not_found(self):
        """authenticate_account returns error result for missing account."""
        from backend.services.account_auth_manager import AccountAuthManager

        manager = AccountAuthManager()
        mock_db = AsyncMock()

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_db.execute = AsyncMock(return_value=mock_result)

        result = await manager.authenticate_account("missing-uuid", mock_db)
        assert result.success is False
        assert "not found" in result.error_message.lower()

    @pytest.mark.asyncio
    async def test_authenticate_all_active_parallel(self):
        """authenticate_all_active runs all accounts in parallel."""
        from backend.services.account_auth_manager import AccountAuthManager

        manager = AccountAuthManager()
        mock_db = AsyncMock()

        account1 = self._make_mock_account(
            id="uuid-1",
            account_name="account_1",
            refresh_token_encrypted=self.cm.encrypt_credential("token1"),
        )
        account2 = self._make_mock_account(
            id="uuid-2",
            account_name="account_2",
            refresh_token_encrypted=self.cm.encrypt_credential("token2"),
        )

        # First call returns list of accounts, subsequent calls return individual accounts
        list_result = MagicMock()
        list_result.scalars.return_value.all.return_value = [account1, account2]

        single_result1 = MagicMock()
        single_result1.scalar_one_or_none.return_value = account1
        single_result2 = MagicMock()
        single_result2.scalar_one_or_none.return_value = account2

        mock_db.execute = AsyncMock(
            side_effect=[list_result, single_result1, single_result2]
        )
        mock_db.commit = AsyncMock()

        mock_auth_result = AuthResult(
            success=True,
            access_token="token",
            broker=BrokerName.FYERS,
            attempts=1,
        )

        # _safe_authenticate now creates its own DB session via get_async_session
        def _make_session_ctx():
            """Return an async context manager yielding a mock session."""
            mock_session = AsyncMock()
            single_result = MagicMock()
            single_result.scalar_one_or_none.return_value = account1  # will be overridden by side_effect
            mock_session.execute = AsyncMock(return_value=single_result)
            mock_session.commit = AsyncMock()

            class _Ctx:
                async def __aenter__(self_ctx):
                    return mock_session
                async def __aexit__(self_ctx, *a):
                    pass

            return _Ctx()

        # Each parallel task creates its own session; first returns account1, second account2
        session_results = iter([account1, account2])

        def _make_session_ctx_with_account():
            acct = next(session_results)
            mock_session = AsyncMock()
            sr = MagicMock()
            sr.scalar_one_or_none.return_value = acct
            mock_session.execute = AsyncMock(return_value=sr)
            mock_session.commit = AsyncMock()

            class _Ctx:
                async def __aenter__(self_ctx):
                    return mock_session
                async def __aexit__(self_ctx, *a):
                    pass

            return _Ctx()

        with patch(
            "backend.services.account_auth_manager.FyersAuthManager"
        ) as MockFyers, patch(
            "backend.services.account_auth_manager.get_settings"
        ) as mock_settings, patch(
            "backend.services.account_auth_manager.CredentialManager"
        ) as MockCM, patch(
            "backend.database.get_async_session",
            side_effect=_make_session_ctx_with_account,
        ):
            mock_settings.return_value.fernet_key = self.fernet_key
            mock_settings.return_value.fyers_redirect_url = "http://localhost:8000/callback"
            MockCM.return_value = self.cm

            mock_fyers_instance = AsyncMock()
            mock_fyers_instance.authenticate = AsyncMock(return_value=mock_auth_result)
            mock_fyers_instance._refresh_token = "new_refresh"
            MockFyers.from_account.return_value = mock_fyers_instance

            results = await manager.authenticate_all_active(mock_db)

        assert len(results) == 2
        assert all(r.success for r in results.values())

    @pytest.mark.asyncio
    async def test_authenticate_all_error_isolation(self):
        """One account failure does NOT block other accounts."""
        from backend.services.account_auth_manager import AccountAuthManager

        manager = AccountAuthManager()
        mock_db = AsyncMock()

        account1 = self._make_mock_account(
            id="uuid-1",
            account_name="good_account",
            refresh_token_encrypted=self.cm.encrypt_credential("token1"),
        )
        account2 = self._make_mock_account(
            id="uuid-2",
            account_name="bad_account",
            refresh_token_encrypted=self.cm.encrypt_credential("token2"),
        )

        list_result = MagicMock()
        list_result.scalars.return_value.all.return_value = [account1, account2]

        single_result1 = MagicMock()
        single_result1.scalar_one_or_none.return_value = account1
        single_result2 = MagicMock()
        single_result2.scalar_one_or_none.return_value = account2

        mock_db.execute = AsyncMock(
            side_effect=[list_result, single_result1, single_result2]
        )
        mock_db.commit = AsyncMock()

        success_result = AuthResult(
            success=True, access_token="good_token", broker=BrokerName.FYERS
        )

        call_count = 0

        async def auth_side_effect(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return success_result
            raise AuthenticationError(BrokerName.FYERS, "fail", attempts=3)

        def _make_session_ctx():
            mock_session = AsyncMock()
            sr = MagicMock()
            # Return whichever account — the auth side_effect controls success/failure
            sr.scalar_one_or_none.return_value = account1
            mock_session.execute = AsyncMock(return_value=sr)
            mock_session.commit = AsyncMock()

            class _Ctx:
                async def __aenter__(self_ctx):
                    return mock_session
                async def __aexit__(self_ctx, *a):
                    pass

            return _Ctx()

        with patch(
            "backend.services.account_auth_manager.FyersAuthManager"
        ) as MockFyers, patch(
            "backend.services.account_auth_manager.get_settings"
        ) as mock_settings, patch(
            "backend.services.account_auth_manager.CredentialManager"
        ) as MockCM, patch(
            "backend.database.get_async_session",
            side_effect=lambda: _make_session_ctx(),
        ):
            mock_settings.return_value.fernet_key = self.fernet_key
            mock_settings.return_value.fyers_redirect_url = "http://localhost:8000/callback"
            MockCM.return_value = self.cm

            mock_fyers_instance = AsyncMock()
            mock_fyers_instance.authenticate = AsyncMock(side_effect=auth_side_effect)
            mock_fyers_instance._refresh_token = "refresh"
            MockFyers.from_account.return_value = mock_fyers_instance

            results = await manager.authenticate_all_active(mock_db)

        # Both accounts should have results — neither was blocked
        assert len(results) == 2
        success_count = sum(1 for r in results.values() if r.success)
        failure_count = sum(1 for r in results.values() if not r.success)
        assert success_count >= 1  # At least one should succeed
        assert success_count + failure_count == 2  # Both attempted

    def test_get_access_token_returns_none_when_not_authenticated(self):
        """get_access_token returns None for unknown account."""
        from backend.services.account_auth_manager import AccountAuthManager

        manager = AccountAuthManager()
        assert manager.get_access_token("unknown-uuid") is None

    def test_is_authenticated_false_for_unknown(self):
        """is_authenticated returns False for unknown account."""
        from backend.services.account_auth_manager import AccountAuthManager

        manager = AccountAuthManager()
        assert manager.is_authenticated("unknown-uuid") is False

    @pytest.mark.asyncio
    async def test_disconnect_account(self):
        """disconnect_account clears tokens and sets auth_status='disconnected'."""
        from backend.services.account_auth_manager import AccountAuthManager

        manager = AccountAuthManager()
        mock_db = AsyncMock()

        account = self._make_mock_account(
            id="disc-uuid",
            auth_status="connected",
            refresh_token_encrypted=self.cm.encrypt_credential("some_token"),
        )

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = account
        mock_db.execute = AsyncMock(return_value=mock_result)
        mock_db.commit = AsyncMock()

        # Pre-populate manager state
        mock_fyers = MagicMock()
        manager._managers["disc-uuid"] = mock_fyers

        await manager.disconnect_account("disc-uuid", mock_db)

        assert "disc-uuid" not in manager._managers
        assert account.auth_status == "disconnected"
        assert account.refresh_token_encrypted == ""

    @pytest.mark.asyncio
    async def test_authenticate_stores_refresh_token(self):
        """On success, refresh token is encrypted and stored in DB."""
        from backend.services.account_auth_manager import AccountAuthManager

        manager = AccountAuthManager()
        mock_db = AsyncMock()

        account = self._make_mock_account(
            refresh_token_encrypted=self.cm.encrypt_credential("old_refresh"),
        )

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = account
        mock_db.execute = AsyncMock(return_value=mock_result)
        mock_db.commit = AsyncMock()

        mock_auth_result = AuthResult(
            success=True,
            access_token="access_token",
            broker=BrokerName.FYERS,
            attempts=1,
        )

        with patch(
            "backend.services.account_auth_manager.FyersAuthManager"
        ) as MockFyers, patch(
            "backend.services.account_auth_manager.get_settings"
        ) as mock_settings, patch(
            "backend.services.account_auth_manager.CredentialManager"
        ) as MockCM:
            mock_settings.return_value.fernet_key = self.fernet_key
            mock_settings.return_value.fyers_redirect_url = "http://localhost:8000/callback"
            MockCM.return_value = self.cm

            mock_fyers_instance = AsyncMock()
            mock_fyers_instance.authenticate = AsyncMock(return_value=mock_auth_result)
            mock_fyers_instance._refresh_token = "new_refresh_token"
            mock_fyers_instance.is_authenticated.return_value = True
            mock_fyers_instance.get_access_token.return_value = "access_token"
            MockFyers.from_account.return_value = mock_fyers_instance

            result = await manager.authenticate_account("account-uuid-1", mock_db)

        assert result.success is True
        # refresh_token_encrypted should have been updated (non-empty)
        assert account.refresh_token_encrypted != ""


# ============================================================================
# Singleton Pattern Tests
# ============================================================================


class TestAccountAuthManagerSingleton:
    """Test the get_account_auth_manager singleton."""

    def test_singleton_returns_same_instance(self):
        """get_account_auth_manager returns the same instance."""
        from backend.services.account_auth_manager import get_account_auth_manager

        mgr1 = get_account_auth_manager()
        mgr2 = get_account_auth_manager()
        assert mgr1 is mgr2

    def test_singleton_is_account_auth_manager(self):
        """Singleton is an AccountAuthManager instance."""
        from backend.services.account_auth_manager import (
            AccountAuthManager,
            get_account_auth_manager,
        )

        mgr = get_account_auth_manager()
        assert isinstance(mgr, AccountAuthManager)


# ============================================================================
# Retry & Backoff Tests
# ============================================================================


class TestRetryBehavior:
    """Test retry with exponential backoff (AC: #5)."""

    def test_retry_decorator_exists(self):
        """FyersAuthManager._authenticate_with_refresh_token has @retry decorator."""
        from backend.services.fyers_client import FyersAuthManager

        method = FyersAuthManager._authenticate_with_refresh_token
        # tenacity wraps the method with retry_with attribute
        assert hasattr(method, "retry")

    def test_retry_stop_after_max_attempts(self):
        """Retry stops after configured max attempts."""
        from backend.services.fyers_client import FyersAuthManager
        from tenacity import stop_after_attempt

        method = FyersAuthManager._authenticate_with_refresh_token
        stop_config = method.retry.stop
        assert isinstance(stop_config, stop_after_attempt)
        assert stop_config.max_attempt_number == 2

    def test_retry_exponential_backoff(self):
        """Retry uses exponential backoff with multiplier=2."""
        from backend.services.fyers_client import FyersAuthManager
        from tenacity import wait_exponential

        method = FyersAuthManager._authenticate_with_refresh_token
        wait_config = method.retry.wait
        assert isinstance(wait_config, wait_exponential)

    def test_retry_only_on_auth_error(self):
        """Retry only triggers on AuthenticationError (not BrowserAuthRequired)."""
        from backend.services.fyers_client import FyersAuthManager
        from tenacity import retry_if_exception_type

        method = FyersAuthManager._authenticate_with_refresh_token
        retry_config = method.retry.retry
        assert isinstance(retry_config, retry_if_exception_type)


# ============================================================================
# Telegram Alert Tests
# ============================================================================


class TestTelegramAlerts:
    """Test Telegram alerts on auth failure (AC: #6)."""

    def setup_method(self):
        self.fernet_key = Fernet.generate_key().decode()
        self.cm = CredentialManager(self.fernet_key)

    def _make_mock_account(self, **overrides):
        defaults = dict(
            id="alert-uuid",
            account_name="alert_account",
            broker="fyers",
            fyers_app_id="APP",
            api_key_encrypted=self.cm.encrypt_credential("key"),
            api_secret_encrypted=self.cm.encrypt_credential("secret"),
            refresh_token_encrypted=self.cm.encrypt_credential("refresh"),
            fyers_id="",
            totp_secret_encrypted="",
            pin_encrypted="",
            capital_amount=Decimal("100000"),
            is_active=True,
            auth_status="disconnected",
            created_at=datetime(2026, 3, 9, tzinfo=timezone.utc),
            updated_at=datetime(2026, 3, 9, tzinfo=timezone.utc),
        )
        defaults.update(overrides)
        mock = MagicMock()
        for k, v in defaults.items():
            setattr(mock, k, v)
        return mock

    @pytest.mark.asyncio
    async def test_telegram_alert_sent_on_auth_failure(self):
        """Telegram alert is sent when authentication fails after retries."""
        from backend.services.account_auth_manager import AccountAuthManager

        manager = AccountAuthManager()
        mock_db = AsyncMock()

        account = self._make_mock_account()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = account
        mock_db.execute = AsyncMock(return_value=mock_result)
        mock_db.commit = AsyncMock()

        with patch(
            "backend.services.account_auth_manager.FyersAuthManager"
        ) as MockFyers, patch(
            "backend.services.account_auth_manager.get_settings"
        ) as mock_settings, patch(
            "backend.services.account_auth_manager.CredentialManager"
        ) as MockCM, patch(
            "backend.services.notification.TelegramAlerter"
        ) as MockTelegram:
            mock_settings.return_value.fernet_key = self.fernet_key
            mock_settings.return_value.fyers_redirect_url = "http://localhost:8000/callback"
            mock_settings.return_value.telegram_bot_token = "fake_token"
            mock_settings.return_value.telegram_chat_id = "fake_chat_id"
            MockCM.return_value = self.cm

            mock_fyers_instance = AsyncMock()
            mock_fyers_instance.authenticate = AsyncMock(
                side_effect=AuthenticationError(
                    BrokerName.FYERS, "Token expired", attempts=3
                )
            )
            MockFyers.from_account.return_value = mock_fyers_instance

            mock_alerter = AsyncMock()
            MockTelegram.return_value = mock_alerter

            result = await manager.authenticate_account("alert-uuid", mock_db)

        assert result.success is False
        # Verify Telegram alert was sent
        mock_alerter.send_alert.assert_called_once()
        call_args = mock_alerter.send_alert.call_args[0][0]
        assert "alert_account" in call_args

    @pytest.mark.asyncio
    async def test_no_telegram_alert_on_success(self):
        """No Telegram alert when authentication succeeds."""
        from backend.services.account_auth_manager import AccountAuthManager

        manager = AccountAuthManager()
        mock_db = AsyncMock()

        account = self._make_mock_account()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = account
        mock_db.execute = AsyncMock(return_value=mock_result)
        mock_db.commit = AsyncMock()

        mock_auth_result = AuthResult(
            success=True, access_token="token", broker=BrokerName.FYERS
        )

        with patch(
            "backend.services.account_auth_manager.FyersAuthManager"
        ) as MockFyers, patch(
            "backend.services.account_auth_manager.get_settings"
        ) as mock_settings, patch(
            "backend.services.account_auth_manager.CredentialManager"
        ) as MockCM, patch(
            "backend.services.notification.TelegramAlerter"
        ) as MockTelegram:
            mock_settings.return_value.fernet_key = self.fernet_key
            mock_settings.return_value.fyers_redirect_url = "http://localhost:8000/callback"
            MockCM.return_value = self.cm

            mock_fyers_instance = AsyncMock()
            mock_fyers_instance.authenticate = AsyncMock(return_value=mock_auth_result)
            mock_fyers_instance._refresh_token = "refresh"
            MockFyers.from_account.return_value = mock_fyers_instance

            result = await manager.authenticate_account("alert-uuid", mock_db)

        assert result.success is True
        MockTelegram.assert_not_called()


# ============================================================================
# API Endpoint Tests
# ============================================================================


class TestAccountAuthAPI:
    """Test per-account auth API endpoints."""

    def test_connect_requires_auth(self):
        """POST /accounts/{id}/auth/connect without token returns 403."""
        from fastapi.testclient import TestClient
        from backend.main import app

        client = TestClient(app)
        response = client.post("/api/v1/accounts/some-uuid/auth/connect")
        assert response.status_code in (401, 403)

    def test_callback_requires_auth(self):
        """POST /accounts/{id}/auth/callback without token returns 403."""
        from fastapi.testclient import TestClient
        from backend.main import app

        client = TestClient(app)
        response = client.post(
            "/api/v1/accounts/some-uuid/auth/callback",
            json={"auth_code": "test"},
        )
        assert response.status_code in (401, 403)

    def test_disconnect_requires_auth(self):
        """POST /accounts/{id}/auth/disconnect without token returns 403."""
        from fastapi.testclient import TestClient
        from backend.main import app

        client = TestClient(app)
        response = client.post("/api/v1/accounts/some-uuid/auth/disconnect")
        assert response.status_code in (401, 403)

    def test_status_requires_auth(self):
        """GET /accounts/{id}/auth/status without token returns 403."""
        from fastapi.testclient import TestClient
        from backend.main import app

        client = TestClient(app)
        response = client.get("/api/v1/accounts/some-uuid/auth/status")
        assert response.status_code in (401, 403)

    def test_connect_all_requires_auth(self):
        """POST /auth/connect-all without token returns 403."""
        from fastapi.testclient import TestClient
        from backend.main import app

        client = TestClient(app)
        response = client.post("/api/v1/auth/connect-all")
        assert response.status_code in (401, 403)


class TestAccountAuthAPICRUD:
    """Test auth API endpoints with mocked dependencies."""

    def setup_method(self):
        """Set up test client with mocked dependencies."""
        from backend.main import app
        from backend.api.dependencies import get_current_user, get_db

        self.mock_db = AsyncMock()
        self.mock_db.add = MagicMock()
        self.fernet_key = Fernet.generate_key().decode()
        self.cm = CredentialManager(self.fernet_key)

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

    def _mock_account(self, **overrides):
        """Create a mock Account with all required attributes."""
        from datetime import datetime, timezone

        defaults = dict(
            id="test-uuid-123",
            account_name="test_account",
            broker="fyers",
            fyers_app_id="APP123",
            api_key_encrypted="",
            api_secret_encrypted="",
            refresh_token_encrypted="",
            fyers_id="",
            totp_secret_encrypted="",
            pin_encrypted="",
            capital_amount=Decimal("100000"),
            is_active=True,
            auth_status="disconnected",
            created_at=datetime(2026, 3, 9, tzinfo=timezone.utc),
            updated_at=datetime(2026, 3, 9, tzinfo=timezone.utc),
        )
        defaults.update(overrides)
        mock = MagicMock()
        for k, v in defaults.items():
            setattr(mock, k, v)
        return mock

    def test_connect_account_not_found_404(self):
        """POST /accounts/{id}/auth/connect returns 404 for missing account."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.post("/api/v1/accounts/bad-uuid/auth/connect")
        assert response.status_code == 404

    def test_disconnect_account_not_found_404(self):
        """POST /accounts/{id}/auth/disconnect returns 404 for missing account."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.post("/api/v1/accounts/bad-uuid/auth/disconnect")
        assert response.status_code == 404

    def test_status_account_not_found_404(self):
        """GET /accounts/{id}/auth/status returns 404 for missing account."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.get("/api/v1/accounts/bad-uuid/auth/status")
        assert response.status_code == 404

    def test_callback_account_not_found_404(self):
        """POST /accounts/{id}/auth/callback returns 404 for missing account."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.post(
            "/api/v1/accounts/bad-uuid/auth/callback",
            json={"auth_code": "test_code"},
        )
        assert response.status_code == 404

    def test_auth_status_success(self):
        """GET /accounts/{id}/auth/status returns status for existing account."""
        account = self._mock_account(
            auth_status="connected",
            refresh_token_encrypted="encrypted_data",
        )
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = account
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.get("/api/v1/accounts/test-uuid-123/auth/status")
        assert response.status_code == 200
        data = response.json()
        assert data["auth_status"] == "connected"
        assert data["has_refresh_token"] is True
        assert data["account_name"] == "test_account"

    def test_disconnect_success(self):
        """POST /accounts/{id}/auth/disconnect succeeds for existing account."""
        account = self._mock_account(auth_status="connected")

        # First execute: route's own lookup; Second execute: disconnect_account's lookup
        mock_result1 = MagicMock()
        mock_result1.scalar_one_or_none.return_value = account
        mock_result2 = MagicMock()
        mock_result2.scalar_one_or_none.return_value = account
        self.mock_db.execute = AsyncMock(side_effect=[mock_result1, mock_result2])
        self.mock_db.commit = AsyncMock()

        response = self.client.post("/api/v1/accounts/test-uuid-123/auth/disconnect")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "disconnected"

    def test_connect_all_empty(self):
        """POST /auth/connect-all with no active accounts returns empty results."""
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.post("/api/v1/auth/connect-all")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 0
        assert data["connected"] == 0

    def test_callback_empty_auth_code_rejected(self):
        """POST /accounts/{id}/auth/callback with empty auth_code returns 422."""
        response = self.client.post(
            "/api/v1/accounts/test-uuid/auth/callback",
            json={"auth_code": ""},
        )
        assert response.status_code == 422

    def test_account_auth_router_registered(self):
        """Account auth endpoints are registered in the FastAPI app."""
        from backend.main import app

        paths = {r.path for r in app.routes if hasattr(r, "path")}
        assert "/api/v1/accounts/{account_id}/auth/connect" in paths
        assert "/api/v1/accounts/{account_id}/auth/callback" in paths
        assert "/api/v1/accounts/{account_id}/auth/disconnect" in paths
        assert "/api/v1/accounts/{account_id}/auth/status" in paths
        assert "/api/v1/auth/connect-all" in paths
