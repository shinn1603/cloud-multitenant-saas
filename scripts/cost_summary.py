#!/usr/bin/env python3
"""Query AWS Cost Explorer by service for the current month (with graceful Learner Lab fallback)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import ClientError

ALLOWED_REGIONS = {"us-east-1", "us-west-2"}


def aggregate_ce_by_service(ce_response: dict[str, Any]) -> list[dict[str, Any]]:
    """Aggregate UnblendedCost by AWS service across Cost Explorer time periods."""
    totals: dict[str, float] = {}
    for period in ce_response.get("ResultsByTime", []):
        for group in period.get("Groups", []):
            service = str(group.get("Keys", ["Unknown"])[0])
            amount = float(group.get("Metrics", {}).get("UnblendedCost", {}).get("Amount", "0") or 0.0)
            totals[service] = totals.get(service, 0.0) + amount
    rows = [{"service": svc, "usd": round(cost, 6)} for svc, cost in totals.items() if cost > 0.0]
    return sorted(rows, key=lambda r: (-r["usd"], r["service"]))


def render_cost_summary_md(
    rows: list[dict[str, Any]],
    *,
    account_id: str,
    start_date: str,
    end_date: str,
    note: str = "",
) -> str:
    lines = [
        "# AWS Account Cost Summary (Cost Explorer)",
        "",
        f"- **Account ID:** `{account_id}`",
        f"- **Period:** `{start_date}` to `{end_date}` (UTC)",
        "",
        "| AWS Service | Unblended Cost (USD) |",
        "|---|---:|",
    ]
    if note:
        lines.append(f"| *{note}* | $0.000000 |")
        return "\n".join(lines) + "\n"
    if not rows:
        lines.append("| *(No billed usage > $0.000000 in this period)* | $0.000000 |")
        return "\n".join(lines) + "\n"

    total = sum(r["usd"] for r in rows)
    for r in rows:
        lines.append(f"| {r['service']} | ${r['usd']:.6f} |")
    lines.append(f"| **Total** | **${total:.6f}** |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch AWS Cost Explorer summary by service.")
    parser.add_argument("--region", default=os.environ.get("AWS_REGION", "us-east-1"))
    parser.add_argument("--start-date", default=None, help="YYYY-MM-DD (default: 1st of current month)")
    parser.add_argument("--end-date", default=None, help="YYYY-MM-DD exclusive (default: tomorrow UTC)")
    parser.add_argument("--out-md", default=None)
    args = parser.parse_args()

    if args.region not in ALLOWED_REGIONS:
        print(f"[ERROR] Region '{args.region}' is not allowed in Learner Lab.", file=sys.stderr)
        return 1

    now_utc = datetime.now(timezone.utc)
    start_date = args.start_date or now_utc.strftime("%Y-%m-01")
    end_date = args.end_date or (now_utc + timedelta(days=1)).strftime("%Y-%m-%d")
    account_id = boto3.client("sts", region_name=args.region).get_caller_identity()["Account"]

    ce = boto3.client("ce", region_name="us-east-1")
    note = ""
    rows: list[dict[str, Any]] = []
    try:
        resp = ce.get_cost_and_usage(
            TimePeriod={"Start": start_date, "End": end_date},
            Granularity="MONTHLY",
            Metrics=["UnblendedCost"],
            GroupBy=[{"Type": "DIMENSION", "Key": "SERVICE"}],
        )
        rows = aggregate_ce_by_service(resp)
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "ClientError")
        note = f"Cost Explorer API unavailable in Learner Lab ({code}); verify in Billing Console"

    md = render_cost_summary_md(
        rows,
        account_id=account_id,
        start_date=start_date,
        end_date=end_date,
        note=note,
    )
    print(md)
    if args.out_md:
        out_path = Path(args.out_md)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(md, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
