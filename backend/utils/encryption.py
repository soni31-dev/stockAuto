"""
Fernet credential encryption utilities.
Encrypts/decrypts broker API credentials for secure storage in PostgreSQL.
"""

import logging
from cryptography.fernet import Fernet, InvalidToken

logger = logging.getLogger(__name__)


class CredentialManager:
    """Encrypt/decrypt broker credentials using Fernet symmetric encryption."""

    def __init__(self, encryption_key: str):
        """
        Initialize with Fernet encryption key from environment variable.

        Args:
            encryption_key: Base64-encoded 32-byte Fernet key (from FERNET_KEY env var)

        Raises:
            ValueError: If encryption_key is empty or invalid
        """
        if not encryption_key:
            raise ValueError("Encryption key cannot be empty")
        try:
            self.cipher = Fernet(encryption_key.encode())
        except Exception as e:
            raise ValueError(f"Invalid Fernet encryption key: {e}")

    def encrypt_credential(self, plaintext: str) -> str:
        """
        Encrypt a credential before storing in database.

        Args:
            plaintext: The raw credential value (API key, secret, etc.)

        Returns:
            Encrypted string safe for TEXT column storage
        """
        if not plaintext:
            raise ValueError("Cannot encrypt empty credential")
        encrypted = self.cipher.encrypt(plaintext.encode())
        return encrypted.decode()

    def decrypt_credential(self, encrypted: str) -> str:
        """
        Decrypt a credential loaded from database.

        Args:
            encrypted: The encrypted credential string from database

        Returns:
            Original plaintext credential

        Raises:
            InvalidToken: If encrypted data is corrupted or wrong key used
        """
        if not encrypted:
            raise ValueError("Cannot decrypt empty credential")
        decrypted = self.cipher.decrypt(encrypted.encode())
        return decrypted.decode()

    @staticmethod
    def generate_key() -> str:
        """Generate a new Fernet encryption key."""
        return Fernet.generate_key().decode()

    @staticmethod
    def mask_credential(credential: str, visible_chars: int = 4) -> str:
        """
        Mask a credential for safe logging.

        Args:
            credential: The credential to mask
            visible_chars: Number of characters to show at start and end

        Returns:
            Masked string like "XYZW***...***ABCD"
        """
        if len(credential) <= visible_chars * 2:
            return "***"
        return f"{credential[:visible_chars]}***...***{credential[-visible_chars:]}"
