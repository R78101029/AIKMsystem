"""Password hashing and contributor upload-link token utilities (CERT-04 / ING-05)."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets


def hash_password(password: str) -> str:
    """Hash a password using salted scrypt for compact core team login."""
    if not password:
        raise ValueError("Password cannot be empty")
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify password against salted scrypt hash in constant time."""
    if "$" not in stored_hash:
        return False
    salt_hex, digest_hex = stored_hash.split("$", 1)
    try:
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except ValueError:
        return False
    computed = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return hmac.compare_digest(computed, expected)


def hash_upload_token(raw_token: str) -> str:
    """Hash raw contributor upload-link token using SHA-256."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_upload_token() -> tuple[str, str]:
    """Generate (raw_token, sha256_token_hash) pair; only hash is persisted."""
    raw = secrets.token_urlsafe(24)
    return raw, hash_upload_token(raw)
