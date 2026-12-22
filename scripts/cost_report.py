#!/usr/bin/env python3
"""Per-Tenant Cost Report generator powered by AWS CloudWatch Logs Insights.

Queries structured TENANT_USAGE JSON logs emitted by ItemsFunction and estimates
monthly/period cost per tenant using us-east-1 On-Demand pricing:
  - API Gateway REST API: $3.50 / 1,000,000 requests
  - AWS Lambda:           $0.20 / 1,000,000 requests + $0.0000166667 / GB-second
  - DynamoDB On-Demand:   $0.25 / 1,000,000 RCU + $1.25 / 1,000,000 WCU
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import boto3

ALLOWED_REGIONS = {"us-east-1", "us-west-2"}

PRICE_APIGW_PER_REQ = 3.50 / 1_000_000
PRICE_LAMBDA_PER_REQ = 0.20 / 1_000_000
PRICE_LAMBDA_PER_GB_SEC = 0.0000166667
PRICE_DDB_PER_RCU = 0.25 / 1_000_000
PRICE_DDB_PER_WCU = 1.25 / 1_000_000

INSIGHTS_QUERY = """
fields tenant_id, plan, status_code, duration_ms, memory_mb, dynamodb_rcu, dynamodb_wcu, security_event
| filter event_type = "TENANT_USAGE"
| stats count(*) as requests,
        sum(status_code >= 400 and status_code < 500) as errors_4xx,
        sum(ispresent(security_event)) as security_events,
        sum(duration_ms) as total_duration_ms,
        avg(memory_mb) as avg_memory_mb,
        sum(dynamodb_rcu) as total_rcu,
        sum(dynamodb_wcu) as total_wcu
  by tenant_id, plan
