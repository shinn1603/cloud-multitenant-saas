#!/usr/bin/env python3
"""Seed sample multi-tenant records (acme, beta, globex) into DynamoDB MultiTenantSaaSData."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import boto3

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from shared.jwt_utils import hash_password  # noqa: E402

ALLOWED_REGIONS = {"us-east-1", "us-west-2"}


def build_seed_records(
    api_key_ids: dict[str, str],
    demo_password: str,
    now_iso: str,
) -> list[dict[str, Any]]:
    """Build METADATA and USER records for acme (FREE), beta (PRO), and globex (SUSPENDED)."""
    if len(demo_password) < 8:
        raise ValueError("demo_password must be at least 8 characters long")

    tenants = [
        {
            "tenant_id": "acme",
            "name": "Acme Corp",
            "plan": "FREE",
            "max_items": 5,
            "status": "ACTIVE",
            "username": "alice",
            "role": "ADMIN",
        },
        {
            "tenant_id": "beta",
            "name": "Beta LLC",
            "plan": "PRO",
            "max_items": 100,
            "status": "ACTIVE",
            "username": "bob",
            "role": "ADMIN",
        },
        {
            "tenant_id": "globex",
            "name": "Globex Industries",
            "plan": "FREE",
            "max_items": 5,
            "status": "SUSPENDED",
            "username": "charlie",
            "role": "ADMIN",
        },
    ]

    records: list[dict[str, Any]] = []
    for t in tenants:
        tid = t["tenant_id"]
        api_key_id = str(api_key_ids.get(tid, "")).strip()
        if t["status"] == "ACTIVE" and not api_key_id:
            raise ValueError(f"Missing api_key_id for active tenant '{tid}'")
        records.append(
            {
                "PK": f"TENANT#{tid}",
                "SK": "METADATA",
                "tenant_id": tid,
                "name": t["name"],
                "plan": t["plan"],
                "api_key_id": api_key_id,
                "max_items": t["max_items"],
                "status": t["status"],
                "created_at": now_iso,
            }
        )
        pw_hash, salt = hash_password(demo_password)
        records.append(
            {
                "PK": f"TENANT#{tid}",
                "SK": f"USER#{t['username']}",
                "username": t["username"],
                "password_hash": pw_hash,
                "salt": salt,
                "role": t["role"],
                "created_at": now_iso,
            }
        )
    return records


def resolve_demo_password(cli_value: str | None) -> str:
    """Resolve demo password from CLI/env/interactive prompt without hardcoding in Git."""
    pw = cli_value or os.environ.get("DEMO_TENANT_PASSWORD", "")
    if not pw and sys.stdin.isatty():
        pw = getpass.getpass("Enter demo tenant password (min 8 chars): ")
    if len(pw) < 8:
        raise ValueError("Set DEMO_TENANT_PASSWORD (>= 8 chars) or pass --demo-password.")
    return pw


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed sample tenants into MultiTenantSaaSData.")
    parser.add_argument("--region", default=os.environ.get("AWS_REGION", "us-east-1"))
    parser.add_argument("--table-name", default=os.environ.get("TABLE_NAME", "MultiTenantSaaSData"))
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

    outputs_path = Path(args.outputs_file)
    if not outputs_path.exists():
        print(f"[ERROR] Outputs file not found: {outputs_path}. Run week2_deploy.sh first.", file=sys.stderr)
        return 1

    outputs = json.loads(outputs_path.read_text(encoding="utf-8"))
    api_key_ids = outputs.get("api_key_ids", {})

    table = boto3.resource("dynamodb", region_name=args.region).Table(args.table_name)
    now_iso = datetime.now(timezone.utc).isoformat()
    records = build_seed_records(api_key_ids, demo_password, now_iso)

    for rec in records:
        table.put_item(Item=rec)
        print(f"[UPSERT] PK={rec['PK']} | SK={rec['SK']}")

    print(f"[OK] Seeded {len(records)} items into {args.table_name} ({args.region}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
