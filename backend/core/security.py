"""Security utilities: encryption, rate limiting, and credential management.

Story 16.3: Security Hardening (Encryption, SSH, Firewall, SSL)
"""

import logging
import time
from collections import defaultdict
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from backend.core.config import get_settings

logger = logging.getLogger(__name__)


class CredentialEncryptor:
    """Encrypt/decrypt broker credentials using Fernet symmetric encryption."""

    def __init__(self, key: str | None = None):
        if key is None:
            key = get_settings().fernet_key
        if not key:
            logger.warning("No FERNET_KEY configured; encryption disabled")
            self._fernet = None
        else:
            self._fernet = Fernet(key.encode() if isinstance(key, str) else key)

    def encrypt(self, plaintext: str) -> str:
        """Encrypt a plaintext string. Returns base64-encoded ciphertext."""
        if not self._fernet:
            logger.warning("Encryption disabled — returning plaintext")
            return plaintext
        return self._fernet.encrypt(plaintext.encode()).decode()

    def decrypt(self, ciphertext: str) -> str:
        """Decrypt a ciphertext string."""
        if not self._fernet:
            return ciphertext
        try:
            return self._fernet.decrypt(ciphertext.encode()).decode()
        except InvalidToken:
            logger.error("Failed to decrypt credential — invalid token or key")
            raise ValueError("Decryption failed: invalid key or corrupted data")

    @staticmethod
    def generate_key() -> str:
        """Generate a new Fernet encryption key."""
        return Fernet.generate_key().decode()


class RateLimiter:
    """In-memory sliding window rate limiter.

    Used for API endpoint protection (100 requests/minute default).
    Evicts stale client entries to prevent unbounded memory growth.
    """

    MAX_CLIENTS = 10000  # Max tracked clients before forced cleanup

    def __init__(self, max_requests: int = 100, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests: dict[str, list[float]] = defaultdict(list)

    def _cleanup_stale(self, now: float) -> None:
        """Remove clients with no recent requests."""
        cutoff = now - self.window_seconds
        stale_keys = [
            k for k, v in self._requests.items()
            if not v or v[-1] < cutoff
        ]
        for k in stale_keys:
            del self._requests[k]

    def is_allowed(self, client_id: str) -> bool:
        """Check if a request from client_id is within rate limits."""
        now = time.time()
        cutoff = now - self.window_seconds

        # Periodic cleanup to prevent memory leak
        if len(self._requests) > self.MAX_CLIENTS:
            self._cleanup_stale(now)

        # Clean old entries for this client
        self._requests[client_id] = [
            t for t in self._requests[client_id] if t > cutoff
        ]

        if len(self._requests[client_id]) >= self.max_requests:
            return False

        self._requests[client_id].append(now)
        return True

    def get_remaining(self, client_id: str) -> int:
        """Get remaining requests in current window."""
        now = time.time()
        cutoff = now - self.window_seconds
        recent = [t for t in self._requests.get(client_id, []) if t > cutoff]
        return max(0, self.max_requests - len(recent))


# Global rate limiter instance
_rate_limiter = RateLimiter(max_requests=100, window_seconds=60)


def get_rate_limiter() -> RateLimiter:
    return _rate_limiter
