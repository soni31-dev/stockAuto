"""
FYERS API v3 authentication client.
Handles authentication flow, token management, and retry logic.
"""

import functools
import logging
import asyncio
import time
from datetime import datetime, timezone
from typing import Optional

import requests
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
    OrderResponse,
)
from backend.utils.encryption import CredentialManager

logger = logging.getLogger(__name__)


# Longest to wait for FYERS: (connect, reply) seconds. The SDK sets no limit.
_CALL_TIMEOUT = (5, 15)

# The SDK doesn't raise when the network fails; it returns one of these, with
# code -99 — which is also FYERS' real "order rejected" code.
_SDK_FAILURES = frozenset({"bad request", "invalid input please check your input"})


def _order_accepted(response) -> bool:
    return (isinstance(response, dict) and response.get("s") == "ok"
            and bool(response.get("id")) and response.get("code") != 201)


def _order_refused(response) -> bool:
    """Did FYERS itself definitely say no? (201 means sent, not acknowledged.)"""
    if not isinstance(response, dict) or response.get("s") != "error":
        return False
    code = response.get("code")
    if isinstance(code, int) and code >= 0:    # an HTTP status, e.g. 502
        return code in (400, 401, 403, 429) and _has_own_message(response)
    return _has_own_message(response)


def _has_own_message(response: dict) -> bool:
    return str(response.get("message") or "").strip().lower() not in _SDK_FAILURES | {""}


