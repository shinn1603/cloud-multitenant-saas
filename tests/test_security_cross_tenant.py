"""Comprehensive local security test suite for cross-tenant isolation and token abuse."""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any
from unittest.mock import patch

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

# Reuse shared AWS stubs and InMemoryDynamoTable from unit isolation suite
from test_unit_isolation import InMemoryDynamoTable  # noqa: E402

from auth_service import handler as auth_handler  # noqa: E402
from authorizer import handler as authorizer_handler  # noqa: E402
from items_service import handler as items_handler  # noqa: E402
from shared.jwt_utils import encode_jwt, hash_password  # noqa: E402
from shared.ssm_utils import clear_secret_cache  # noqa: E402


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _forge_token(header: dict[str, Any], payload: dict[str, Any], secret: str | None = None) -> str:
    h = _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p = _b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    if secret is None:
        return f"{h}.{p}."
    sig = hmac.new(secret.encode("utf-8"), f"{h}.{p}".encode("ascii"), hashlib.sha256).digest()
    return f"{h}.{p}.{_b64url(sig)}"


class CrossTenantSecurityTests(unittest.TestCase):
    def setUp(self) -> None:
        clear_secret_cache()
        self.table = InMemoryDynamoTable()
        self.secret = "security-suite-hs256-secret-24110343"
        self.env_patch = patch.dict(os.environ, {"JWT_SECRET": self.secret}, clear=False)
        self.env_patch.start()

        for tid, name, plan, key_id, max_items, status, user in (
            ("acme", "Acme Corp", "FREE", "key-acme-free", 2, "ACTIVE", "alice"),
            ("beta", "Beta LLC", "PRO", "key-beta-pro", 100, "ACTIVE", "bob"),
            ("globex", "Globex", "FREE", "key-globex-free", 5, "SUSPENDED", "charlie"),
        ):
            self.table.put_item(
                Item={
                    "PK": f"TENANT#{tid}",
                    "SK": "METADATA",
                    "tenant_id": tid,
                    "name": name,
                    "plan": plan,
                    "api_key_id": key_id,
                    "max_items": max_items,
                    "status": status,
                }
            )
            pw_hash, salt = hash_password(f"{tid}-secret-pass")
            self.table.put_item(
                Item={
                    "PK": f"TENANT#{tid}",
                    "SK": f"USER#{user}",
                    "username": user,
                    "password_hash": pw_hash,
                    "salt": salt,
                    "role": "ADMIN",
                }
            )

    def tearDown(self) -> None:
        self.env_patch.stop()
        clear_secret_cache()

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
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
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
        buf = io.StringIO()
        with patch.object(items_handler, "_get_table", return_value=self.table):
            with redirect_stdout(buf):
                resp = items_handler.lambda_handler(event, None)
        logs = [json.loads(line) for line in buf.getvalue().splitlines() if line.strip().startswith("{")]
        return resp, logs

    def _invoke_authorizer(self, auth_header: str) -> dict[str, Any]:
        with patch.object(authorizer_handler, "_get_table", return_value=self.table):
            return authorizer_handler.lambda_handler(
                {
                    "authorizationToken": auth_header,
                    "methodArn": "arn:aws:execute-api:us-east-1:010516407829:api123/prod/GET/items",
                },
                None,
            )

    def test_anomalous_and_forged_jwt_tokens_rejected_by_authorizer(self) -> None:
        expired = encode_jwt({"sub": "alice", "tenant_id": "acme", "plan": "FREE"}, self.secret, ttl_seconds=-10)
        alg_none = _forge_token({"alg": "none", "typ": "JWT"}, {"sub": "alice", "tenant_id": "acme", "exp": 9999999999})
        wrong_sig = encode_jwt({"sub": "alice", "tenant_id": "acme", "plan": "FREE"}, "wrong-signing-secret")
        bool_exp = _forge_token(
            {"alg": "HS256", "typ": "JWT"},
            {"sub": "alice", "tenant_id": "acme", "exp": True},
            self.secret,
        )
        missing_tenant = encode_jwt({"sub": "alice", "plan": "FREE"}, self.secret)

        for token in ("", "Bearer ", "Bearer not.a.jwt", f"Bearer {expired}", f"Bearer {alg_none}",
                      f"Bearer {wrong_sig}", f"Bearer {bool_exp}", f"Bearer {missing_tenant}"):
            with self.subTest(token=token[:25]):
                with self.assertRaises(Exception) as ctx:
                    self._invoke_authorizer(token)
                self.assertIn("Unauthorized", str(ctx.exception))

    def test_authorizer_ignores_tampered_plan_claim_and_uses_dynamodb_truth(self) -> None:
        # Even if a token claims plan=PRO or max_items=999, authorizer must read authoritative metadata from DynamoDB.
        token = encode_jwt(
            {"sub": "alice", "tenant_id": "acme", "plan": "PRO", "max_items": 999},
            self.secret,
        )
        policy = self._invoke_authorizer(f"Bearer {token}")
        self.assertEqual(policy["policyDocument"]["Statement"][0]["Effect"], "Allow")
        self.assertEqual(policy["context"]["tenantId"], "acme")
        self.assertEqual(policy["context"]["plan"], "FREE")
        self.assertEqual(policy["context"]["maxItems"], "2")

    def test_suspended_tenant_blocked_on_login_and_authorizer(self) -> None:
        with patch.object(auth_handler, "_get_table", return_value=self.table):
            login_resp = auth_handler.lambda_handler(
                {
                    "httpMethod": "POST",
                    "path": "/auth/login",
                    "body": json.dumps(
                        {"tenant_id": "globex", "username": "charlie", "password": "globex-secret-pass"}
                    ),
                },
                None,
            )
        self.assertEqual(login_resp["statusCode"], 403)

        stale_token = encode_jwt({"sub": "charlie", "tenant_id": "globex"}, self.secret)
        policy = self._invoke_authorizer(f"Bearer {stale_token}")
        self.assertEqual(policy["policyDocument"]["Statement"][0]["Effect"], "Deny")

    def test_cross_tenant_crud_blocked_and_data_intact(self) -> None:
        created, _ = self._invoke_items(
            method="POST",
            path="/items",
            tenant_id="beta",
            username="bob",
            plan="PRO",
            max_items=100,
            expected_key="key-beta-pro",
            actual_key="key-beta-pro",
            body={"title": "Beta Confidential", "content": "Only for beta"},
        )
        self.assertEqual(created["statusCode"], 201)
        beta_item_id = json.loads(created["body"])["item"]["item_id"]

        for method in ("GET", "PUT", "DELETE"):
            resp, _ = self._invoke_items(
                method=method,
                path=f"/items/{beta_item_id}",
                tenant_id="acme",
                username="alice",
                plan="FREE",
                max_items=2,
                expected_key="key-acme-free",
                actual_key="key-acme-free",
                path_params={"itemId": beta_item_id},
                body={"title": "Tampered by acme"} if method == "PUT" else None,
            )
            self.assertEqual(resp["statusCode"], 404, f"acme {method} on beta item must be blocked")

        # Verify beta item remains intact after acme's failed PUT/DELETE
        check, _ = self._invoke_items(
            method="GET",
            path=f"/items/{beta_item_id}",
            tenant_id="beta",
            username="bob",
            plan="PRO",
            max_items=100,
            expected_key="key-beta-pro",
            actual_key="key-beta-pro",
            path_params={"itemId": beta_item_id},
        )
        self.assertEqual(check["statusCode"], 200)
        self.assertEqual(json.loads(check["body"])["item"]["title"], "Beta Confidential")

    def test_api_key_mismatch_and_tenant_spoofing_emit_security_events(self) -> None:
        # Both directions of JWT <-> API Key mismatch must return 403 and emit API_KEY_TENANT_MISMATCH
        r1, logs1 = self._invoke_items(
            method="GET",
            path="/items",
            tenant_id="acme",
            username="alice",
            plan="FREE",
            max_items=2,
            expected_key="key-acme-free",
            actual_key="key-beta-pro",
        )
        self.assertEqual(r1["statusCode"], 403)
        self.assertEqual(logs1[0]["security_event"], "API_KEY_TENANT_MISMATCH")

        r2, logs2 = self._invoke_items(
            method="GET",
            path="/items",
            tenant_id="beta",
            username="bob",
            plan="PRO",
            max_items=100,
            expected_key="key-beta-pro",
            actual_key="key-acme-free",
        )
        self.assertEqual(r2["statusCode"], 403)
        self.assertEqual(logs2[0]["security_event"], "API_KEY_TENANT_MISMATCH")

        # Spoof tenant_id in body and query
        r3, logs3 = self._invoke_items(
            method="POST",
            path="/items",
            tenant_id="acme",
            username="alice",
            plan="FREE",
            max_items=2,
            expected_key="key-acme-free",
            actual_key="key-acme-free",
            body={"tenant_id": "beta", "title": "Cross-tenant write"},
        )
        self.assertEqual(r3["statusCode"], 403)
        self.assertEqual(logs3[0]["security_event"], "CROSS_TENANT_SPOOF_ATTEMPT")

        r4, logs4 = self._invoke_items(
            method="GET",
            path="/items",
            tenant_id="acme",
            username="alice",
            plan="FREE",
            max_items=2,
            expected_key="key-acme-free",
            actual_key="key-acme-free",
            query_params={"tenant_id": "beta"},
        )
        self.assertEqual(r4["statusCode"], 403)
        self.assertEqual(logs4[0]["security_event"], "CROSS_TENANT_SPOOF_ATTEMPT")

        # camelCase tenantId & raw PK spoofing in body/query must also be blocked
        r5, logs5 = self._invoke_items(
            method="POST",
            path="/items",
            tenant_id="acme",
            username="alice",
            plan="FREE",
            max_items=2,
            expected_key="key-acme-free",
            actual_key="key-acme-free",
            body={"tenantId": "beta", "title": "CamelCase spoof"},
        )
        self.assertEqual(r5["statusCode"], 403)
        self.assertEqual(logs5[0]["security_event"], "CROSS_TENANT_SPOOF_ATTEMPT")

        r6, logs6 = self._invoke_items(
            method="GET",
            path="/items",
            tenant_id="acme",
            username="alice",
            plan="FREE",
            max_items=2,
            expected_key="key-acme-free",
            actual_key="key-acme-free",
            query_params={"PK": "TENANT#beta"},
        )
        self.assertEqual(r6["statusCode"], 403)
        self.assertEqual(logs6[0]["security_event"], "CROSS_TENANT_SPOOF_ATTEMPT")

        # Missing expectedApiKeyId must fail closed (403)
        r7, logs7 = self._invoke_items(
            method="GET",
            path="/items",
            tenant_id="acme",
            username="alice",
            plan="FREE",
            max_items=2,
            expected_key="",
            actual_key="key-acme-free",
        )
        self.assertEqual(r7["statusCode"], 403)
        self.assertEqual(logs7[0]["security_event"], "API_KEY_TENANT_MISMATCH")

    def test_free_plan_quota_blocks_excess_writes_without_affecting_pro(self) -> None:
        for i in range(2):
            resp, _ = self._invoke_items(
                method="POST",
                path="/items",
                tenant_id="acme",
                username="alice",
                plan="FREE",
                max_items=2,
                expected_key="key-acme-free",
                actual_key="key-acme-free",
                body={"title": f"Acme #{i + 1}"},
            )
            self.assertEqual(resp["statusCode"], 201)

        blocked, _ = self._invoke_items(
            method="POST",
            path="/items",
            tenant_id="acme",
            username="alice",
            plan="FREE",
            max_items=2,
            expected_key="key-acme-free",
            actual_key="key-acme-free",
            body={"title": "Acme Over Quota"},
        )
        self.assertEqual(blocked["statusCode"], 403)

        # PRO tenant beta can still create items unaffected
        beta_ok, _ = self._invoke_items(
            method="POST",
            path="/items",
            tenant_id="beta",
            username="bob",
            plan="PRO",
            max_items=100,
            expected_key="key-beta-pro",
            actual_key="key-beta-pro",
            body={"title": "Beta OK"},
        )
        self.assertEqual(beta_ok["statusCode"], 201)


if __name__ == "__main__":
    unittest.main()
