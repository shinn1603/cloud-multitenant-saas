"""Auth Lambda handler: health check and self-issued HS256 JWT login (no Cognito)."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import boto3

SRC_ROOT = Path(__file__).resolve().parents[1]
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from shared.http_utils import json_response, parse_json_body  # noqa: E402
from shared.jwt_utils import encode_jwt, verify_password  # noqa: E402
from shared.ssm_utils import get_jwt_secret  # noqa: E402

TABLE_NAME = os.environ.get("TABLE_NAME", "MultiTenantSaaSData")
TOKEN_TTL_SECONDS = int(os.environ.get("JWT_TTL_SECONDS", "3600"))

_table = None


def _get_table():
    global _table
    if _table is None:
        dynamodb = boto3.resource("dynamodb")
        _table = dynamodb.Table(TABLE_NAME)
    return _table


def _handle_health() -> dict[str, Any]:
    return json_response(
        200,
        {
            "status": "ok",
            "service": "multi-tenant-saas-auth",
            "table_name": TABLE_NAME,
            "auth_mode": "self-issued-hs256-jwt",
        },
    )


def _handle_login(event: dict[str, Any]) -> dict[str, Any]:
    body = parse_json_body(event)
    tenant_id = str(body.get("tenant_id", "")).strip().lower()
    username = str(body.get("username", "")).strip().lower()
    password = body.get("password")

    if not tenant_id or not username or not isinstance(password, str) or not password:
        return json_response(400, {"error": "tenant_id, username, and password are required"})

    table = _get_table()
    tenant_resp = table.get_item(Key={"PK": f"TENANT#{tenant_id}", "SK": "METADATA"})
    tenant = tenant_resp.get("Item")
    if not tenant or tenant.get("status") != "ACTIVE":
        return json_response(403, {"error": "Tenant is inactive or does not exist"})

    user_resp = table.get_item(Key={"PK": f"TENANT#{tenant_id}", "SK": f"USER#{username}"})
    user = user_resp.get("Item")
    # Return the same generic 401 message for missing user or wrong password to prevent enumeration.
    if not user or not verify_password(password, str(user.get("password_hash", "")), str(user.get("salt", ""))):
        return json_response(401, {"error": "Invalid credentials"})

    secret = get_jwt_secret()
    claims = {
        "sub": username,
        "tenant_id": tenant_id,
        "plan": str(tenant.get("plan", "FREE")),
        "role": str(user.get("role", "MEMBER")),
        "max_items": int(tenant.get("max_items", 5)),
        "api_key_id": str(tenant.get("api_key_id", "")),
    }
    token = encode_jwt(claims, secret, ttl_seconds=TOKEN_TTL_SECONDS)

    return json_response(
        200,
        {
            "access_token": token,
            "token_type": "Bearer",
            "expires_in": TOKEN_TTL_SECONDS,
            "tenant_id": tenant_id,
            "plan": claims["plan"],
            "role": claims["role"],
        },
    )


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    """Route /health and /auth/login requests."""
    method = str(event.get("httpMethod", "")).upper()
    path = str(event.get("path", ""))

    if method == "OPTIONS":
        return json_response(200, {"status": "ok"})
    if method == "GET" and path.endswith("/health"):
        return _handle_health()
    if method == "POST" and path.endswith("/auth/login"):
        return _handle_login(event)

    return json_response(404, {"error": "Route not found"})
