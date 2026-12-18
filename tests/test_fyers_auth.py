"""
FYERS API Authentication Tests.
Tests credential encryption, auth manager, retry logic, and token management.
"""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, timezone, timedelta

from backend.utils.encryption import CredentialManager
from backend.services.broker_api import (
    AuthenticationError,
    AuthResult,
    BrokerName,
    BrowserAuthRequired,
)
from backend.services.fyers_client import FyersAuthManager


# === CredentialManager Tests ===


class TestCredentialManager:
    """Tests for Fernet credential encryption/decryption."""

    def test_encrypt_decrypt_roundtrip(self):
        """Encrypt then decrypt returns original value."""
        key = CredentialManager.generate_key()
        cm = CredentialManager(key)
        original = "MY_FYERS_API_KEY_12345"

        encrypted = cm.encrypt_credential(original)
        decrypted = cm.decrypt_credential(encrypted)

        assert decrypted == original
        assert encrypted != original

    def test_encrypt_produces_different_ciphertext(self):
        """Same plaintext produces different ciphertext each time (random IV)."""
        key = CredentialManager.generate_key()
        cm = CredentialManager(key)
        plaintext = "MY_SECRET"

        enc1 = cm.encrypt_credential(plaintext)
        enc2 = cm.encrypt_credential(plaintext)

        assert enc1 != enc2
        assert cm.decrypt_credential(enc1) == plaintext
        assert cm.decrypt_credential(enc2) == plaintext

    def test_wrong_key_fails_decryption(self):
        """Decrypting with wrong key raises InvalidToken."""
        from cryptography.fernet import InvalidToken

        key1 = CredentialManager.generate_key()
        key2 = CredentialManager.generate_key()
        cm1 = CredentialManager(key1)
        cm2 = CredentialManager(key2)

        encrypted = cm1.encrypt_credential("test_secret")

        with pytest.raises(InvalidToken):
            cm2.decrypt_credential(encrypted)

    def test_empty_key_raises_error(self):
        """Empty encryption key raises ValueError."""
        with pytest.raises(ValueError, match="cannot be empty"):
            CredentialManager("")

    def test_invalid_key_raises_error(self):
        """Invalid encryption key raises ValueError."""
        with pytest.raises(ValueError, match="Invalid Fernet"):
            CredentialManager("not-a-valid-key")

    def test_encrypt_empty_credential_raises(self):
        """Encrypting empty string raises ValueError."""
        key = CredentialManager.generate_key()
        cm = CredentialManager(key)

        with pytest.raises(ValueError, match="Cannot encrypt empty"):
            cm.encrypt_credential("")

    def test_decrypt_empty_credential_raises(self):
        """Decrypting empty string raises ValueError."""
        key = CredentialManager.generate_key()
        cm = CredentialManager(key)

        with pytest.raises(ValueError, match="Cannot decrypt empty"):
            cm.decrypt_credential("")

    def test_mask_credential(self):
        """Credential masking shows only first/last 4 chars."""
        masked = CredentialManager.mask_credential("ABCDEFGHIJKLMNOP")
        assert masked == "ABCD***...***MNOP"

    def test_mask_short_credential(self):
        """Short credential is fully masked."""
        masked = CredentialManager.mask_credential("AB")
        assert masked == "***"

    def test_generate_key_is_valid(self):
        """Generated key can be used to create a CredentialManager."""
        key = CredentialManager.generate_key()
        cm = CredentialManager(key)
        assert cm is not None


# === FyersAuthManager Tests ===


