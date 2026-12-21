#!/usr/bin/env python3
"""Live AWS security & throttling test suite for Multi-Tenant SaaS (CloudFormation stack).

Tests:
  1. Missing / malformed / alg:none / tampered-signature JWT -> 401
  2. Suspended tenant login (globex) -> 403
  3. Cross-tenant GET / PUT / DELETE on another tenant's item -> 404 (data remains intact)
  4. Tenant ID spoofing in query string and JSON body (tenant_id / tenantId / PK) -> 403
  5. Cross-tenant JWT + API Key mismatch (both directions) -> 403
  6. FREE plan item quota limit (max_items=5) -> 403 on excess POST
  7. Plan-based burst throttling (<= 6 concurrent workers): FREE triggers 429, PRO succeeds

Never logs JWT tokens or raw API key values.
"""

from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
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


def resolve_demo_password(cli_value: str | None) -> str:
    pw = cli_value or os.environ.get("DEMO_TENANT_PASSWORD", "")
    if not pw and sys.stdin.isatty():
        pw = getpass.getpass("Enter demo tenant password (min 8 chars): ")
    if len(pw) < 8:
        raise ValueError("Set DEMO_TENANT_PASSWORD (>= 8 chars) or pass --demo-password.")
    return pw


def resolve_stack_config(
    region: str,
    stack_name: str,
    outputs_path: Path,
) -> tuple[str, dict[str, str]]:
    if outputs_path.exists():
        data = json.loads(outputs_path.read_text(encoding="utf-8"))
        if data.get("api_url") and data.get("api_key_ids"):
            return data["api_url"].rstrip("/"), data["api_key_ids"]

    cfn = boto3.client("cloudformation", region_name=region)
    resp = cfn.describe_stacks(StackName=stack_name)
    outputs = {o["OutputKey"]: o["OutputValue"] for o in resp["Stacks"][0].get("Outputs", [])}
    return (
        outputs["ApiUrl"].rstrip("/"),
        {
            "acme": outputs["AcmeApiKeyId"],
            "beta": outputs["BetaApiKeyId"],
            "globex": outputs["GlobexApiKeyId"],
        },
    )


def build_alg_none_token() -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode("ascii")
    payload = base64.urlsafe_b64encode(
        b'{"sub":"alice","tenant_id":"acme","plan":"PRO","exp":9999999999}'
    ).rstrip(b"=").decode("ascii")
    return f"{header}.{payload}."


def run_burst(url: str, headers: dict[str, str], total_requests: int, max_workers: int = 6) -> dict[int, int]:
    """Send controlled concurrent GET requests (<= 6 workers) to respect Lab Lambda concurrency."""
    workers = min(max_workers, 6)
    counts: dict[int, int] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(http_json, "GET", url, headers=headers) for _ in range(total_requests)]
        for fut in as_completed(futures):
            code, _ = fut.result()
            counts[code] = counts.get(code, 0) + 1
    return dict(sorted(counts.items()))