| sort requests desc
""".strip()


def _to_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def calculate_tenant_costs(raw_rows: list[list[dict[str, str]]]) -> list[dict[str, Any]]:
    """Convert CloudWatch Logs Insights query result rows into per-tenant cost records."""
    records: list[dict[str, Any]] = []
    for row in raw_rows:
        kv = {entry.get("field", ""): entry.get("value", "") for entry in row}
        tenant_id = str(kv.get("tenant_id", "")).strip()
        if not tenant_id:
            continue

        plan = str(kv.get("plan", "UNKNOWN")).strip() or "UNKNOWN"
        requests = _to_int(kv.get("requests"))
        errors_4xx = _to_int(kv.get("errors_4xx"))
        security_events = _to_int(kv.get("security_events"))
        duration_ms = _to_float(kv.get("total_duration_ms"))
        memory_mb = _to_float(kv.get("avg_memory_mb"), 256.0) or 256.0
        rcu = _to_float(kv.get("total_rcu"))
        wcu = _to_float(kv.get("total_wcu"))

        gb_seconds = (memory_mb / 1024.0) * (duration_ms / 1000.0)
        apigw_cost = requests * PRICE_APIGW_PER_REQ
        lambda_cost = (requests * PRICE_LAMBDA_PER_REQ) + (gb_seconds * PRICE_LAMBDA_PER_GB_SEC)
        ddb_cost = (rcu * PRICE_DDB_PER_RCU) + (wcu * PRICE_DDB_PER_WCU)
        total_cost = apigw_cost + lambda_cost + ddb_cost

        records.append(
            {
                "tenant_id": tenant_id,
                "plan": plan,
                "requests": requests,
                "errors_4xx": errors_4xx,
                "security_events": security_events,
                "total_duration_ms": round(duration_ms, 2),
                "gb_seconds": round(gb_seconds, 6),
                "rcu": round(rcu, 2),
                "wcu": round(wcu, 2),
                "apigw_usd": round(apigw_cost, 6),
                "lambda_usd": round(lambda_cost, 6),
                "dynamodb_usd": round(ddb_cost, 6),
                "total_usd": round(total_cost, 6),
            }
        )

    return sorted(records, key=lambda r: (-r["total_usd"], -r["requests"], r["tenant_id"]))


def render_markdown_report(
    records: list[dict[str, Any]],
    *,
    account_id: str,
    region: str,
    log_group: str,
    hours: int,
    generated_at: str,
) -> str:
    lines = [
        "# Per-Tenant Cost Report (CloudWatch Logs Insights)",
        "",
        f"- **Account ID:** `{account_id}` | **Region:** `{region}`",
        f"- **Log Group:** `{log_group}`",
        f"- **Window:** Last `{hours}` hours | **Generated (UTC+7):** `{generated_at}`",
        "",
        "| Tenant | Plan | Requests | 4XX | Security Events | Duration (ms) | Lambda GB-s | RCU | WCU | API GW ($) | Lambda ($) | DDB ($) | Total ($) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    if not records:
        lines.append("| *(no data)* | - | 0 | 0 | 0 | 0.00 | 0.000000 | 0.00 | 0.00 | 0.000000 | 0.000000 | 0.000000 | 0.000000 |")
        return "\n".join(lines) + "\n"

    total_reqs = sum(r["requests"] for r in records)
    total_4xx = sum(r["errors_4xx"] for r in records)
    total_sec = sum(r["security_events"] for r in records)
    total_dur = sum(r["total_duration_ms"] for r in records)
    total_gbs = sum(r["gb_seconds"] for r in records)
    total_rcu = sum(r["rcu"] for r in records)
    total_wcu = sum(r["wcu"] for r in records)
    total_apigw = sum(r["apigw_usd"] for r in records)
    total_lambda = sum(r["lambda_usd"] for r in records)
    total_ddb = sum(r["dynamodb_usd"] for r in records)
    total_usd = sum(r["total_usd"] for r in records)

    for r in records:
        lines.append(
            f"| `{r['tenant_id']}` | `{r['plan']}` | {r['requests']} | {r['errors_4xx']} | {r['security_events']} | "
            f"{r['total_duration_ms']:.2f} | {r['gb_seconds']:.6f} | {r['rcu']:.2f} | {r['wcu']:.2f} | "
            f"{r['apigw_usd']:.6f} | {r['lambda_usd']:.6f} | {r['dynamodb_usd']:.6f} | {r['total_usd']:.6f} |"
        )
    lines.append(
        f"| **Total** | **—** | **{total_reqs}** | **{total_4xx}** | **{total_sec}** | "
        f"**{total_dur:.2f}** | **{total_gbs:.6f}** | **{total_rcu:.2f}** | **{total_wcu:.2f}** | "
        f"**{total_apigw:.6f}** | **{total_lambda:.6f}** | **{total_ddb:.6f}** | **{total_usd:.6f}** |"
    )
    return "\n".join(lines) + "\n"


def resolve_log_group(region: str, stack_name: str, outputs_path: Path, explicit: str | None) -> str:
    if explicit:
        return explicit
    if outputs_path.exists():
        data = json.loads(outputs_path.read_text(encoding="utf-8"))
        if data.get("items_log_group"):
            return str(data["items_log_group"])
    cfn = boto3.client("cloudformation", region_name=region)
    resp = cfn.describe_stacks(StackName=stack_name)
    outputs = {o["OutputKey"]: o["OutputValue"] for o in resp["Stacks"][0].get("Outputs", [])}
    return outputs.get("ItemsLogGroupName", f"/aws/lambda/{stack_name}-ItemsFunction")


def run_insights_query(
    logs_client: Any,
    log_group: str,
    hours: int,
    timeout_seconds: int = 60,
) -> list[list[dict[str, str]]]:
    end_ts = int(time.time())
    start_ts = end_ts - (hours * 3600)
    started = logs_client.start_query(
        logGroupName=log_group,
        startTime=start_ts,
        endTime=end_ts,
        queryString=INSIGHTS_QUERY,
    )
    query_id = started["queryId"]

    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        resp = logs_client.get_query_results(queryId=query_id)
        status = resp.get("status")
        if status == "Complete":
            return resp.get("results", [])
        if status in ("Failed", "Cancelled", "Timeout", "Unknown"):
            raise RuntimeError(f"CloudWatch Logs Insights query ended with status: {status}")
        time.sleep(1.5)
    raise TimeoutError(f"CloudWatch Logs Insights query timed out after {timeout_seconds}s")


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate per-tenant cost report from CloudWatch Logs Insights.")
    parser.add_argument("--region", default=os.environ.get("AWS_REGION", "us-east-1"))
    parser.add_argument("--stack-name", default=os.environ.get("STACK_NAME", "MultiTenantSaaS-CFN"))
    parser.add_argument("--outputs-file", default="/tmp/week3_cfn_outputs.json")
    parser.add_argument("--log-group", default=None)
    parser.add_argument("--hours", type=int, default=168)
    parser.add_argument("--out-md", default=None)
    parser.add_argument("--out-json", default=None)
    args = parser.parse_args()

    if args.region not in ALLOWED_REGIONS:
        print(f"[ERROR] Region '{args.region}' is not allowed in Learner Lab.", file=sys.stderr)
        return 1
    if args.hours <= 0:
        print("[ERROR] --hours must be a positive integer.", file=sys.stderr)
        return 1

    account_id = boto3.client("sts", region_name=args.region).get_caller_identity()["Account"]
    log_group = resolve_log_group(args.region, args.stack_name, Path(args.outputs_file), args.log_group)
    logs_client = boto3.client("logs", region_name=args.region)

    raw_rows = run_insights_query(logs_client, log_group, args.hours)
    records = calculate_tenant_costs(raw_rows)
    generated_at = datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m-%d %H:%M:%S %z")
    md_text = render_markdown_report(
        records,
        account_id=account_id,
        region=args.region,
        log_group=log_group,
        hours=args.hours,
        generated_at=generated_at,
    )
    print(md_text)

    if args.out_md:
        out_md = Path(args.out_md)
        out_md.parent.mkdir(parents=True, exist_ok=True)
        out_md.write_text(md_text, encoding="utf-8")
    if args.out_json:
        out_json = Path(args.out_json)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(
            json.dumps(
                {
                    "account_id": account_id,
                    "region": args.region,
                    "log_group": log_group,
                    "window_hours": args.hours,
                    "generated_at": generated_at,
                    "tenants": records,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