class TestFyersAuthManager:
    """Tests for FYERS API authentication manager."""

    def test_init_with_valid_credentials(self):
        """FyersAuthManager initializes with valid app_id and secret_key."""
        manager = FyersAuthManager(
            app_id="test_app_id",
            secret_key="test_secret_key",
        )
        assert manager.broker_name == BrokerName.FYERS
        assert not manager.is_authenticated()
        assert manager.get_access_token() is None

    def test_init_empty_app_id_raises(self):
        """Empty app_id raises ValueError."""
        with pytest.raises(ValueError, match="app_id cannot be empty"):
            FyersAuthManager(app_id="", secret_key="secret")

    def test_init_empty_secret_key_raises(self):
        """Empty secret_key raises ValueError."""
        with pytest.raises(ValueError, match="secret_key cannot be empty"):
            FyersAuthManager(app_id="app_id", secret_key="")

    def test_from_encrypted_credentials(self):
        """Create FyersAuthManager from encrypted database credentials."""
        key = CredentialManager.generate_key()
        cm = CredentialManager(key)

        encrypted_app_id = cm.encrypt_credential("my_app_id")
        encrypted_secret = cm.encrypt_credential("my_secret_key")

        manager = FyersAuthManager.from_encrypted_credentials(
            encrypted_app_id=encrypted_app_id,
            encrypted_secret_key=encrypted_secret,
            credential_manager=cm,
        )

        assert manager.broker_name == BrokerName.FYERS
        assert not manager.is_authenticated()

    def test_is_authenticated_false_when_no_token(self):
        """is_authenticated returns False when no token set."""
        manager = FyersAuthManager(app_id="app", secret_key="secret")
        assert not manager.is_authenticated()

    def test_is_authenticated_true_with_recent_token(self):
        """is_authenticated returns True with a recent token."""
        manager = FyersAuthManager(app_id="app", secret_key="secret")
        manager._access_token = "test_token"
        manager._token_timestamp = datetime.now(timezone.utc)
        assert manager.is_authenticated()

    def test_is_authenticated_false_with_expired_token(self):
        """is_authenticated returns False when token is older than 14 hours."""
        manager = FyersAuthManager(app_id="app", secret_key="secret")
        manager._access_token = "test_token"
        manager._token_timestamp = datetime.now(timezone.utc) - timedelta(hours=15)
        assert not manager.is_authenticated()

    def test_get_access_token_returns_none_when_not_authenticated(self):
        """get_access_token returns None when not authenticated."""
        manager = FyersAuthManager(app_id="app", secret_key="secret")
        assert manager.get_access_token() is None

    def test_get_access_token_returns_token_when_authenticated(self):
        """get_access_token returns token when authenticated."""
        manager = FyersAuthManager(app_id="app", secret_key="secret")
        manager._access_token = "valid_token"
        manager._token_timestamp = datetime.now(timezone.utc)
        assert manager.get_access_token() == "valid_token"

    @pytest.mark.asyncio
    async def test_authenticate_without_fyers_sdk_raises(self):
        """authenticate raises AuthenticationError when fyers_apiv3 not installed."""
        manager = FyersAuthManager(app_id="app", secret_key="secret")

        # Temporarily remove fyers_apiv3 from sys.modules to simulate missing package
        import sys
        original = sys.modules.get("fyers_apiv3")
        sys.modules["fyers_apiv3"] = None  # Forces ImportError on import
        try:
            with pytest.raises(AuthenticationError, match="fyers_apiv3 package not installed"):
                await manager.authenticate()
        finally:
            if original is not None:
                sys.modules["fyers_apiv3"] = original
            else:
                sys.modules.pop("fyers_apiv3", None)

    @pytest.mark.asyncio
    async def test_authenticate_raises_browser_auth_when_no_refresh_token(self):
        """authenticate raises BrowserAuthRequired when no refresh token is stored."""
        manager = FyersAuthManager(app_id="test_app", secret_key="test_secret")

        # Mock fyers_apiv3 so import succeeds
        mock_fyersModel = MagicMock()
        mock_session_instance = MagicMock()
        mock_fyersModel.SessionModel.return_value = mock_session_instance
        mock_session_instance.generate_authcode.return_value = "https://api.fyers.in/auth"

        mock_package = MagicMock()
        mock_package.fyersModel = mock_fyersModel

        import sys
        original = sys.modules.get("fyers_apiv3")
        sys.modules["fyers_apiv3"] = mock_package
        try:
            with pytest.raises(BrowserAuthRequired):
                await manager.authenticate()
        finally:
            if original is not None:
                sys.modules["fyers_apiv3"] = original
            else:
                sys.modules.pop("fyers_apiv3", None)

    @pytest.mark.asyncio
    async def test_authenticate_success_with_refresh_token(self):
        """authenticate succeeds with refresh token and mocked FYERS SDK."""
        manager = FyersAuthManager(app_id="test_app", secret_key="test_secret")
        manager.set_refresh_token("stored_refresh_token")

        mock_fyersModel = MagicMock()
        mock_session_instance = MagicMock()
        mock_fyersModel.SessionModel.return_value = mock_session_instance
        mock_session_instance.generate_token.return_value = {
            "s": "ok",
            "access_token": "valid_access_token_xyz",
        }

        mock_package = MagicMock()
        mock_package.fyersModel = mock_fyersModel

        import sys
        original = sys.modules.get("fyers_apiv3")
        sys.modules["fyers_apiv3"] = mock_package
        try:
            result = await manager.authenticate()
        finally:
            if original is not None:
                sys.modules["fyers_apiv3"] = original
            else:
                sys.modules.pop("fyers_apiv3", None)

        assert result.success is True
        assert result.access_token == "valid_access_token_xyz"
        assert result.broker == BrokerName.FYERS
        assert manager.is_authenticated()
        # Verify set_token was called with the refresh token
        mock_session_instance.set_token.assert_called_once_with("stored_refresh_token")

    @pytest.mark.asyncio
    async def test_authenticate_failure_raises_error(self):
        """authenticate raises AuthenticationError on SDK failure."""
        manager = FyersAuthManager(app_id="test_app", secret_key="test_secret")
        manager.set_refresh_token("some_refresh_token")

        mock_fyersModel = MagicMock()
        mock_session_instance = MagicMock()
        mock_fyersModel.SessionModel.return_value = mock_session_instance
        mock_session_instance.generate_token.return_value = {
            "s": "error",
            "message": "Invalid credentials",
        }

        mock_package = MagicMock()
        mock_package.fyersModel = mock_fyersModel

        import sys
        original = sys.modules.get("fyers_apiv3")
        sys.modules["fyers_apiv3"] = mock_package
        try:
            with pytest.raises(AuthenticationError, match="Token generation failed"):
                await manager.authenticate()
        finally:
            if original is not None:
                sys.modules["fyers_apiv3"] = original
            else:
                sys.modules.pop("fyers_apiv3", None)

    @pytest.mark.asyncio
    async def test_validate_token_returns_false_when_no_model(self):
        """validate_token returns False when no fyers model exists."""
        manager = FyersAuthManager(app_id="app", secret_key="secret")
        result = await manager.validate_token()
        assert result is False


