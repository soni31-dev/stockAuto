"""
Zerodha Kite Connect authentication client.
Handles authentication flow, token management, and retry logic.
Serves as failover broker when FYERS is unavailable.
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


class ZerodhaAuthManager(BrokerAPI):
    """
    Zerodha Kite Connect authentication manager.

    Handles:
    - Credential decryption from database
    - Access token generation via kiteconnect SDK
    - Token validation and expiry checking
    - Retry logic with exponential backoff (3 attempts)

    Purpose: Emergency position management only (failover broker).
    """

    def __init__(
        self,
        api_key: str,
        api_secret: str,
        credential_manager: Optional[CredentialManager] = None,
    ):
        if not api_key:
            raise ValueError("Zerodha api_key cannot be empty")
        if not api_secret:
            raise ValueError("Zerodha api_secret cannot be empty")

        self._api_key = api_key
        self._api_secret = api_secret
        self._credential_manager = credential_manager
        self._access_token: Optional[str] = None
        self._token_timestamp: Optional[datetime] = None
        self._request_token: Optional[str] = None
        self._kite = None

        logger.info(
            "ZerodhaAuthManager initialized for api_key=%s",
            CredentialManager.mask_credential(api_key) if api_key else "EMPTY",
        )

    @property
    def broker_name(self) -> BrokerName:
        return BrokerName.ZERODHA

    @classmethod
    def from_encrypted_credentials(
        cls,
        encrypted_api_key: str,
        encrypted_api_secret: str,
        credential_manager: CredentialManager,
    ) -> "ZerodhaAuthManager":
        """Create ZerodhaAuthManager from encrypted database credentials."""
        api_key = credential_manager.decrypt_credential(encrypted_api_key)
        api_secret = credential_manager.decrypt_credential(encrypted_api_secret)
        return cls(
            api_key=api_key,
            api_secret=api_secret,
            credential_manager=credential_manager,
        )

    async def authenticate(self) -> AuthResult:
        """
        Authenticate with Zerodha Kite Connect.

        Requires a request_token from browser OAuth flow.
        Use generate_login_url() for first-time setup, then
        set_request_token() with the callback token.

        Retries 3 times with exponential backoff (2s, 4s, 8s) on transient errors.

        Raises:
            AuthenticationError: After 3 failed attempts or config errors
            BrowserAuthRequired: When no request token is available
        """
        try:
            from kiteconnect import KiteConnect
        except ImportError:
            raise AuthenticationError(
                BrokerName.ZERODHA,
                "kiteconnect package not installed. Run: pip install kiteconnect",
                attempts=0,
            )

        if not self._request_token:
            login_url = self.generate_login_url()
            raise BrowserAuthRequired(BrokerName.ZERODHA, login_url)

        return await self._authenticate_with_retry(KiteConnect)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=2, max=8),
        retry=retry_if_exception_type(AuthenticationError),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True,
    )
    async def _authenticate_with_retry(self, KiteConnect) -> AuthResult:
        """Retry-wrapped authentication using request token."""

        logger.info("Attempting Zerodha authentication via request token")

        try:
            kite = KiteConnect(api_key=self._api_key)
            data = kite.generate_session(
                self._request_token, api_secret=self._api_secret
            )

            access_token = data.get("access_token") if isinstance(data, dict) else None
            if not access_token:
                error_msg = (
                    data.get("message", "No access_token in response")
                    if isinstance(data, dict)
                    else str(data)
                )
                raise AuthenticationError(
                    BrokerName.ZERODHA,
                    f"Token generation failed: {error_msg}",
                    attempts=1,
                )

            self._access_token = access_token
            self._token_timestamp = datetime.now(timezone.utc)

            kite.set_access_token(self._access_token)
            self._kite = kite

            logger.info("Zerodha authentication successful")
            return AuthResult(
                success=True,
                access_token=self._access_token,
                broker=BrokerName.ZERODHA,
                attempts=1,
            )

        except AuthenticationError:
            raise
        except Exception as e:
            logger.error(
                "Zerodha authentication error: %s", str(e), exc_info=True
            )
            raise AuthenticationError(
                BrokerName.ZERODHA,
                str(e),
                attempts=1,
            )

    def set_request_token(self, request_token: str) -> None:
        """Store a request token from browser OAuth callback."""
        if not request_token:
            raise ValueError("request_token cannot be empty")
        self._request_token = request_token
        logger.info("Request token stored for Zerodha auth")

    def get_access_token(self) -> Optional[str]:
        """Return current valid access token, or None if not authenticated."""
        if self._access_token and self.is_authenticated():
            return self._access_token
        return None

    def is_authenticated(self) -> bool:
        """Check if broker session is currently authenticated and token is valid."""
        if not self._access_token or not self._token_timestamp:
            return False

        now = datetime.now(timezone.utc)
        elapsed = (now - self._token_timestamp).total_seconds()

        # Zerodha tokens valid for one trading day (~14 hours)
        return elapsed < 50400  # 14 hours in seconds

    async def validate_token(self) -> bool:
        """Validate the current access token with Zerodha API."""
        if not self._kite:
            return False

        try:
            profile = self._kite.profile()
            return isinstance(profile, dict) and "user_id" in profile
        except Exception as e:
            logger.warning("Zerodha token validation failed: %s", str(e))
            return False

    def generate_login_url(self) -> str:
        """Generate the Zerodha login URL for browser authentication."""
        try:
            from kiteconnect import KiteConnect

            kite = KiteConnect(api_key=self._api_key)
            return kite.login_url()
        except ImportError:
            raise AuthenticationError(
                BrokerName.ZERODHA,
                "kiteconnect package not installed",
                attempts=0,
            )
