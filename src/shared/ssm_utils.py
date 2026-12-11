"""Retrieve JWT signing secret securely from AWS SSM Parameter Store with in-memory TTL cache."""

from __future__ import annotations

import os
import time

import boto3

_secret_cache: dict[str, tuple[str, float]] = {}
_CACHE_TTL_SECONDS = 300


def get_jwt_secret(param_env_var: str = "JWT_SECRET_PARAM") -> str:
    """Fetch decrypted JWT secret from SSM Parameter Store (never hardcoded in source).

    Falls back to JWT_SECRET env var only when running local unit tests without SSM.
    """
    now = time.time()
    param_name = os.environ.get(param_env_var, "").strip()
    if param_name:
        cached = _secret_cache.get(param_name)
        if cached and (now - cached[1]) < _CACHE_TTL_SECONDS:
            return cached[0]

        ssm = boto3.client("ssm")
        resp = ssm.get_parameter(Name=param_name, WithDecryption=True)
        secret = str(resp.get("Parameter", {}).get("Value", "")).strip()
        if not secret:
            raise RuntimeError(f"SSM parameter '{param_name}' returned an empty secret")
        _secret_cache[param_name] = (secret, now)
        return secret

    env_secret = os.environ.get("JWT_SECRET", "").strip()
    if env_secret:
        return env_secret

    raise RuntimeError("Missing JWT_SECRET_PARAM (SSM) or JWT_SECRET configuration")


def clear_secret_cache() -> None:
    """Reset cached secrets (intended for unit tests)."""
    _secret_cache.clear()
