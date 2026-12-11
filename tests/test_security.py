"""Tests for security utilities.

Story 16.3: Security Hardening
"""

import pytest

from backend.core.security import CredentialEncryptor, RateLimiter


class TestCredentialEncryptor:
    def test_encrypt_decrypt_roundtrip(self):
        key = CredentialEncryptor.generate_key()
        enc = CredentialEncryptor(key=key)
        plaintext = "my_secret_api_key_12345"
        ciphertext = enc.encrypt(plaintext)
        assert ciphertext != plaintext
        assert enc.decrypt(ciphertext) == plaintext

    def test_different_ciphertexts(self):
        key = CredentialEncryptor.generate_key()
        enc = CredentialEncryptor(key=key)
        c1 = enc.encrypt("secret")
        c2 = enc.encrypt("secret")
        assert c1 != c2  # Fernet uses random IV

    def test_wrong_key_fails(self):
        key1 = CredentialEncryptor.generate_key()
        key2 = CredentialEncryptor.generate_key()
        enc1 = CredentialEncryptor(key=key1)
        enc2 = CredentialEncryptor(key=key2)
        ciphertext = enc1.encrypt("secret")
        with pytest.raises(ValueError, match="Decryption failed"):
            enc2.decrypt(ciphertext)

    def test_generate_key(self):
        key = CredentialEncryptor.generate_key()
        assert isinstance(key, str)
        assert len(key) > 20

    def test_no_key_passthrough(self):
        enc = CredentialEncryptor(key="")
        assert enc.encrypt("plain") == "plain"
        assert enc.decrypt("plain") == "plain"


class TestRateLimiter:
    def test_allows_within_limit(self):
        limiter = RateLimiter(max_requests=5, window_seconds=60)
        for _ in range(5):
            assert limiter.is_allowed("client-1") is True

    def test_blocks_over_limit(self):
        limiter = RateLimiter(max_requests=3, window_seconds=60)
        for _ in range(3):
            limiter.is_allowed("client-1")
        assert limiter.is_allowed("client-1") is False

    def test_different_clients_independent(self):
        limiter = RateLimiter(max_requests=2, window_seconds=60)
        limiter.is_allowed("a")
        limiter.is_allowed("a")
        assert limiter.is_allowed("a") is False
        assert limiter.is_allowed("b") is True

    def test_get_remaining(self):
        limiter = RateLimiter(max_requests=10, window_seconds=60)
        assert limiter.get_remaining("x") == 10
        limiter.is_allowed("x")
        assert limiter.get_remaining("x") == 9


class TestEveryTestGetsAFreshApiLimiter:
    """The 100-a-minute limit used to be shared by the whole test run."""

    @pytest.mark.parametrize("run", [1, 2])
    def test_using_it_up_does_not_affect_the_next_test(self, run):
        from backend.core.security import get_rate_limiter
        limiter = get_rate_limiter()
        assert all(limiter.is_allowed("127.0.0.1") for _ in range(limiter.max_requests))
        assert not limiter.is_allowed("127.0.0.1")
