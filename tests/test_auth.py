"""
Auth and security unit tests.
"""

import uuid
import pytest
from datetime import datetime, timezone

from app.core.security import (
    hash_password,
    verify_password,
    create_access_token,
    decode_access_token,
    create_refresh_token,
    hash_refresh_token,
)


class TestPasswordHashing:
    def test_hash_is_not_plaintext(self):
        plain = "super-secret-password"
        hashed = hash_password(plain)
        assert hashed != plain

    def test_verify_correct_password(self):
        plain = "my-password-123!"
        assert verify_password(plain, hash_password(plain)) is True

    def test_reject_wrong_password(self):
        assert verify_password("wrong", hash_password("correct")) is False

    def test_different_hashes_for_same_password(self):
        # bcrypt uses a random salt
        h1 = hash_password("password")
        h2 = hash_password("password")
        assert h1 != h2

    def test_long_password(self):
        long_pw = "x" * 72  # bcrypt max
        assert verify_password(long_pw, hash_password(long_pw)) is True


class TestJWT:
    def _make_token(self, role="member"):
        uid = str(uuid.uuid4())
        wid = str(uuid.uuid4())
        return uid, wid, create_access_token(uid, wid, role)

    def test_decode_valid_token(self):
        uid, wid, token = self._make_token()
        payload = decode_access_token(token)
        assert payload["sub"] == uid
        assert payload["workspace_id"] == wid

    def test_role_preserved(self):
        _, _, token = self._make_token(role="admin")
        payload = decode_access_token(token)
        assert payload["role"] == "admin"

    def test_token_type_is_access(self):
        _, _, token = self._make_token()
        payload = decode_access_token(token)
        assert payload["type"] == "access"

    def test_invalid_token_raises(self):
        with pytest.raises(ValueError):
            decode_access_token("not.a.valid.jwt")

    def test_tampered_token_raises(self):
        _, _, token = self._make_token()
        tampered = token[:-5] + "XXXXX"
        with pytest.raises(ValueError):
            decode_access_token(tampered)

    def test_expiry_field_present(self):
        _, _, token = self._make_token()
        payload = decode_access_token(token)
        assert "exp" in payload
        assert payload["exp"] > datetime.now(timezone.utc).timestamp()


class TestRefreshToken:
    def test_raw_and_hashed_differ(self):
        raw, hashed = create_refresh_token("user-id")
        assert raw != hashed

    def test_hash_is_deterministic(self):
        raw, hashed = create_refresh_token("user-id")
        assert hash_refresh_token(raw) == hashed

    def test_different_raws_produce_different_hashes(self):
        _, h1 = create_refresh_token("u1")
        _, h2 = create_refresh_token("u2")
        assert h1 != h2

    def test_raw_token_sufficient_length(self):
        raw, _ = create_refresh_token("u")
        # urlsafe_b64encode of 64 bytes → 86+ chars
        assert len(raw) >= 80
