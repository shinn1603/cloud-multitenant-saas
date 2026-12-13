"""API Gateway TOKEN Lambda Authorizer: verifies HS256 JWT and attaches tenant context."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import boto3

SRC_ROOT = Path(__file__).resolve().parents[1]
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from shared.jwt_utils import JwtError, decode_jwt  # noqa: E402
from shared.ssm_utils import get_jwt_secret  # noqa: E402

TABLE_NAME = os.environ.get("TABLE_NAME", "MultiTenantSaaSData")
_table = None


def _get_table():
    global _table
    if _table is None:
        dynamodb = boto3.resource("dynamodb")
        _table = dynamodb.Table(TABLE_NAME)
    return _table


def _build_policy(
    principal_id: str,
    effect: str,
    resource: str,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    policy: dict[str, Any] = {
        "principalId": principal_id,
        "policyDocument": {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Action": "execute-api:Invoke",
                    "Effect": effect,
                    "Resource": resource,
                }
            ],
        },
    }
    if context:
        policy["context"] = {k: str(v) for k, v in context.items()}
    return policy


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    """Validate Bearer JWT and return IAM policy with authoritative tenant context."""
    raw_token = str(event.get("authorizationToken", "")).strip()
    method_arn = str(event.get("methodArn", "*"))

    if not raw_token:
        raise Exception("Unauthorized")

    token = raw_token[7:].strip() if raw_token.startswith("Bearer ") else raw_token

    try:
        claims = decode_jwt(token, get_jwt_secret())
    except JwtError as exc:
        raise Exception("Unauthorized") from exc

    tenant_id = str(claims.get("tenant_id", "")).strip()
    username = str(claims.get("sub", "")).strip()
    if not tenant_id or not username:
        raise Exception("Unauthorized")

    tenant_resp = _get_table().get_item(Key={"PK": f"TENANT#{tenant_id}", "SK": "METADATA"})
    tenant = tenant_resp.get("Item")
    if not tenant or tenant.get("status") != "ACTIVE":
        return _build_policy(f"{tenant_id}:{username}", "Deny", method_arn)

    context_data = {
        "tenantId": tenant_id,
        "username": username,
        "plan": str(tenant.get("plan", "FREE")),
        "role": str(claims.get("role", "MEMBER")),
        "maxItems": int(tenant.get("max_items", 5)),
        "expectedApiKeyId": str(tenant.get("api_key_id", "")),
    }
    return _build_policy(f"{tenant_id}:{username}", "Allow", method_arn, context_data)
