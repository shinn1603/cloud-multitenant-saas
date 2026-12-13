"""Local unit tests for Auth Lambda, Lambda Authorizer, and Items CRUD tenant isolation."""

from __future__ import annotations

import json
import os
import sys
import types
import unittest
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


def _install_aws_stubs() -> None:
    """Install minimal boto3/botocore stubs so tests run locally without external packages."""
    if "botocore.exceptions" not in sys.modules:
        botocore_mod = types.ModuleType("botocore")
        exceptions_mod = types.ModuleType("botocore.exceptions")

        class ClientError(Exception):
            def __init__(self, error_response: dict[str, Any], operation_name: str) -> None:
                super().__init__(f"{operation_name}: {error_response}")
                self.response = error_response
                self.operation_name = operation_name

        exceptions_mod.ClientError = ClientError  # type: ignore[attr-defined]
        botocore_mod.exceptions = exceptions_mod  # type: ignore[attr-defined]
        sys.modules["botocore"] = botocore_mod
        sys.modules["botocore.exceptions"] = exceptions_mod

    if "boto3.dynamodb.conditions" not in sys.modules:
        boto3_mod = sys.modules.get("boto3") or types.ModuleType("boto3")
        if not hasattr(boto3_mod, "client"):
            boto3_mod.client = MagicMock()  # type: ignore[attr-defined]
        if not hasattr(boto3_mod, "resource"):
            boto3_mod.resource = MagicMock()  # type: ignore[attr-defined]

        ddb_mod = types.ModuleType("boto3.dynamodb")
        cond_mod = types.ModuleType("boto3.dynamodb.conditions")

        class ConditionExpr:
            def __init__(self, op: str, left: Any, right: Any = None) -> None:
                self.op = op
                self.left = left
                self.right = right

            def __and__(self, other: ConditionExpr) -> ConditionExpr:
                return ConditionExpr("AND", self, other)

        class Key:
            def __init__(self, name: str) -> None:
                self.name = name

            def eq(self, value: Any) -> ConditionExpr:
                return ConditionExpr("EQ", self.name, value)

            def begins_with(self, prefix: str) -> ConditionExpr:
                return ConditionExpr("BEGINS_WITH", self.name, prefix)

        cond_mod.Key = Key  # type: ignore[attr-defined]
        ddb_mod.conditions = cond_mod  # type: ignore[attr-defined]
        boto3_mod.dynamodb = ddb_mod  # type: ignore[attr-defined]
        sys.modules["boto3"] = boto3_mod
        sys.modules["boto3.dynamodb"] = ddb_mod
        sys.modules["boto3.dynamodb.conditions"] = cond_mod


_install_aws_stubs()

from botocore.exceptions import ClientError  # noqa: E402
from auth_service import handler as auth_handler  # noqa: E402
from authorizer import handler as authorizer_handler  # noqa: E402
from items_service import handler as items_handler  # noqa: E402
from shared.jwt_utils import decode_jwt, hash_password  # noqa: E402
from shared.ssm_utils import clear_secret_cache  # noqa: E402


def _assert_no_floats(value: Any) -> None:
    """Mirror boto3 DynamoDB behavior: fail loudly if a native float is passed."""
    if isinstance(value, float):
        raise TypeError("Float types are not supported. Use Decimal types instead.")
    if isinstance(value, dict):
        for v in value.values():
            _assert_no_floats(v)
    elif isinstance(value, list):
        for v in value:
            _assert_no_floats(v)


def _match_condition(item: dict[str, Any], expr: Any) -> bool:
    if expr.op == "AND":
        return _match_condition(item, expr.left) and _match_condition(item, expr.right)
    if expr.op == "EQ":
        return item.get(expr.left) == expr.right
    if expr.op == "BEGINS_WITH":
        return str(item.get(expr.left, "")).startswith(str(expr.right))
    raise ValueError(f"Unsupported condition op: {expr.op}")


