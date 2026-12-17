#!/usr/bin/env python3
"""Live AWS API Gateway smoke test for Week 2 core multi-tenant backend."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import boto3

ALLOWED_REGIONS = {"us-east-1", "us-west-2"}


def http_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
    timeout: int = 15,
) -> tuple[int, dict[str, Any]]:
    """Send an HTTP JSON request using Python stdlib and return (status_code, json_body)."""
    req_headers = {"Content-Type": "application/json"}
    if headers:
        req_headers.update(headers)

    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8")
        try:
            parsed = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            parsed = {"raw": raw}
        return err.code, parsed


def resolve_api_config(
    apigw: Any,
    region: str,
    stage: str,
    outputs_path: Path,
) -> tuple[str, dict[str, str]]:
    """Load API URL and key IDs from outputs file, falling back to AWS API Gateway discovery."""
    if outputs_path.exists():
        outputs = json.loads(outputs_path.read_text(encoding="utf-8"))
        return outputs["api_url"].rstrip("/"), outputs["api_key_ids"]

    apis = apigw.get_rest_apis(limit=100).get("items", [])
    target_api = next((a for a in apis if a.get("name") == "MultiTenantSaaS-API"), None)
    if not target_api:
        raise RuntimeError("MultiTenantSaaS-API not found in API Gateway. Run week2_deploy.sh first.")

    api_url = f"https://{target_api['id']}.execute-api.{region}.amazonaws.com/{stage}"
    keys = apigw.get_api_keys(limit=100).get("items", [])
    by_name = {k["name"]: k["id"] for k in keys}
    key_ids = {
        "acme": by_name["saas-key-acme-free"],
        "beta": by_name["saas-key-beta-pro"],
    }
    return api_url, key_ids


def resolve_demo_password(cli_value: str | None) -> str:
    """Resolve demo password from CLI/env/interactive prompt without hardcoding in Git."""
    pw = cli_value or os.environ.get("DEMO_TENANT_PASSWORD", "")
    if not pw and sys.stdin.isatty():
        pw = getpass.getpass("Enter demo tenant password (min 8 chars): ")
    if len(pw) < 8:
        raise ValueError("Set DEMO_TENANT_PASSWORD (>= 8 chars) or pass --demo-password.")
    return pw


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke test live Week 2 AWS API endpoints.")
    parser.add_argument("--region", default=os.environ.get("AWS_REGION", "us-east-1"))
    parser.add_argument("--stage", default=os.environ.get("STAGE_NAME", "prod"))
    parser.add_argument("--outputs-file", default="/tmp/week2_outputs.json")
    parser.add_argument("--demo-password", default=None)
    args = parser.parse_args()

    try:
        demo_password = resolve_demo_password(args.demo_password)
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    if args.region not in ALLOWED_REGIONS:
        print(f"[ERROR] Region '{args.region}' is not allowed in Learner Lab.", file=sys.stderr)
        return 1

    account_id = boto3.client("sts", region_name=args.region).get_caller_identity()["Account"]
    apigw = boto3.client("apigateway", region_name=args.region)
    api_url, key_ids = resolve_api_config(apigw, args.region, args.stage, Path(args.outputs_file))

    acme_key = apigw.get_api_key(apiKey=key_ids["acme"], includeValue=True)["value"]
    beta_key = apigw.get_api_key(apiKey=key_ids["beta"], includeValue=True)["value"]

    now_hcm = datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m-%d %H:%M:%S %z")
    print("=================================================================")
    print(" Week 2 Live API Smoke Test — Serverless Multi-Tenant SaaS")
    print(f" Account ID       : {account_id} | Region: {args.region}")
    print(f" Timestamp (UTC+7): {now_hcm}")
    print(f" API URL          : {api_url}")
    print("=================================================================")

    passed = 0
    failed = 0

    def check(name: str, condition: bool, detail: str = "") -> None:
        nonlocal passed, failed
        if condition:
            passed += 1
            print(f"[PASS] {name}" + (f" ({detail})" if detail else ""))
        else:
            failed += 1
            print(f"[FAIL] {name}" + (f" ({detail})" if detail else ""))

    # 1. Health endpoint
    code, body = http_json("GET", f"{api_url}/health")
    check("GET /health returns 200", code == 200 and body.get("status") == "ok", f"status={code}")

    # 2. Login acme (FREE), beta (PRO), and suspended globex
    code, acme_login = http_json(
        "POST",
        f"{api_url}/auth/login",
        payload={"tenant_id": "acme", "username": "alice", "password": demo_password},
    )
    acme_token = acme_login.get("access_token", "")
    check("POST /auth/login (acme/alice) issues JWT", code == 200 and bool(acme_token), f"plan={acme_login.get('plan')}")

    code, beta_login = http_json(
        "POST",
        f"{api_url}/auth/login",
        payload={"tenant_id": "beta", "username": "bob", "password": demo_password},
    )
    beta_token = beta_login.get("access_token", "")
    check("POST /auth/login (beta/bob) issues JWT", code == 200 and bool(beta_token), f"plan={beta_login.get('plan')}")

    code, _ = http_json(
        "POST",
        f"{api_url}/auth/login",
        payload={"tenant_id": "globex", "username": "charlie", "password": demo_password},
    )
    check("POST /auth/login suspended tenant (globex) blocked with 403", code == 403, f"status={code}")

    # 3. Invalid login & missing/invalid token checks
    code, _ = http_json(
        "POST",
        f"{api_url}/auth/login",
        payload={"tenant_id": "acme", "username": "alice", "password": "WrongPassword!"},
    )
    check("POST /auth/login wrong password returns 401", code == 401, f"status={code}")

    code, _ = http_json("GET", f"{api_url}/items", headers={"x-api-key": acme_key})
    check("GET /items without JWT returns 401", code == 401, f"status={code}")

    code, _ = http_json(
        "GET",
        f"{api_url}/items",
        headers={"Authorization": "Bearer invalid.jwt.token", "x-api-key": acme_key},
    )
    check("GET /items with invalid JWT returns 401", code == 401, f"status={code}")

    # 4. CRUD /items for acme (create persistent + temp item to verify DELETE without filling quota)
    acme_headers = {"Authorization": f"Bearer {acme_token}", "x-api-key": acme_key}
    code, existing = http_json("GET", f"{api_url}/items", headers=acme_headers)
    if code == 200 and existing.get("count", 0) >= 4:
        for old_item in existing.get("items", [])[1:]:
            http_json("DELETE", f"{api_url}/items/{old_item['item_id']}", headers=acme_headers)

    code, created = http_json(
        "POST",
        f"{api_url}/items",
        headers=acme_headers,
        payload={"title": "Week2 Smoke Item", "content": "Live AWS test payload"},
    )
    item_id = created.get("item", {}).get("item_id", "")
    check("POST /items creates item for acme", code == 201 and bool(item_id), f"item_id={item_id}")

    code, temp_created = http_json(
        "POST",
        f"{api_url}/items",
        headers=acme_headers,
        payload={"title": "Temp Delete Item", "content": "Verify DELETE endpoint"},
    )
    temp_id = temp_created.get("item", {}).get("item_id", "")
    check("POST /items creates temporary item", code == 201 and bool(temp_id), f"item_id={temp_id}")

    code, listed = http_json("GET", f"{api_url}/items", headers=acme_headers)
    check("GET /items lists acme items", code == 200 and listed.get("count", 0) >= 2, f"count={listed.get('count')}")

    code, fetched = http_json("GET", f"{api_url}/items/{item_id}", headers=acme_headers)
    check("GET /items/{itemId} reads acme item", code == 200 and fetched.get("item", {}).get("item_id") == item_id)

    code, updated = http_json(
        "PUT",
        f"{api_url}/items/{item_id}",
        headers=acme_headers,
        payload={"status": "DONE"},
    )
    check("PUT /items/{itemId} updates item status", code == 200 and updated.get("item", {}).get("status") == "DONE")

    code, deleted = http_json("DELETE", f"{api_url}/items/{temp_id}", headers=acme_headers)
    check("DELETE /items/{itemId} deletes temporary item", code == 200 and deleted.get("deleted") is True)

    # 5. Cross-tenant & API key isolation sanity checks
    beta_headers = {"Authorization": f"Bearer {beta_token}", "x-api-key": beta_key}
    code, _ = http_json("GET", f"{api_url}/items/{item_id}", headers=beta_headers)
    check("Cross-tenant GET /items/{acme_item} by beta blocked with 404", code == 404, f"status={code}")

    code, _ = http_json(
        "GET",
        f"{api_url}/items",
        headers={"Authorization": f"Bearer {acme_token}", "x-api-key": beta_key},
    )
    check("API key mismatch (acme JWT + beta key) blocked with 403", code == 403, f"status={code}")

    code, beta_list = http_json("GET", f"{api_url}/items", headers=beta_headers)
    check("GET /items for beta stays isolated", code == 200 and all(i.get("PK") == "TENANT#beta" for i in beta_list.get("items", [])))

    # 6. Tenant usage metering endpoint
    code, usage = http_json("GET", f"{api_url}/tenant/usage", headers=acme_headers)
    check(
        "GET /tenant/usage returns metering metrics",
        code == 200 and len(usage.get("daily_usage", [])) >= 1,
        f"current_items={usage.get('current_items')}",
    )

    print("=================================================================")
    print(f" Summary: PASS={passed} | FAIL={failed}")
    print("=================================================================")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