def main() -> int:
    parser = argparse.ArgumentParser(description="Live cross-tenant security & throttling tests on AWS.")
    parser.add_argument("--region", default=os.environ.get("AWS_REGION", "us-east-1"))
    parser.add_argument("--stack-name", default=os.environ.get("STACK_NAME", "MultiTenantSaaS-CFN"))
    parser.add_argument("--outputs-file", default="/tmp/week3_cfn_outputs.json")
    parser.add_argument("--demo-password", default=None)
    parser.add_argument("--burst-requests", type=int, default=20)
    args = parser.parse_args()

    if args.region not in ALLOWED_REGIONS:
        print(f"[ERROR] Region '{args.region}' is not allowed in Learner Lab.", file=sys.stderr)
        return 1

    try:
        demo_password = resolve_demo_password(args.demo_password)
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    account_id = boto3.client("sts", region_name=args.region).get_caller_identity()["Account"]
    api_url, key_ids = resolve_stack_config(args.region, args.stack_name, Path(args.outputs_file))
    apigw = boto3.client("apigateway", region_name=args.region)
    acme_key = apigw.get_api_key(apiKey=key_ids["acme"], includeValue=True)["value"]
    beta_key = apigw.get_api_key(apiKey=key_ids["beta"], includeValue=True)["value"]

    now_hcm = datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m-%d %H:%M:%S %z")
    print("=================================================================")
    print(" Week 3 Security & Throttling Suite — Multi-Tenant SaaS (CFN)")
    print(f" Account ID       : {account_id} | Region: {args.region}")
    print(f" Stack Name       : {args.stack_name}")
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

    # 1. Authenticate active tenants & block suspended tenant
    c, acme_login = http_json(
        "POST", f"{api_url}/auth/login",
        payload={"tenant_id": "acme", "username": "alice", "password": demo_password},
    )
    acme_token = acme_login.get("access_token", "")
    check("Login acme (FREE) succeeds", c == 200 and bool(acme_token), f"status={c}")

    c, beta_login = http_json(
        "POST", f"{api_url}/auth/login",
        payload={"tenant_id": "beta", "username": "bob", "password": demo_password},
    )
    beta_token = beta_login.get("access_token", "")
    check("Login beta (PRO) succeeds", c == 200 and bool(beta_token), f"status={c}")

    c, _ = http_json(
        "POST", f"{api_url}/auth/login",
        payload={"tenant_id": "globex", "username": "charlie", "password": demo_password},
    )
    check("Suspended tenant (globex) login blocked", c == 403, f"status={c}")

    if not acme_token or not beta_token:
        print("[ERROR] Cannot continue without valid acme/beta JWTs. Check seed password.", file=sys.stderr)
        return 1

    acme_headers = {"Authorization": f"Bearer {acme_token}", "x-api-key": acme_key}
    beta_headers = {"Authorization": f"Bearer {beta_token}", "x-api-key": beta_key}

    # 2. Token abuse tests (401)
    c, _ = http_json("GET", f"{api_url}/items", headers={"x-api-key": acme_key})
    check("Missing JWT returns 401", c == 401, f"status={c}")

    c, _ = http_json(
        "GET", f"{api_url}/items",
        headers={"Authorization": f"Bearer {build_alg_none_token()}", "x-api-key": acme_key},
    )
    check("Forged alg:none JWT returns 401", c == 401, f"status={c}")

    h, p, _ = acme_token.split(".")
    c, _ = http_json(
        "GET", f"{api_url}/items",
        headers={"Authorization": f"Bearer {h}.{p}.tamperedsig", "x-api-key": acme_key},
    )
    check("Tampered JWT signature returns 401", c == 401, f"status={c}")

    # Helper to pace FREE-plan calls gently (rate=2/s, burst=5) outside the intentional 429 burst test
    def http_paced(method: str, url: str, **kwargs: Any) -> tuple[int, dict[str, Any]]:
        for attempt in range(3):
            code, body = http_json(method, url, **kwargs)
            if code != 429 or attempt == 2:
                return code, body
            time.sleep(1.0)
        return 429, {}

    # 3. Cross-tenant CRUD isolation (create beta item, try GET/PUT/DELETE as acme)
    c, beta_item = http_json(
        "POST", f"{api_url}/items", headers=beta_headers,
        payload={"title": "Beta Secret Item", "content": "Confidential beta payload"},
    )
    beta_item_id = beta_item.get("item", {}).get("item_id", "")
    check("Create confidential item for beta", c == 201 and bool(beta_item_id), f"item_id={beta_item_id}")

    for method in ("GET", "PUT", "DELETE"):
        c, _ = http_paced(
            method, f"{api_url}/items/{beta_item_id}", headers=acme_headers,
            payload={"title": "Hijacked by acme"} if method == "PUT" else None,
        )
        check(f"Cross-tenant {method} beta item by acme blocked", c == 404, f"status={c}")

    c, beta_verify = http_json("GET", f"{api_url}/items/{beta_item_id}", headers=beta_headers)
    check(
        "Beta item intact after cross-tenant attempts",
        c == 200 and beta_verify.get("item", {}).get("title") == "Beta Secret Item",
    )

    # Clean up beta's temporary test item
    http_json("DELETE", f"{api_url}/items/{beta_item_id}", headers=beta_headers)

    # 4. Tenant ID spoofing (body & query, including camelCase tenantId & PK)
    c, _ = http_paced(
        "POST", f"{api_url}/items", headers=acme_headers,
        payload={"tenant_id": "beta", "title": "Spoofed write"},
    )
    check("Spoofed body tenant_id blocked (403)", c == 403, f"status={c}")

    c, _ = http_paced("GET", f"{api_url}/items?tenant_id=beta", headers=acme_headers)
    check("Spoofed query tenant_id blocked (403)", c == 403, f"status={c}")

    c, _ = http_paced(
        "POST", f"{api_url}/items", headers=acme_headers,
        payload={"tenantId": "beta", "title": "CamelCase spoof"},
    )
    check("Spoofed body tenantId blocked (403)", c == 403, f"status={c}")

    c, _ = http_paced("GET", f"{api_url}/items?PK=TENANT%23beta", headers=acme_headers)
    check("Spoofed query PK blocked (403)", c == 403, f"status={c}")

    # 5. API Key mismatch (both directions)
    c, _ = http_json(
        "GET", f"{api_url}/items",
        headers={"Authorization": f"Bearer {acme_token}", "x-api-key": beta_key},
    )
    check("API Key mismatch (acme JWT + beta PRO key) blocked", c == 403, f"status={c}")

    c, _ = http_paced(
        "GET", f"{api_url}/items",
        headers={"Authorization": f"Bearer {beta_token}", "x-api-key": acme_key},
    )
    check("API Key mismatch (beta JWT + acme FREE key) blocked", c == 403, f"status={c}")

    # 6. FREE plan item quota (max_items=5) -> fill up, expect 403 on 6th, then clean up created items
    created_acme_ids: list[str] = []
    c, existing_acme = http_paced("GET", f"{api_url}/items", headers=acme_headers)
    existing_count = existing_acme.get("count", 0) if c == 200 else 0
    for idx in range(max(0, 5 - existing_count)):
        time.sleep(0.55)
        cr, body = http_paced(
            "POST", f"{api_url}/items", headers=acme_headers,
            payload={"title": f"Quota Test #{idx + 1}"},
        )
        if cr == 201 and body.get("item", {}).get("item_id"):
            created_acme_ids.append(body["item"]["item_id"])

    time.sleep(0.55)
    c_over, _ = http_paced(
        "POST", f"{api_url}/items", headers=acme_headers,
        payload={"title": "Quota Overflow Item"},
    )
    check("FREE plan item quota (>5) blocked with 403", c_over == 403, f"status={c_over}")

    for item_id in created_acme_ids:
        time.sleep(0.55)
        http_paced("DELETE", f"{api_url}/items/{item_id}", headers=acme_headers)

    # 7. Controlled burst throttling test (<= 6 workers for Learner Lab Lambda concurrency)
    print(f"[INFO] Running FREE burst test ({args.burst_requests} reqs, max_workers=6)...")
    free_dist = run_burst(f"{api_url}/items", acme_headers, args.burst_requests, max_workers=6)
    free_429 = free_dist.get(429, 0)
    check("FREE plan burst triggers HTTP 429 throttling", free_429 > 0, f"statuses={free_dist}")

    print("[INFO] Running PRO burst test (12 reqs, max_workers=6)...")
    pro_dist = run_burst(f"{api_url}/items", beta_headers, 12, max_workers=6)
    pro_429 = pro_dist.get(429, 0)
    check("PRO plan handles burst without HTTP 429", pro_429 == 0 and pro_dist.get(200, 0) == 12, f"statuses={pro_dist}")

    print("=================================================================")
    print(f" Summary: PASS={passed} | FAIL={failed}")
    print("=================================================================")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
