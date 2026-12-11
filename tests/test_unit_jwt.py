"""Local unit tests for shared JWT, PBKDF2, HTTP/metering helpers, and SSM secret lookup."""

from __future__ import annotations

import base64
import json
import os
import sys
import types
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

if "boto3" not in sys.modules:
    boto3_stub = types.ModuleType("boto3")
    boto3_stub.client = MagicMock()  # type: ignore[attr-defined]
    sys.modules["boto3"] = boto3_stub

from shared.http_utils import (  # noqa: E402
    emit_usage_log,
    extract_consumed_capacity,
    json_response,
    parse_json_body,
)
from shared.jwt_utils import JwtError, decode_jwt, encode_jwt, hash_password, verify_password  # noqa: E402
from shared.ssm_utils import clear_secret_cache, get_jwt_secret  # noqa: E402


class JwtUtilsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.secret = "unit-test-hs256-secret-key-24110343"

    def test_encode_and_decode_roundtrip(self) -> None:
        token = encode_jwt(
            {"sub": "alice", "tenant_id": "acme", "plan": "FREE", "role": "ADMIN"},
            self.secret,
            ttl_seconds=120,
        )
        claims = decode_jwt(token, self.secret)
        self.assertEqual(claims["sub"], "alice")
        self.assertEqual(claims["tenant_id"], "acme")
        self.assertEqual(claims["plan"], "FREE")
        self.assertIn("iat", claims)
        self.assertIn("exp", claims)

    def test_tampered_payload_or_signature_rejected(self) -> None:
        token = encode_jwt({"sub": "alice", "tenant_id": "acme", "plan": "FREE"}, self.secret)
        h, p, s = token.split(".")

        # Tamper signature
        with self.assertRaises(JwtError):
            decode_jwt(f"{h}.{p}.tampered", self.secret)

        # Tamper payload (escalate FREE -> PRO) while keeping old signature
        forged_payload = base64.urlsafe_b64encode(
            json.dumps({"sub": "alice", "tenant_id": "acme", "plan": "PRO", "exp": 9999999999}).encode()
        ).rstrip(b"=").decode()
        with self.assertRaises(JwtError):
            decode_jwt(f"{h}.{forged_payload}.{s}", self.secret)

    def test_alg_none_rejected(self) -> None:
        header = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode()
        payload = base64.urlsafe_b64encode(b'{"sub":"alice","exp":9999999999}').rstrip(b"=").decode()
        with self.assertRaises(JwtError):
            decode_jwt(f"{header}.{payload}.", self.secret)

    def test_expired_and_malformed_tokens_rejected(self) -> None:
        expired = encode_jwt({"sub": "alice"}, self.secret, ttl_seconds=-5)
        with self.assertRaises(JwtError):
            decode_jwt(expired, self.secret)

        for bad in ("", "only.two", "not_base64!.bad!.sig!", "héader.payload.sig"):
            with self.assertRaises(JwtError):
                decode_jwt(bad, self.secret)

    def test_boolean_or_non_finite_exp_rejected(self) -> None:
        import hashlib
        import hmac

        header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').rstrip(b"=").decode()
        for raw_payload in (b'{"sub":"alice","exp":true}', b'{"sub":"alice","exp":Infinity}'):
            payload = base64.urlsafe_b64encode(raw_payload).rstrip(b"=").decode()
            signing_input = f"{header}.{payload}".encode("ascii")
            sig = base64.urlsafe_b64encode(
                hmac.new(self.secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
            ).rstrip(b"=").decode()
            with self.assertRaises(JwtError):
                decode_jwt(f"{header}.{payload}.{sig}", self.secret)

    def test_password_hashing_uses_unique_salt(self) -> None:
        h1, s1 = hash_password("AcmePass123!")
        h2, s2 = hash_password("AcmePass123!")
        self.assertNotEqual(s1, s2)
        self.assertNotEqual(h1, h2)
        self.assertTrue(verify_password("AcmePass123!", h1, s1))
        self.assertFalse(verify_password("WrongPass!", h1, s1))


class HttpAndSsmUtilsTests(unittest.TestCase):
    def tearDown(self) -> None:
        clear_secret_cache()

    def test_json_response_serializes_decimal_and_cors(self) -> None:
        resp = json_response(200, {"count": Decimal("5"), "rcu": Decimal("1.5")}, {"X-Tenant-Id": "acme"})
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(resp["headers"]["Access-Control-Allow-Origin"], "*")
        self.assertEqual(resp["headers"]["X-Tenant-Id"], "acme")
        body = json.loads(resp["body"])
        self.assertEqual(body["count"], 5)
        self.assertEqual(body["rcu"], 1.5)

    def test_parse_json_body(self) -> None:
        self.assertEqual(parse_json_body({"body": '{"title":"Demo"}'}), {"title": "Demo"})
        b64_body = base64.b64encode(b'{"title":"Encoded"}').decode("ascii")
        self.assertEqual(
            parse_json_body({"body": b64_body, "isBase64Encoded": True}),
            {"title": "Encoded"},
        )
        self.assertEqual(parse_json_body({"body": None}), {})
        self.assertEqual(parse_json_body({"body": "{bad-json"}), {})

    def test_extract_consumed_capacity_and_emit_log(self) -> None:
        rcu, wcu = extract_consumed_capacity({"ConsumedCapacity": {"CapacityUnits": 1.5}}, "query")
        self.assertEqual((rcu, wcu), (1.5, 0.0))
        rcu2, wcu2 = extract_consumed_capacity({"ConsumedCapacity": {"CapacityUnits": 2.0}}, "write")
        self.assertEqual((rcu2, wcu2), (0.0, 2.0))

        rec = emit_usage_log(
            tenant_id="acme",
            plan="FREE",
            method="GET",
            path="/items",
            status_code=200,
            duration_ms=12.345,
            memory_mb=256,
            dynamodb_rcu=1.5,
            dynamodb_wcu=0.0,
        )
        self.assertEqual(rec["event_type"], "TENANT_USAGE")
        self.assertEqual(rec["duration_ms"], 12.35)

    def test_get_jwt_secret_from_ssm_and_cache(self) -> None:
        fake_ssm = MagicMock()
        fake_ssm.get_parameter.side_effect = [
            {"Parameter": {"Value": "ssm-secret-value-123"}},
            {"Parameter": {"Value": "ssm-secret-other-456"}},
        ]
        with patch("shared.ssm_utils.boto3.client", return_value=fake_ssm):
            with patch.dict(os.environ, {"JWT_SECRET_PARAM": "/multitenant-saas/jwt-secret"}, clear=False):
                s1 = get_jwt_secret()
                s2 = get_jwt_secret()
            with patch.dict(os.environ, {"ALT_SECRET_PARAM": "/multitenant-saas/alt-secret"}, clear=False):
                s3 = get_jwt_secret("ALT_SECRET_PARAM")
        self.assertEqual(s1, "ssm-secret-value-123")
        self.assertEqual(s2, "ssm-secret-value-123")
        self.assertEqual(s3, "ssm-secret-other-456")
        self.assertEqual(fake_ssm.get_parameter.call_count, 2)


if __name__ == "__main__":
    unittest.main()
