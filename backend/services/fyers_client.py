"""
FYERS API v3 authentication client.
Handles authentication flow, token management, and retry logic.
"""

import logging
from datetime import datetime, timezone
from typing import Optional

from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
    before_sleep_log,
)

from backend.services.broker_api import (
    AuthenticationError,
    AuthResult,
    BrokerAPI,
    BrokerName,
    BrowserAuthRequired,
)
from backend.utils.encryption import CredentialManager

logger = logging.getLogger(__name__)


class FyersAuthManager(BrokerAPI):
    """
    FYERS API v3 authentication manager.

    Handles:
    - Credential decryption from database
    - Access token generation via fyers_apiv3 SDK
    - Token validation and expiry checking
    - Retry logic with exponential backoff (3 attempts)
    """

    def __init__(
        self,
        app_id: str,
        secret_key: str,
        redirect_url: str = "http://localhost:8000/api/auth/fyers/callback",
        credential_manager: Optional[CredentialManager] = None,
    ):
        """
        Initialize FYERS authentication manager.

        Args:
            app_id: FYERS application ID (client_id)
            secret_key: FYERS secret key
            redirect_url: OAuth redirect URL
            credential_manager: Optional CredentialManager for encrypted credentials
        """
        if not app_id:
            raise ValueError("FYERS app_id cannot be empty")
        if not secret_key:
            raise ValueError("FYERS secret_key cannot be empty")

        self._app_id = app_id
        self._secret_key = secret_key
        self._redirect_url = redirect_url
        self._credential_manager = credential_manager
        self._access_token: Optional[str] = None
        self._token_timestamp: Optional[datetime] = None
        self._refresh_token: Optional[str] = None
        self._fyers_model = None

        logger.info(
            "FyersAuthManager initialized for app_id=%s",
            CredentialManager.mask_credential(app_id) if app_id else "EMPTY",
        )

    @property
    def broker_name(self) -> BrokerName:
        return BrokerName.FYERS

    @classmethod
    def from_encrypted_credentials(
        cls,
        encrypted_app_id: str,
        encrypted_secret_key: str,
        credential_manager: CredentialManager,
        redirect_url: str = "http://localhost:8000/api/auth/fyers/callback",
    ) -> "FyersAuthManager":
        """
        Create FyersAuthManager from encrypted database credentials.

        Args:
            encrypted_app_id: Fernet-encrypted app_id from credentials table
            encrypted_secret_key: Fernet-encrypted secret_key from credentials table
            credential_manager: CredentialManager with FERNET_KEY
            redirect_url: OAuth redirect URL
        """
        app_id = credential_manager.decrypt_credential(encrypted_app_id)
        secret_key = credential_manager.decrypt_credential(encrypted_secret_key)
        return cls(
            app_id=app_id,
            secret_key=secret_key,
            redirect_url=redirect_url,
            credential_manager=credential_manager,
        )

    async def authenticate(self) -> AuthResult:
        """
        Authenticate with FYERS API v3 using a stored auth code.

        For first-time setup, use generate_auth_url() to get the OAuth URL,
        then authenticate_with_auth_code() with the callback code.
        For daily auto-auth, use authenticate_with_refresh_token() if a
        refresh token was stored from a previous session.

        Retries 3 times with exponential backoff (2s, 4s, 8s) on transient errors.

        Returns:
            AuthResult with access token on success

        Raises:
            AuthenticationError: After 3 failed attempts or config errors
            BrowserAuthRequired: When no refresh token is available (not retried)
        """
        try:
            from fyers_apiv3 import fyersModel
        except ImportError:
            raise AuthenticationError(
                BrokerName.FYERS,
                "fyers_apiv3 package not installed. Run: pip install fyers-apiv3",
                attempts=0,
            )

        if not self._refresh_token:
            auth_url = self.generate_auth_url()
            raise BrowserAuthRequired(BrokerName.FYERS, auth_url)

        return await self._authenticate_with_refresh_token(fyersModel)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=2, max=8),
        retry=retry_if_exception_type(AuthenticationError),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True,
    )
    async def _authenticate_with_refresh_token(self, fyersModel) -> AuthResult:
        """Retry-wrapped authentication using refresh token."""

        logger.info("Attempting FYERS authentication via refresh token")

        try:
            session = fyersModel.SessionModel(
                client_id=self._app_id,
                secret_key=self._secret_key,
                redirect_uri=self._redirect_url,
                response_type="code",
                grant_type="authorization_code",
            )

            session.set_token(self._refresh_token)
            token_response = session.generate_token()

            if isinstance(token_response, dict) and token_response.get("s") == "ok":
                self._access_token = token_response.get("access_token")
                self._token_timestamp = datetime.now(timezone.utc)

                # Store new refresh token if provided
                if token_response.get("refresh_token"):
                    self._refresh_token = token_response["refresh_token"]

                self._fyers_model = fyersModel.FyersModel(
                    client_id=self._app_id,
                    is_async=False,
                    token=self._access_token,
                    log_path="",
                )

                logger.info("FYERS authentication successful via refresh token")
                return AuthResult(
                    success=True,
                    access_token=self._access_token,
                    broker=BrokerName.FYERS,
                    attempts=1,
                )
            else:
                error_msg = (
                    token_response.get("message", "Unknown error")
                    if isinstance(token_response, dict)
                    else str(token_response)
                )
                raise AuthenticationError(
                    BrokerName.FYERS,
                    f"Token generation failed: {error_msg}",
                    attempts=1,
                )

        except AuthenticationError:
            raise
        except Exception as e:
            logger.error(
                "FYERS authentication error: %s", str(e), exc_info=True
            )
            raise AuthenticationError(
                BrokerName.FYERS,
                str(e),
                attempts=1,
            )

    def set_refresh_token(self, refresh_token: str) -> None:
        """Store a refresh token for automated daily authentication."""
        if not refresh_token:
            raise ValueError("refresh_token cannot be empty")
        self._refresh_token = refresh_token
        logger.info("Refresh token stored for automated auth")

    def get_access_token(self) -> Optional[str]:
        """Return current valid access token, or None if not authenticated."""
        if self._access_token and self.is_authenticated():
            return self._access_token
        return None

    def is_authenticated(self) -> bool:
        """Check if broker session is currently authenticated and token is valid."""
        if not self._access_token or not self._token_timestamp:
            return False

        # FYERS tokens are valid for one trading day
        now = datetime.now(timezone.utc)
        elapsed = (now - self._token_timestamp).total_seconds()

        # Token valid for ~14 hours (covers 8 AM to 10 PM IST)
        return elapsed < 50400  # 14 hours in seconds

    async def validate_token(self) -> bool:
        """Validate the current access token with FYERS API."""
        if not self._fyers_model:
            return False

        try:
            profile = self._fyers_model.get_profile()
            if isinstance(profile, dict) and profile.get("s") == "ok":
                return True
            return False
        except Exception as e:
            logger.warning("FYERS token validation failed: %s", str(e))
            return False

    def generate_auth_url(self) -> str:
        """
        Generate the FYERS OAuth URL for first-time browser authentication.

        Returns:
            URL string for user to visit in browser
        """
        try:
            from fyers_apiv3 import fyersModel

            session = fyersModel.SessionModel(
                client_id=self._app_id,
                secret_key=self._secret_key,
                redirect_uri=self._redirect_url,
                response_type="code",
                grant_type="authorization_code",
            )
            return session.generate_authcode()
        except ImportError:
            raise AuthenticationError(
                BrokerName.FYERS,
                "fyers_apiv3 package not installed",
                attempts=0,
            )

    async def authenticate_with_auth_code(self, auth_code: str) -> AuthResult:
        """
        Complete authentication using an auth code from browser callback.

        Args:
            auth_code: The authorization code received from FYERS OAuth callback

        Returns:
            AuthResult with access token on success
        """
        try:
            from fyers_apiv3 import fyersModel
        except ImportError:
            raise AuthenticationError(
                BrokerName.FYERS,
                "fyers_apiv3 package not installed",
                attempts=0,
            )

        try:
            session = fyersModel.SessionModel(
                client_id=self._app_id,
                secret_key=self._secret_key,
                redirect_uri=self._redirect_url,
                response_type="code",
                grant_type="authorization_code",
            )
            session.set_token(auth_code)
            token_response = session.generate_token()

            if isinstance(token_response, dict) and token_response.get("s") == "ok":
                self._access_token = token_response.get("access_token")
                self._token_timestamp = datetime.now(timezone.utc)

                # Store refresh token for future automated auth
                if token_response.get("refresh_token"):
                    self._refresh_token = token_response["refresh_token"]

                self._fyers_model = fyersModel.FyersModel(
                    client_id=self._app_id,
                    is_async=False,
                    token=self._access_token,
                    log_path="",
                )

                logger.info("FYERS authentication successful via auth code")
                return AuthResult(
                    success=True,
                    access_token=self._access_token,
                    broker=BrokerName.FYERS,
                    attempts=1,
                )
            else:
                error_msg = (
                    token_response.get("message", "Unknown error")
                    if isinstance(token_response, dict)
                    else str(token_response)
                )
                raise AuthenticationError(
                    BrokerName.FYERS,
                    f"Token generation failed: {error_msg}",
                    attempts=1,
                )
        except AuthenticationError:
            raise
        except Exception as e:
            raise AuthenticationError(
                BrokerName.FYERS,
                str(e),
                attempts=1,
            )