class InMemoryDynamoTable:
    """In-memory single-table DynamoDB simulator for unit isolation tests."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], dict[str, Any]] = {}

    def get_item(self, Key: dict[str, str], **_kwargs: Any) -> dict[str, Any]:
        row = self.rows.get((Key["PK"], Key["SK"]))
        resp: dict[str, Any] = {"ConsumedCapacity": {"CapacityUnits": 0.5}}
        if row is not None:
            resp["Item"] = deepcopy(row)
        return resp

    def put_item(
        self,
        Item: dict[str, Any],
        ConditionExpression: str | None = None,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        _assert_no_floats(Item)
        key = (Item["PK"], Item["SK"])
        if ConditionExpression == "attribute_not_exists(PK)" and key in self.rows:
            raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "PutItem")
        self.rows[key] = deepcopy(Item)
        return {"ConsumedCapacity": {"CapacityUnits": 1.0}}

    def query(
        self,
        KeyConditionExpression: Any,
        Select: str | None = None,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        matched = [deepcopy(row) for row in self.rows.values() if _match_condition(row, KeyConditionExpression)]
        resp: dict[str, Any] = {
            "Count": len(matched),
            "ConsumedCapacity": {"CapacityUnits": 1.0},
        }
        if Select != "COUNT":
            resp["Items"] = matched
        return resp

    def update_item(
        self,
        Key: dict[str, str],
        UpdateExpression: str,
        ExpressionAttributeValues: dict[str, Any],
        ExpressionAttributeNames: dict[str, str] | None = None,
        ConditionExpression: str | None = None,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        _assert_no_floats(ExpressionAttributeValues)
        key = (Key["PK"], Key["SK"])
        if ConditionExpression == "attribute_exists(PK) AND attribute_exists(SK)" and key not in self.rows:
            raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "UpdateItem")

        item = self.rows.setdefault(key, {"PK": Key["PK"], "SK": Key["SK"]})
        if UpdateExpression.startswith("SET "):
            names = ExpressionAttributeNames or {}
            assignments = [part.strip() for part in UpdateExpression[4:].split(",")]
            for assign in assignments:
                lhs, rhs = [side.strip() for side in assign.split("=")]
                attr_name = names.get(lhs, lhs)
                item[attr_name] = deepcopy(ExpressionAttributeValues[rhs])
        elif UpdateExpression.startswith("ADD "):
            adds = [part.strip() for part in UpdateExpression[4:].split(",")]
            for add_part in adds:
                attr_name, val_token = add_part.split()
                delta = ExpressionAttributeValues[val_token]
                current = item.get(attr_name, Decimal("0"))
                item[attr_name] = current + delta

        return {
            "Attributes": deepcopy(item),
            "ConsumedCapacity": {"CapacityUnits": 1.0},
        }

    def delete_item(
        self,
        Key: dict[str, str],
        ConditionExpression: str | None = None,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        key = (Key["PK"], Key["SK"])
        if ConditionExpression == "attribute_exists(PK) AND attribute_exists(SK)" and key not in self.rows:
            raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "DeleteItem")
        self.rows.pop(key, None)
        return {"ConsumedCapacity": {"CapacityUnits": 1.0}}


class MultiTenantHandlersTests(unittest.TestCase):
    def setUp(self) -> None:
        clear_secret_cache()
        self.table = InMemoryDynamoTable()
        self.secret = "unit-test-hs256-secret-24110343"
        self.env_patch = patch.dict(os.environ, {"JWT_SECRET": self.secret}, clear=False)
        self.env_patch.start()

        # Seed active FREE tenant (acme), active PRO tenant (beta), and suspended tenant (globex)
        self.table.put_item(
            Item={
                "PK": "TENANT#acme",
                "SK": "METADATA",
                "tenant_id": "acme",
                "name": "Acme Corp",
                "plan": "FREE",
                "api_key_id": "key-acme-free",
                "max_items": 2,
                "status": "ACTIVE",
            }
        )
        acme_hash, acme_salt = hash_password("AcmePass123!")
        self.table.put_item(
            Item={
                "PK": "TENANT#acme",
                "SK": "USER#alice",
                "username": "alice",
                "password_hash": acme_hash,
                "salt": acme_salt,
                "role": "ADMIN",
            }
        )

        self.table.put_item(
            Item={
                "PK": "TENANT#beta",
                "SK": "METADATA",
                "tenant_id": "beta",
                "name": "Beta LLC",
                "plan": "PRO",
                "api_key_id": "key-beta-pro",
                "max_items": 100,
                "status": "ACTIVE",
            }
        )
        beta_hash, beta_salt = hash_password("BetaPass123!")
        self.table.put_item(
            Item={
                "PK": "TENANT#beta",
                "SK": "USER#bob",
                "username": "bob",
                "password_hash": beta_hash,
                "salt": beta_salt,
                "role": "ADMIN",
            }
        )

        self.table.put_item(
            Item={
                "PK": "TENANT#globex",
                "SK": "METADATA",
                "tenant_id": "globex",
                "name": "Globex",
                "plan": "FREE",
                "api_key_id": "key-globex",
                "max_items": 5,
                "status": "SUSPENDED",
            }
        )

    def tearDown(self) -> None:
        self.env_patch.stop()
        clear_secret_cache()

    def _login(self, tenant_id: str, username: str, password: str) -> dict[str, Any]:
        with patch.object(auth_handler, "_get_table", return_value=self.table):
            return auth_handler.lambda_handler(
                {
                    "httpMethod": "POST",
                    "path": "/auth/login",
                    "body": json.dumps(
                        {"tenant_id": tenant_id, "username": username, "password": password}
                    ),
                },
                None,
            )

    def test_auth_health_and_login_flow(self) -> None:
        health = auth_handler.lambda_handler({"httpMethod": "GET", "path": "/health"}, None)
        self.assertEqual(health["statusCode"], 200)
        self.assertEqual(json.loads(health["body"])["auth_mode"], "self-issued-hs256-jwt")

        ok = self._login("Acme", "Alice", "AcmePass123!")
        self.assertEqual(ok["statusCode"], 200)
        body = json.loads(ok["body"])
        claims = decode_jwt(body["access_token"], self.secret)
        self.assertEqual(claims["tenant_id"], "acme")
        self.assertEqual(claims["plan"], "FREE")

        # Generic 401 prevents username enumeration
        missing_user = self._login("acme", "ghost", "AcmePass123!")
        wrong_pw = self._login("acme", "alice", "WrongPass!")
        self.assertEqual(missing_user["statusCode"], 401)
        self.assertEqual(wrong_pw["statusCode"], 401)
        self.assertEqual(missing_user["body"], wrong_pw["body"])

        suspended = self._login("globex", "anyone", "Pass123!")
        self.assertEqual(suspended["statusCode"], 403)

    def test_authorizer_allows_active_tenant_with_stage_wildcard(self) -> None:
        token = json.loads(self._login("acme", "alice", "AcmePass123!")["body"])["access_token"]
        with patch.object(authorizer_handler, "_get_table", return_value=self.table):
            policy = authorizer_handler.lambda_handler(
                {
                    "authorizationToken": f"bearer {token}",
                    "methodArn": "arn:aws:execute-api:us-east-1:010516407829:api123/prod/GET/items",
                },
                None,
            )
        stmt = policy["policyDocument"]["Statement"][0]
        self.assertEqual(stmt["Effect"], "Allow")
        self.assertEqual(
            stmt["Resource"],
            "arn:aws:execute-api:us-east-1:010516407829:api123/prod/*/*",
        )
        self.assertEqual(policy["context"]["tenantId"], "acme")
        self.assertEqual(policy["context"]["expectedApiKeyId"], "key-acme-free")

        # Invalid token raises Unauthorized (mapped to 401 by API Gateway)
        with patch.object(authorizer_handler, "_get_table", return_value=self.table):
            with self.assertRaises(Exception):
                authorizer_handler.lambda_handler(
                    {"authorizationToken": "Bearer bad.token.here", "methodArn": "*"},
                    None,
                )

    def test_authorizer_denies_suspended_tenant(self) -> None:
        token = json.loads(self._login("acme", "alice", "AcmePass123!")["body"])["access_token"]
        self.table.rows[("TENANT#acme", "METADATA")]["status"] = "SUSPENDED"
        with patch.object(authorizer_handler, "_get_table", return_value=self.table):
            policy = authorizer_handler.lambda_handler(
                {
                    "authorizationToken": f"Bearer {token}",
                    "methodArn": "arn:aws:execute-api:us-east-1:010516407829:api123/prod/GET/items",
                },
                None,
            )
        self.assertEqual(policy["policyDocument"]["Statement"][0]["Effect"], "Deny")

    def _invoke_items(
        self,
        *,
        method: str,
        path: str,
        tenant_id: str,
        username: str,
        plan: str,
        max_items: int,
        expected_key: str,
        actual_key: str,
        body: dict[str, Any] | None = None,
        path_params: dict[str, str] | None = None,
        query_params: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        event = {
            "httpMethod": method,
            "path": path,
            "pathParameters": path_params,
            "queryStringParameters": query_params,
            "body": json.dumps(body) if body is not None else None,
            "requestContext": {
                "identity": {"apiKeyId": actual_key},
                "authorizer": {
                    "tenantId": tenant_id,
                    "username": username,
                    "plan": plan,
                    "maxItems": str(max_items),
                    "expectedApiKeyId": expected_key,
                },
            },
        }
        with patch.object(items_handler, "_get_table", return_value=self.table):
            return items_handler.lambda_handler(event, None)

    def test_crud_quota_metering_and_cross_tenant_isolation(self) -> None:
        # 1. Create 2 items for acme (FREE max_items=2), 3rd blocked by quota
        r1 = self._invoke_items(
            method="POST",
            path="/items",
            tenant_id="acme",
            username="alice",
            plan="FREE",
            max_items=2,
            expected_key="key-acme-free",
            actual_key="key-acme-free",
            body={"title": "Acme Item 1", "content": "Secret A"},
        )
        self.assertEqual(r1["statusCode"], 201)
        acme_item_id = json.loads(r1["body"])["item"]["item_id"]

        r2 = self._invoke_items(
            method="POST",
            path="/items",
            tenant_id="acme",
            username="alice",
            plan="FREE",
            max_items=2,
            expected_key="key-acme-free",
            actual_key="key-acme-free",
            body={"title": "Acme Item 2"},
        )
        self.assertEqual(r2["statusCode"], 201)

        r3_over = self._invoke_items(
            method="POST",
            path="/items",
            tenant_id="acme",
            username="alice",
            plan="FREE",
            max_items=2,
            expected_key="key-acme-free",
            actual_key="key-acme-free",
            body={"title": "Acme Item 3"},
        )
        self.assertEqual(r3_over["statusCode"], 403)

        # 2. Cross-tenant GET/PUT/DELETE by beta on acme's item_id must return 404
        for method in ("GET", "PUT", "DELETE"):
            cross = self._invoke_items(
                method=method,
                path=f"/items/{acme_item_id}",
                tenant_id="beta",
                username="bob",
                plan="PRO",
                max_items=100,
                expected_key="key-beta-pro",
                actual_key="key-beta-pro",
                path_params={"itemId": acme_item_id},
                body={"title": "Hijacked"} if method == "PUT" else None,
            )
            self.assertEqual(cross["statusCode"], 404)

        # 3. Cross-tenant tenant_id spoofing in body or query is explicitly denied (403)
        spoof_body = self._invoke_items(
            method="POST",
            path="/items",
            tenant_id="beta",
            username="bob",
            plan="PRO",
            max_items=100,
            expected_key="key-beta-pro",
            actual_key="key-beta-pro",
            body={"tenant_id": "acme", "title": "Spoofed"},
        )
        self.assertEqual(spoof_body["statusCode"], 403)

        spoof_query = self._invoke_items(
            method="GET",
            path="/items",
            tenant_id="beta",
            username="bob",
            plan="PRO",
            max_items=100,
            expected_key="key-beta-pro",
            actual_key="key-beta-pro",
            query_params={"tenant_id": "acme"},
        )
        self.assertEqual(spoof_query["statusCode"], 403)

        # 4. API key mismatch (acme using beta's PRO API key) blocked with 403
        key_mismatch = self._invoke_items(
            method="GET",
            path="/items",
            tenant_id="acme",
            username="alice",
            plan="FREE",
            max_items=2,
            expected_key="key-acme-free",
            actual_key="key-beta-pro",
        )
        self.assertEqual(key_mismatch["statusCode"], 403)

        # 5. Tenant usage endpoint reports acme's current items and Decimal metering rows
        usage = self._invoke_items(
            method="GET",
            path="/tenant/usage",
            tenant_id="acme",
            username="alice",
            plan="FREE",
            max_items=2,
            expected_key="key-acme-free",
            actual_key="key-acme-free",
        )
        self.assertEqual(usage["statusCode"], 200)
        usage_body = json.loads(usage["body"])
        self.assertEqual(usage_body["current_items"], 2)
        self.assertGreaterEqual(usage_body["daily_usage"][0]["request_count"], 3)


if __name__ == "__main__":
    unittest.main()
