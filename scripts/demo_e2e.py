#!/usr/bin/env python3
"""End-to-End Demo & Full Regression Verification for Multi-Tenant SaaS (Week 4).

Runs 3 sequential stages against the deployed CloudFormation stack:
  1. Infrastructure compliance: CloudFormation status, detect-stack-drift, and 3-tag audit
  2. Live multi-tenant API walkthrough: health, JWT login, isolated CRUD, cross-tenant
     attack blocks (401/403/404), FREE vs PRO burst throttling (429 vs 200), cleanup
  3. Observability & cost: CloudWatch Alarm states + live Per-Tenant Cost Report

Never hardcodes passwords or prints raw JWTs / API key values.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import boto3

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from cost_report import (  # noqa: E402
    calculate_tenant_costs,
    render_markdown_report,
    run_insights_query,
)
from week3_security_test import (  # noqa: E402
    ALLOWED_REGIONS,
    build_alg_none_token,
    http_json,
    resolve_demo_password,
    run_burst,
)

REQUIRED_TAGS = {
    "Project": "MultiTenantSaaS",
    "Owner": "24110343",
    "Environment": "Development",
}


def check_required_tags(actual_tags: dict[str, str], required: dict[str, str] | None = None) -> list[str]:
    """Return list of missing or mismatched 'Key=Expected' tag requirements."""
    expected = required or REQUIRED_TAGS
    problems: list[str] = []
    for key, val in expected.items():
        if actual_tags.get(key) != val:
            problems.append(f"{key}={val} (got {actual_tags.get(key)!r})")
    return problems


def detect_stack_drift(
    cfn: Any,
    stack_name: str,
    timeout_seconds: int = 90,
) -> tuple[str, int, list[str]]:
    """Start CloudFormation stack drift detection and return (status, count, drifted_ids)."""
    detection_id = cfn.detect_stack_drift(StackName=stack_name)["StackDriftDetectionId"]
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        status = cfn.describe_stack_drift_detection_status(StackDriftDetectionId=detection_id)
        det_state = status.get("DetectionStatus")
        if det_state in ("DETECTION_COMPLETE", "DETECTION_FAILED"):
            drift_status = str(status.get("StackDriftStatus", "UNKNOWN"))
            drifted_count = int(status.get("DriftedStackResourceCount", 0))
            drifted_ids: list[str] = []
            if drifted_count > 0:
                drifts = cfn.describe_stack_resource_drifts(
                    StackName=stack_name,
                    StackResourceDriftStatusFilters=["MODIFIED", "DELETED"],
                ).get("StackResourceDrifts", [])
                drifted_ids = [
                    f"{d.get('LogicalResourceId')}({d.get('StackResourceDriftStatus')})"
                    for d in drifts
                ]
            return drift_status, drifted_count, drifted_ids
        time.sleep(2.0)
    raise TimeoutError(f"Stack drift detection timed out after {timeout_seconds}s")


def audit_stack_tags(
    region: str,
    account_id: str,
    outputs: dict[str, str],
) -> dict[str, list[str]]:
    """Verify Project/Owner/Environment tags across Lambdas, DynamoDB table, and S3 bucket."""
    issues: dict[str, list[str]] = {}

    lam = boto3.client("lambda", region_name=region)
    for out_key in ("AuthFunctionName", "AuthorizerFunctionName", "ItemsFunctionName"):
        fn_name = outputs.get(out_key, "")
        if not fn_name:
            issues[out_key] = ["Missing CloudFormation output"]
            continue
        fn_arn = lam.get_function(FunctionName=fn_name)["Configuration"]["FunctionArn"]
        tags = lam.list_tags(Resource=fn_arn).get("Tags", {})
        problems = check_required_tags(tags)
        if problems:
            issues[fn_name] = problems

    table_name = outputs.get("TableName", "")
    if table_name:
        ddb = boto3.client("dynamodb", region_name=region)
        table_arn = ddb.describe_table(TableName=table_name)["Table"]["TableArn"]
        raw_tags = ddb.list_tags_of_resource(ResourceArn=table_arn).get("Tags", [])
        tag_map = {t["Key"]: t["Value"] for t in raw_tags}
        problems = check_required_tags(tag_map)
        if problems:
            issues[f"dynamodb:{table_name}"] = problems

    bucket_name = f"saas-artifacts-{account_id}-{region}"
    s3 = boto3.client("s3", region_name=region)
    raw_s3_tags = s3.get_bucket_tagging(Bucket=bucket_name).get("TagSet", [])
    s3_tag_map = {t["Key"]: t["Value"] for t in raw_s3_tags}
    problems = check_required_tags(s3_tag_map)
    if problems:
        issues[f"s3:{bucket_name}"] = problems

    return issues


def main() -> int:
    parser = argparse.ArgumentParser(description="Run E2E demo and full regression suite on AWS.")
    parser.add_argument("--region", default=os.environ.get("AWS_REGION", "us-east-1"))
    parser.add_argument("--stack-name", default=os.environ.get("STACK_NAME", "MultiTenantSaaS-CFN"))
    parser.add_argument("--demo-password", default=None)
    parser.add_argument("--cost-hours", type=int, default=168)
    parser.add_argument("--skip-cost-report", action="store_true")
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
    cfn = boto3.client("cloudformation", region_name=args.region)
    stack = cfn.describe_stacks(StackName=args.stack_name)["Stacks"][0]
    outputs = {o["OutputKey"]: o["OutputValue"] for o in stack.get("Outputs", [])}
    api_url = outputs["ApiUrl"].rstrip("/")

    apigw = boto3.client("apigateway", region_name=args.region)
    acme_key = apigw.get_api_key(apiKey=outputs["AcmeApiKeyId"], includeValue=True)["value"]
    beta_key = apigw.get_api_key(apiKey=outputs["BetaApiKeyId"], includeValue=True)["value"]

    now_hcm = datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m-%d %H:%M:%S %z")
    print("=================================================================")
    print(" Week 4 E2E Demo & Regression Suite — Serverless Multi-Tenant SaaS")
    print(f" Account ID       : {account_id} | Region: {args.region}")
    print(f" Stack Name       : {args.stack_name} ({stack.get('StackStatus')})")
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

    # --- Phase 1: CloudFormation Status, Drift & Tag Audit ---
    print("\n--- [1/3] Infrastructure, Stack Drift & Tag Compliance ---")
    stack_status = str(stack.get("StackStatus", ""))
    check(
        "CloudFormation stack is healthy",
        stack_status in ("CREATE_COMPLETE", "UPDATE_COMPLETE"),
        f"status={stack_status}",
    )

    drift_status, drifted_count, drifted_ids = detect_stack_drift(cfn, args.stack_name)
    drift_detail = f"drift={drift_status}, drifted_resources={drifted_count}"
    if drifted_ids:
        drift_detail += f", resources={drifted_ids}"
    check(
        "CloudFormation stack drift check completed",
        drift_status == "IN_SYNC" and drifted_count == 0,
        drift_detail,
    )

    tag_issues = audit_stack_tags(args.region, account_id, outputs)
    check(
        "All core resources carry Project/Owner/Environment tags",
        len(tag_issues) == 0,
        "all 5 targets compliant" if not tag_issues else f"issues={tag_issues}",
    )

    # --- Phase 2: End-to-End Multi-Tenant API Walkthrough ---
    print("\n--- [2/3] Live Multi-Tenant API & Security Walkthrough ---")

    def http_paced(method: str, url: str, **kwargs: Any) -> tuple[int, dict[str, Any]]:
        for attempt in range(3):
            code, body = http_json(method, url, **kwargs)
            if code != 429 or attempt == 2:
                return code, body
            time.sleep(1.0)
        return 429, {}

    c, health = http_json("GET", f"{api_url}/health")
    check("GET /health returns 200 (no Cognito)", c == 200 and health.get("auth_mode") == "self-issued-hs256-jwt")

    c, acme_login = http_json(
        "POST", f"{api_url}/auth/login",
        payload={"tenant_id": "acme", "username": "alice", "password": demo_password},
    )
    acme_token = acme_login.get("access_token", "")
    check("POST /auth/login acme (FREE) issues HS256 JWT", c == 200 and bool(acme_token))

    c, beta_login = http_json(
        "POST", f"{api_url}/auth/login",
        payload={"tenant_id": "beta", "username": "bob", "password": demo_password},
    )
    beta_token = beta_login.get("access_token", "")
    check("POST /auth/login beta (PRO) issues HS256 JWT", c == 200 and bool(beta_token))

    c, _ = http_json(
        "POST", f"{api_url}/auth/login",
        payload={"tenant_id": "globex", "username": "charlie", "password": demo_password},
    )
    check("Suspended tenant globex blocked with 403", c == 403, f"status={c}")

    if not acme_token or not beta_token:
        print("[ERROR] Login failed; aborting remaining API checks.", file=sys.stderr)
        return 1

    acme_headers = {"Authorization": f"Bearer {acme_token}", "x-api-key": acme_key}
    beta_headers = {"Authorization": f"Bearer {beta_token}", "x-api-key": beta_key}

    # Clear any leftover temporary demo items so acme stays below FREE quota (max_items=5)
    c_list, existing_acme = http_paced("GET", f"{api_url}/items", headers=acme_headers)
    if c_list == 200 and existing_acme.get("count", 0) >= 5:
        for old_item in existing_acme.get("items", []):
            if str(old_item.get("title", "")).startswith(("Week4 E2E Demo", "Quota Test")):
                time.sleep(0.55)
                http_paced("DELETE", f"{api_url}/items/{old_item['item_id']}", headers=acme_headers)

    # CRUD lifecycle for acme
    c, created = http_paced(
        "POST", f"{api_url}/items", headers=acme_headers,
        payload={"title": "Week4 E2E Demo Item", "content": "Verified end-to-end"},
    )
    demo_item_id = created.get("item", {}).get("item_id", "")
    check("POST /items creates acme demo item", c == 201 and bool(demo_item_id), f"item_id={demo_item_id}")

    c, updated = http_paced(
        "PUT", f"{api_url}/items/{demo_item_id}", headers=acme_headers,
        payload={"status": "DONE"},
    )
    check("PUT /items/{itemId} updates acme item", c == 200 and updated.get("item", {}).get("status") == "DONE")

    # Cross-tenant attacks & token abuse
    c, _ = http_json(
        "GET", f"{api_url}/items",
        headers={"Authorization": f"Bearer {build_alg_none_token()}", "x-api-key": acme_key},
    )
    check("Forged alg:none JWT blocked (401)", c == 401, f"status={c}")

    c, _ = http_json("GET", f"{api_url}/items/{demo_item_id}", headers=beta_headers)
    check("Cross-tenant GET acme item by beta blocked (404)", c == 404, f"status={c}")

    c, _ = http_paced(
        "POST", f"{api_url}/items", headers=acme_headers,
        payload={"tenantId": "beta", "title": "Spoofed"},
    )
    check("Spoofed tenantId blocked (403)", c == 403, f"status={c}")

    c, _ = http_json(
        "GET", f"{api_url}/items",
        headers={"Authorization": f"Bearer {acme_token}", "x-api-key": beta_key},
    )
    check("API Key mismatch (acme JWT + beta key) blocked (403)", c == 403, f"status={c}")

    # Clean up demo item before burst test
    time.sleep(0.55)
    c, deleted = http_paced("DELETE", f"{api_url}/items/{demo_item_id}", headers=acme_headers)
    check("DELETE /items/{itemId} cleans up demo item", c == 200 and deleted.get("deleted") is True)

    time.sleep(0.55)
    c, usage = http_paced("GET", f"{api_url}/tenant/usage", headers=acme_headers)
    check("GET /tenant/usage returns metering summary", c == 200 and len(usage.get("daily_usage", [])) >= 1)

    # Plan-based burst throttling (<= 6 concurrent workers)
    free_dist = run_burst(f"{api_url}/items", acme_headers, 20, max_workers=6)
    check("FREE plan burst triggers HTTP 429", free_dist.get(429, 0) > 0, f"statuses={free_dist}")

    pro_dist = run_burst(f"{api_url}/items", beta_headers, 12, max_workers=6)
    check("PRO plan burst succeeds without 429", pro_dist.get(429, 0) == 0 and pro_dist.get(200, 0) == 12, f"statuses={pro_dist}")

    # --- Phase 3: CloudWatch Alarms & Per-Tenant Cost Report ---
    print("\n--- [3/3] CloudWatch Alarms & Per-Tenant Cost Report ---")
    cw = boto3.client("cloudwatch", region_name=args.region)
    alarms = cw.describe_alarms(AlarmNamePrefix=f"{args.stack_name}-").get("MetricAlarms", [])
    alarm_states = [f"{a['AlarmName']}={a.get('StateValue')}" for a in alarms]
    ok_alarms = [a["AlarmName"] for a in alarms if a.get("StateValue") == "OK"]
    check(
        "All 3 CloudWatch Alarms are in OK state",
        len(alarms) >= 3 and len(ok_alarms) == len(alarms),
        f"ok={len(ok_alarms)}/{len(alarms)} ({', '.join(alarm_states)})",
    )

    if not args.skip_cost_report:
        log_group = outputs.get("ItemsLogGroupName", f"/aws/lambda/{args.stack_name}-ItemsFunction")
        logs_client = boto3.client("logs", region_name=args.region)
        raw_rows = run_insights_query(logs_client, log_group, args.cost_hours)
        records = calculate_tenant_costs(raw_rows)
        check("CloudWatch Logs Insights cost query returned tenant metrics", len(records) >= 1, f"tenants={len(records)}")
        print()
        print(
            render_markdown_report(
                records,
                account_id=account_id,
                region=args.region,
                log_group=log_group,
                hours=args.cost_hours,
                generated_at=now_hcm,
            )
        )

    print("=================================================================")
    print(f" E2E Regression Summary: PASS={passed} | FAIL={failed}")
    print("=================================================================")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
