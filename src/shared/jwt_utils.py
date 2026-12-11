"""Self-issued HS256 JWT and PBKDF2 password hashing using Python stdlib only (no Cognito)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import os
import time
from typing import Any


class JwtError(Exception):
    """Raised when a JWT is malformed, expired, uses an invalid algorithm, or fails signature checks."""


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    if not segment:
        raise JwtError("Empty base64url segment")
    padding = "=" * (-len(segment) % 4)
    std_b64 = segment.replace("-", "+").replace("_", "/") + padding
    try:
        return base64.b64decode(std_b64.encode("ascii"), validate=True)
    except Exception as exc:
        raise JwtError("Invalid base64url encoding") from exc


def encode_jwt(payload: dict[str, Any], secret: str, ttl_seconds: int = 3600) -> str:
    """Create a signed HS256 JWT without external dependencies or Cognito."""
    if not secret or not secret.strip():
        raise ValueError("JWT secret must not be empty")

    now = int(time.time())
    claims = {
        **payload,
        "iat": now,
        "exp": now + ttl_seconds,
    }
    header = {"alg": "HS256", "typ": "JWT"}

    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(signature)}"


def decode_jwt(token: str, secret: str) -> dict[str, Any]:
    """Verify HS256 signature and expiration, returning decoded claims."""
    if not isinstance(token, str) or not token or not secret or not secret.strip():
        raise JwtError("Missing token or secret")

    parts = token.split(".")
    if len(parts) != 3 or not all(parts):
        raise JwtError("Token must have 3 non-empty dot-separated parts")

    header_b64, payload_b64, sig_b64 = parts
    try:
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except JwtError:
        raise
    except Exception as exc:
        raise JwtError("Malformed JSON in token") from exc

    if not isinstance(header, dict) or not isinstance(payload, dict):
        raise JwtError("Token header and payload must be JSON objects")

    if header.get("alg") != "HS256" or header.get("typ") != "JWT":
        raise JwtError("Unsupported JWT algorithm or type")

    try:
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    except UnicodeEncodeError as exc:
        raise JwtError("Token contains non-ASCII characters") from exc
    expected_sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    actual_sig = _b64url_decode(sig_b64)

    if not hmac.compare_digest(expected_sig, actual_sig):
        raise JwtError("Invalid token signature")

    exp = payload.get("exp")
    if isinstance(exp, bool) or not isinstance(exp, (int, float)) or not math.isfinite(exp):
        raise JwtError("Token expiration claim is invalid")
    if int(time.time()) >= int(exp):
        raise JwtError("Token has expired")

    return payload


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    """Hash a password using PBKDF2-HMAC-SHA256 with a random 16-byte hex salt."""
    if salt is None:
        salt = os.urandom(16).hex()
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        100_000,
    )
    return dk.hex(), salt


def verify_password(password: str, stored_hash: str, salt: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    if not password or not stored_hash or not salt:
        return False
    computed_hash, _ = hash_password(password, salt=salt)
    return hmac.compare_digest(computed_hash, stored_hash)