# === BrokerAPI Abstraction Tests ===


class TestBrokerAPIAbstraction:
    """Tests for the broker API abstraction layer."""

    def test_auth_result_success(self):
        """AuthResult correctly represents successful auth."""
        result = AuthResult(
            success=True,
            access_token="token_123",
            broker=BrokerName.FYERS,
            attempts=1,
        )
        assert result.success
        assert result.access_token == "token_123"
        assert result.broker == BrokerName.FYERS

    def test_auth_result_failure(self):
        """AuthResult correctly represents failed auth."""
        result = AuthResult(
            success=False,
            error_message="Connection timeout",
            broker=BrokerName.FYERS,
            attempts=3,
        )
        assert not result.success
        assert result.error_message == "Connection timeout"
        assert result.attempts == 3

    def test_authentication_error_includes_broker(self):
        """AuthenticationError includes broker name and attempt count."""
        error = AuthenticationError(BrokerName.FYERS, "Bad credentials", attempts=3)
        assert "FYERS" in str(error)
        assert "3 attempts" in str(error)
        assert error.broker == BrokerName.FYERS

    def test_broker_name_enum(self):
        """BrokerName enum has FYERS and ZERODHA values."""
        assert BrokerName.FYERS.value == "FYERS"
        assert BrokerName.ZERODHA.value == "ZERODHA"

    def test_fyers_manager_implements_broker_api(self):
        """FyersAuthManager properly implements BrokerAPI interface."""
        manager = FyersAuthManager(app_id="app", secret_key="secret")
        assert hasattr(manager, "authenticate")
        assert hasattr(manager, "get_access_token")
        assert hasattr(manager, "is_authenticated")
        assert hasattr(manager, "validate_token")
        assert hasattr(manager, "broker_name")

    def test_browser_auth_required_includes_url(self):
        """BrowserAuthRequired includes broker and auth URL."""
        error = BrowserAuthRequired(BrokerName.FYERS, "https://api.fyers.in/auth")
        assert "FYERS" in str(error)
        assert error.auth_url == "https://api.fyers.in/auth"
        assert error.broker == BrokerName.FYERS

    def test_set_refresh_token(self):
        """set_refresh_token stores token for automated auth."""
        manager = FyersAuthManager(app_id="app", secret_key="secret")
        manager.set_refresh_token("my_refresh_token")
        assert manager._refresh_token == "my_refresh_token"

    def test_set_refresh_token_empty_raises(self):
        """set_refresh_token raises ValueError for empty token."""
        manager = FyersAuthManager(app_id="app", secret_key="secret")
        with pytest.raises(ValueError, match="refresh_token cannot be empty"):
            manager.set_refresh_token("")


# === from_account() Factory Tests ===