def _limit_call_time(model) -> None:
    session = getattr(getattr(model, "service", None), "session", None)
    if isinstance(session, requests.Session):
        session.request = functools.partial(session.request, timeout=_CALL_TIMEOUT)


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

    # Every SDK model assigned here — by this class or by AccountAuthManager —
    # is wrapped so all of the account's calls share one FYERS API budget.
    # See backend/services/fyers_rate_limiter.py.
    @property
    def _fyers_model(self):
        return self.__dict__.get("_fyers_model_wrapped")

    @_fyers_model.setter
    def _fyers_model(self, model) -> None:
        from backend.services.fyers_rate_limiter import get_limiter, wrap_fyers_model
        _limit_call_time(model)
        self.__dict__["_fyers_model_wrapped"] = wrap_fyers_model(
            model, get_limiter(self._app_id)
        )

    @property
    def broker_name(self) -> BrokerName:
        return BrokerName.FYERS

    @classmethod
    def from_account(
        cls,
        account,
        credential_manager: CredentialManager,
        redirect_url: str = "http://localhost:8000/api/auth/fyers/callback",
    ) -> "FyersAuthManager":
        """
        Create FyersAuthManager from an Account ORM instance.

        Uses fyers_app_id directly (plain text) and decrypts api_secret_encrypted.
        If refresh_token_encrypted is non-empty, decrypts and stores it.

        Args:
            account: Account ORM model instance
            credential_manager: CredentialManager for decrypting encrypted fields
            redirect_url: OAuth redirect URL
        """
        app_id = account.fyers_app_id
        secret_key = credential_manager.decrypt_credential(
            account.api_secret_encrypted
        )
        instance = cls(
            app_id=app_id,
            secret_key=secret_key,
            redirect_url=redirect_url,
            credential_manager=credential_manager,
        )
        if account.refresh_token_encrypted:
            refresh_token = credential_manager.decrypt_credential(
                account.refresh_token_encrypted
            )
            instance.set_refresh_token(refresh_token)
        return instance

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

    async def authenticate(self, account_id: str = "") -> AuthResult:
        """
        Authenticate with FYERS API v3.

        For first-time setup, raises BrowserAuthRequired with OAuth URL.
        For daily auto-auth, uses refresh token if available.

        Args:
            account_id: Account ID passed as state in OAuth flow for callback routing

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
            auth_url = self.generate_auth_url(state=account_id)
            raise BrowserAuthRequired(BrokerName.FYERS, auth_url)

        return await self._authenticate_with_refresh_token(fyersModel)

    @retry(
        stop=stop_after_attempt(2),
        wait=wait_exponential(multiplier=5, min=5, max=15),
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

            logger.info(
                "Refresh token: length=%d",
                len(self._refresh_token),
            )
            session.set_token(self._refresh_token)
            token_response = session.generate_token()

            logger.info(
                "FYERS refresh auth response: keys=%s, status=%s, message=%s",
                list(token_response.keys()) if isinstance(token_response, dict) else "N/A",
                token_response.get("s") if isinstance(token_response, dict) else "N/A",
                token_response.get("message", "") if isinstance(token_response, dict) else str(token_response),
            )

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

    def generate_auth_url(self, state: str = "") -> str:
        """
        Generate the FYERS OAuth URL for first-time browser authentication.

        Args:
            state: Optional state parameter (e.g. account_id) passed through OAuth flow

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
                state=state or None,
            )
            return session.generate_authcode()
        except ImportError:
            raise AuthenticationError(
                BrokerName.FYERS,
                "fyers_apiv3 package not installed",
                attempts=0,
            )

    async def place_order(self, order_data: dict) -> OrderResponse:
        """Send an order to FYERS. Exactly one attempt.

        Never retries: if the connection drops, FYERS may already have the
        order. That outcome comes back with ``unknown=True``; use
        backend/services/orders.py, which checks before sending again.

        Raises:
            AuthenticationError: When not authenticated (_fyers_model is None).
        """
        if self._fyers_model is None:
            raise AuthenticationError(
                BrokerName.FYERS,
                "Not authenticated — call authenticate() first",
                attempts=0,
            )

        logger.info("FYERS place_order: symbol=%s, qty=%s, side=%s, tag=%s",
                    order_data.get("symbol", ""), order_data.get("qty", ""),
                    order_data.get("side", ""), order_data.get("orderTag", ""))
        try:
            # In a thread: a slow reply must not freeze everything else.
            response = await asyncio.to_thread(self._fyers_model.place_order, data=order_data)
        except AuthenticationError:
            raise
        except Exception as e:
            logger.error("FYERS place_order: no answer: %s", e)
            return OrderResponse(status="unknown", message=str(e), unknown=True)

        message = (response.get("message", "Order failed")
                   if isinstance(response, dict) else str(response))
        if _order_accepted(response):
            return OrderResponse(
                order_id=str(response["id"]), status="ok", message=message, success=True)
        if _order_refused(response):
            logger.warning("FYERS place_order refused: %s", message)
            return OrderResponse(status="error", message=message)
        logger.error("FYERS place_order: unclear answer: %s", message)
        return OrderResponse(status="unknown", message=message, unknown=True)

    async def modify_order(self, order_data: dict) -> OrderResponse:
        """Modify an existing order via FYERS API.

        Retries up to 2 times on failure before returning a failed OrderResponse.

        Args:
            order_data: Dict with FYERS modify params (id, type, stopPrice).

        Returns:
            OrderResponse with status.

        Raises:
            AuthenticationError: When not authenticated (_fyers_model is None).
        """
        if self._fyers_model is None:
            raise AuthenticationError(
                BrokerName.FYERS,
                "Not authenticated — call authenticate() first",
                attempts=0,
            )

        max_attempts = 3  # 1 initial + 2 retries
        last_error = ""

        for attempt in range(1, max_attempts + 1):
            try:
                logger.info(
                    "FYERS modify_order attempt %d: order_id=%s, stopPrice=%s",
                    attempt,
                    order_data.get("id", ""),
                    order_data.get("stopPrice", ""),
                )
                response = self._fyers_model.update_order(data=order_data)
                if isinstance(response, dict) and response.get("s") == "ok":
                    return OrderResponse(
                        order_id=str(response.get("id", order_data.get("id", ""))),
                        status="ok",
                        message=response.get("message", "Order modified"),
                        success=True,
                    )
                else:
                    last_error = (
                        response.get("message", "Modify failed")
                        if isinstance(response, dict)
                        else str(response)
                    )
                    logger.warning(
                        "FYERS modify_order attempt %d failed: %s",
                        attempt,
                        last_error,
                    )
                    # API returned error (not exception) — don't retry
                    return OrderResponse(
                        order_id=order_data.get("id", ""),
                        status="error",
                        message=last_error,
                        success=False,
                    )
            except AuthenticationError:
                raise
            except Exception as e:
                last_error = str(e)
                logger.warning(
                    "FYERS modify_order attempt %d exception: %s",
                    attempt,
                    last_error,
                )
                if attempt < max_attempts:
                    continue

        return OrderResponse(
            order_id=order_data.get("id", ""),
            status="error",
            message=last_error,
            success=False,
        )

    async def exit_positions(self) -> OrderResponse:
        """Exit all open positions at market price via FYERS API.

        One attempt: after a dropped connection the first request may already
        be closing positions, and a second could open the opposite side.

        Returns:
            OrderResponse with status.

        Raises:
            AuthenticationError: When not authenticated (_fyers_model is None).
        """
        if self._fyers_model is None:
            raise AuthenticationError(
                BrokerName.FYERS,
                "Not authenticated — call authenticate() first",
                attempts=0,
            )

        max_attempts = 1
        last_error = ""

        for attempt in range(1, max_attempts + 1):
            try:
                logger.info("FYERS exit_positions attempt %d", attempt)
                response = self._fyers_model.exit_positions()
                if isinstance(response, dict) and response.get("s") == "ok":
                    return OrderResponse(
                        order_id="",
                        status="ok",
                        message=response.get("message", "All positions closed"),
                        success=True,
                    )
                else:
                    last_error = (
                        response.get("message", "Exit failed")
                        if isinstance(response, dict)
                        else str(response)
                    )
                    logger.warning(
                        "FYERS exit_positions attempt %d failed: %s",
                        attempt,
                        last_error,
                    )
                    # API returned error (not exception) — don't retry
                    return OrderResponse(
                        order_id="",
                        status="error",
                        message=last_error,
                        success=False,
                    )
            except AuthenticationError:
                raise
            except Exception as e:
                last_error = str(e)
                logger.warning(
                    "FYERS exit_positions attempt %d exception: %s",
                    attempt,
                    last_error,
                )
                if attempt < max_attempts:
                    continue

        return OrderResponse(
            order_id="",
            status="error",
            message=last_error,
            success=False,
        )

    async def cancel_order(self, order_id: str) -> OrderResponse:
        """Cancel a specific order via FYERS API.

        Single attempt only — cancels are idempotent.

        Args:
            order_id: The FYERS order ID to cancel.

        Returns:
            OrderResponse with status.

        Raises:
            AuthenticationError: When not authenticated (_fyers_model is None).
        """
        if self._fyers_model is None:
            raise AuthenticationError(
                BrokerName.FYERS,
                "Not authenticated — call authenticate() first",
                attempts=0,
            )

        try:
            logger.info("FYERS cancel_order: order_id=%s", order_id)
            response = self._fyers_model.cancel_order(data={"id": order_id})
            if isinstance(response, dict) and response.get("s") == "ok":
                return OrderResponse(
                    order_id=order_id,
                    status="ok",
                    message=response.get("message", "Order cancelled"),
                    success=True,
                )
            else:
                error_msg = (
                    response.get("message", "Cancel failed")
                    if isinstance(response, dict)
                    else str(response)
                )
                return OrderResponse(
                    order_id=order_id,
                    status="error",
                    message=error_msg,
                    success=False,
                )
        except AuthenticationError:
            raise
        except Exception as e:
            logger.error("FYERS cancel_order error: %s", str(e))
            return OrderResponse(
                order_id=order_id,
                status="error",
                message=str(e),
                success=False,
            )

    def ensure_sl_placed(
        self,
        account_access_token: str,
        symbol: str,
        expected_sl_type: str = "SL",
    ) -> bool:
        """Check whether a stop-loss order exists for *symbol* in the orderbook.

        This is a post-placement safety check: after placing a trade + SL,
        callers can verify the SL actually appeared in the orderbook.

        Args:
            account_access_token: FYERS access token (currently unused;
                the method uses the already-initialised ``_fyers_model``).
            symbol: Trading symbol to look for (e.g. ``NSE:RELIANCE-EQ``).
            expected_sl_type: Order type string to match (default ``"SL"``).

        Returns:
            ``True`` if at least one open order for *symbol* has a type
            matching *expected_sl_type*; ``False`` otherwise.
        """
        if self._fyers_model is None:
            logger.warning("ensure_sl_placed: _fyers_model is None — not authenticated")
            return False

        try:
            response = self._fyers_model.orderbook()
            if not isinstance(response, dict) or response.get("s") != "ok":
                logger.warning(
                    "ensure_sl_placed: orderbook call failed: %s",
                    response.get("message", response) if isinstance(response, dict) else response,
                )
                return False

            orders = response.get("orderBook", [])
            for order in orders:
                if (
                    order.get("symbol") == symbol
                    and order.get("type") == expected_sl_type
                    and order.get("status") in (None, 6, "6", "pending", "open")
                ):
                    logger.info(
                        "ensure_sl_placed: SL order found for %s (order_id=%s)",
                        symbol,
                        order.get("id", ""),
                    )
                    return True

            logger.warning(
                "ensure_sl_placed: NO %s order found for %s in orderbook (%d orders checked)",
                expected_sl_type,
                symbol,
                len(orders),
            )
            return False

        except Exception as exc:
            logger.warning("ensure_sl_placed error: %s", exc)
            return False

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

            # Log full response to understand what FYERS returns
            response_keys = list(token_response.keys()) if isinstance(token_response, dict) else []
            has_refresh = "refresh_token" in response_keys
            logger.info(
                "FYERS generate_token response keys=%s, has_refresh_token=%s, status=%s",
                response_keys,
                has_refresh,
                token_response.get("s") if isinstance(token_response, dict) else "N/A",
            )
            if has_refresh:
                rt = token_response["refresh_token"]
                logger.info("FYERS refresh_token received: length=%d", len(rt))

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
