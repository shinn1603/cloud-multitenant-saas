"""Retrieve JWT signing secret securely from AWS SSM Parameter Store with in-memory TTL cache."""

from __future__ import annotations

import os
import time

import boto3

_cached_secret: str | None = None
_cached_at: float = 0.0
_CACHE_TTL_SECONDS = 300


def get_jwt_secret(param_env_var: str = "JWT_SECRET_PARAM") -> str:
    """Fetch decrypted JWT secret from SSM Parameter Store (never hardcoded in source).

    Falls back to JWT_SECRET env var only when running local unit tests without SSM.
    """
    global _cached_secret, _cached_at

    now = time.time()
    if _cached_secret and (now - _cached_at) < _CACHE_TTL_SECONDS:
        return _cached_secret

    param_name = os.environ.get(param_env_var, "").strip()
    if param_name:
        ssm = boto3.client("ssm")
        resp = ssm.get_parameter(Name=param_name, WithDecryption=True)
        secret = resp["Parameter"]["Value"]
        _cached_secret = secret
        _cached_at = now
        return secret

    env_secret = os.environ.get("JWT_SECRET", "").strip()
    if env_secret:
        return env_secret

    raise RuntimeError("Missing JWT_SECRET_PARAM (SSM) or JWT_SECRET configuration")


def clear_secret_cache() -> None:
    """Reset cached secret (intended for unit tests)."""
    global _cached_secret, _cached_at
    _cached_secret = None
    _cached_at = 0.0