class TestFyersFromAccount:
    """Tests for FyersAuthManager.from_account() factory method."""

    def setup_method(self):
        """Set up credential manager and mock account."""
        from cryptography.fernet import Fernet
        self.fernet_key = Fernet.generate_key().decode()
        self.cm = CredentialManager(self.fernet_key)

    def _make_account(self, **overrides):
        """Create a mock Account with all required fields."""
        from backend.models.account import Account
        defaults = dict(
            account_name="test_account",
            fyers_app_id="TEST_APP_ID",
            api_secret_encrypted=self.cm.encrypt_credential("test_secret_key"),
            refresh_token_encrypted="",
        )
        defaults.update(overrides)
        account = Account(**{k: v for k, v in defaults.items() if k in (
            "account_name", "fyers_app_id", "api_secret_encrypted",
            "refresh_token_encrypted",
        )})
        return account

    def test_from_account_basic(self):
        """from_account creates manager with decrypted credentials."""
        account = self._make_account()
        manager = FyersAuthManager.from_account(account, self.cm)
        assert manager.broker_name == BrokerName.FYERS
        assert manager._app_id == "TEST_APP_ID"
        assert manager._secret_key == "test_secret_key"
        assert manager._refresh_token is None
        assert not manager.is_authenticated()

    def test_from_account_with_refresh_token(self):
        """from_account sets refresh token when stored in account."""
        encrypted_refresh = self.cm.encrypt_credential("my_refresh_token")
        account = self._make_account(refresh_token_encrypted=encrypted_refresh)
        manager = FyersAuthManager.from_account(account, self.cm)
        assert manager._refresh_token == "my_refresh_token"

    def test_from_account_empty_refresh_token(self):
        """from_account does not set refresh token when empty."""
        account = self._make_account(refresh_token_encrypted="")
        manager = FyersAuthManager.from_account(account, self.cm)
        assert manager._refresh_token is None

    def test_from_account_empty_app_id_raises(self):
        """from_account raises ValueError when app_id is empty."""
        account = self._make_account(fyers_app_id="")
        with pytest.raises(ValueError, match="app_id cannot be empty"):
            FyersAuthManager.from_account(account, self.cm)

    def test_from_account_empty_secret_raises(self):
        """from_account raises ValueError when api_secret is empty."""
        account = self._make_account(api_secret_encrypted="")
        with pytest.raises((ValueError, Exception)):
            FyersAuthManager.from_account(account, self.cm)

    def test_from_account_fyers_app_id_not_decrypted(self):
        """from_account uses fyers_app_id directly (plain text, NOT encrypted)."""
        account = self._make_account(fyers_app_id="PLAIN_TEXT_APP_ID")
        manager = FyersAuthManager.from_account(account, self.cm)
        assert manager._app_id == "PLAIN_TEXT_APP_ID"


# === Settings Tests ===


class TestSettings:
    """Tests for Pydantic Settings configuration."""

    def test_settings_default_values(self, monkeypatch):
        """Settings has correct default values."""
        from backend.core.config import Settings

        for var in ("DB_HOST", "DB_PORT", "DB_NAME", "ENVIRONMENT"):
            monkeypatch.delenv(var, raising=False)
        settings = Settings(
            _env_file=None,
            db_password="test",
            fernet_key="test_key",
        )
        assert settings.db_host == "localhost"
        assert settings.db_port == 5432
        assert settings.db_name == "stock_automation"
        assert settings.environment == "development"
        assert "fyers" in settings.fyers_redirect_url.lower()
        assert settings.ops_limit == 8

    def test_settings_database_url(self):
        """Settings generates correct database URL."""
        from backend.core.config import Settings

        settings = Settings(
            db_user="user",
            db_password="pass",
            db_host="localhost",
            db_port=5432,
            db_name="testdb",
            fernet_key="key",
        )
        assert settings.database_url == "postgresql+asyncpg://user:pass@localhost:5432/testdb"

    def test_settings_database_url_sync(self):
        """Settings generates correct sync database URL."""
        from backend.core.config import Settings

        settings = Settings(
            db_user="user",
            db_password="pass",
            fernet_key="key",
        )
        assert "postgresql://" in settings.database_url_sync
        assert "+asyncpg" not in settings.database_url_sync

    def test_settings_production_validates_required_fields(self):
        """Settings raises ValueError in production when critical fields are empty."""
        from backend.core.config import Settings

        with pytest.raises(ValueError, match="Required settings missing for production"):
            Settings(
                environment="production",
                db_password="",
                fernet_key="",
                jwt_secret_key="",
            )

    def test_settings_production_passes_with_all_fields(self):
        """Settings passes validation in production with all required fields set."""
        from backend.core.config import Settings

        settings = Settings(
            environment="production",
            db_password="secure_pass",
            fernet_key="secure_key",
            jwt_secret_key="secure_jwt",
            admin_password_hash="$2b$12$test_hash",
        )
        assert settings.environment == "production"
