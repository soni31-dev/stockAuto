"""
Encryption Tests
Tests Fernet encryption and decryption for credentials
"""

import pytest
import os
from cryptography.fernet import Fernet, InvalidToken


def test_fernet_key_generation():
    """AC#6: Test Fernet encryption key can be generated."""
    key = Fernet.generate_key()
    assert key is not None
    assert isinstance(key, bytes)
    assert len(key) == 44  # Fernet keys are 44 bytes when base64 encoded


def test_fernet_encryption_decryption():
    """AC#6: Test encryption and decryption workflow."""
    # Generate a key
    key = Fernet.generate_key()
    fernet = Fernet(key)

    # Test data (simulating API credentials)
    original_data = b"FYERS_API_KEY_12345"

    # Encrypt
    encrypted_data = fernet.encrypt(original_data)
    assert encrypted_data != original_data
    assert len(encrypted_data) > len(original_data)

    # Decrypt
    decrypted_data = fernet.decrypt(encrypted_data)
    assert decrypted_data == original_data


def test_fernet_encryption_uniqueness():
    """Test that same plaintext produces different ciphertext each time."""
    key = Fernet.generate_key()
    fernet = Fernet(key)

    plaintext = b"ZERODHA_API_SECRET"

    # Encrypt same data twice
    encrypted1 = fernet.encrypt(plaintext)
    encrypted2 = fernet.encrypt(plaintext)

    # Ciphertexts should be different (due to random IV)
    assert encrypted1 != encrypted2

    # But both should decrypt to same plaintext
    assert fernet.decrypt(encrypted1) == plaintext
    assert fernet.decrypt(encrypted2) == plaintext


def test_invalid_key_raises_error():
    """Test that invalid key raises appropriate error."""
    key = Fernet.generate_key()
    fernet = Fernet(key)

    encrypted = fernet.encrypt(b"test_data")

    # Try to decrypt with wrong key
    wrong_key = Fernet.generate_key()
    wrong_fernet = Fernet(wrong_key)

    with pytest.raises(InvalidToken):
        wrong_fernet.decrypt(encrypted)


def test_tampered_data_raises_error():
    """Test that tampered ciphertext raises error."""
    key = Fernet.generate_key()
    fernet = Fernet(key)

    encrypted = fernet.encrypt(b"test_data")

    # Tamper with encrypted data
    tampered = encrypted[:-1] + b"X"

    with pytest.raises(InvalidToken):
        fernet.decrypt(tampered)


def test_environment_variable_key_format():
    """Test that environment variable contains valid Fernet key."""
    # This test will pass only if FERNET_KEY is set in environment
    fernet_key = os.getenv("FERNET_KEY")

    if fernet_key:
        # Should be able to create Fernet instance
        try:
            fernet = Fernet(fernet_key.encode())
            # Test encryption/decryption
            test_data = b"test"
            encrypted = fernet.encrypt(test_data)
            decrypted = fernet.decrypt(encrypted)
            assert decrypted == test_data
        except Exception as e:
            pytest.fail(f"Invalid FERNET_KEY in environment: {e}")
    else:
        pytest.skip("FERNET_KEY not set in environment")


def test_string_encryption():
    """Test encrypting/decrypting strings (common use case)."""
    key = Fernet.generate_key()
    fernet = Fernet(key)

    # Encrypt a string
    original_string = "my_api_key_12345"
    encrypted = fernet.encrypt(original_string.encode('utf-8'))

    # Decrypt back to string
    decrypted = fernet.decrypt(encrypted).decode('utf-8')

    assert decrypted == original_string
