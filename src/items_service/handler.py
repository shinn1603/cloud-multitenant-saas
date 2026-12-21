"""Items CRUD & Usage Lambda: enforces logical per-tenant isolation and plan quotas."""

from __future__ import annotations

import os
import sys
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

SRC_ROOT = Path(__file__).resolve().parents[1]
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from shared.http_utils import (  # noqa: E402
    emit_usage_log,
    extract_consumed_capacity,
    json_response,
    parse_json_body,
)

TABLE_NAME = os.environ.get("TABLE_NAME", "MultiTenantSaaSData")
_table = None


def _get_table():
    global _table
    if _table is None:
        dynamodb = boto3.resource("dynamodb")
        _table = dynamodb.Table(TABLE_NAME)
    return _table


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _today_key() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


ALLOWED_STATUSES = {"OPEN", "IN_PROGRESS", "DONE"}


def _record_daily_usage(
    table: Any,
    tenant_id: str,
    rcu: float,
    wcu: float,
    duration_ms: float,
) -> None:
    # DynamoDB rejects native Python floats; convert metering metrics to Decimal.
    table.update_item(
        Key={"PK": f"TENANT#{tenant_id}", "SK": f"USAGE#{_today_key()}"},
        UpdateExpression=(
            "ADD request_count :one, rcu_total :rcu, wcu_total :wcu, duration_ms_total :dur"
        ),
        ExpressionAttributeValues={
            ":one": Decimal("1"),
            ":rcu": Decimal(str(round(rcu, 4))),
            ":wcu": Decimal(str(round(wcu, 4))),
            ":dur": Decimal(str(round(duration_ms, 2))),
        },
    )


def _list_items(table: Any, tenant_id: str) -> tuple[dict[str, Any], float, float]:
    resp = table.query(
        KeyConditionExpression=Key("PK").eq(f"TENANT#{tenant_id}") & Key("SK").begins_with("ITEM#"),
        ReturnConsumedCapacity="TOTAL",
    )
    rcu, wcu = extract_consumed_capacity(resp, "query")
    items = resp.get("Items", [])
    return json_response(200, {"tenant_id": tenant_id, "count": len(items), "items": items}), rcu, wcu


def _create_item(
    table: Any,
    tenant_id: str,
    username: str,
    max_items: int,
    body: dict[str, Any],
) -> tuple[dict[str, Any], float, float]:
    title = str(body.get("title", "")).strip()
    if not title:
        return json_response(400, {"error": "title is required"}), 0.0, 0.0

    status = str(body.get("status", "OPEN")).upper()
    if status not in ALLOWED_STATUSES:
        return json_response(400, {"error": f"status must be one of {sorted(ALLOWED_STATUSES)}"}), 0.0, 0.0

    count_resp = table.query(
        KeyConditionExpression=Key("PK").eq(f"TENANT#{tenant_id}") & Key("SK").begins_with("ITEM#"),
        Select="COUNT",
        ConsistentRead=True,
        ReturnConsumedCapacity="TOTAL",
    )
    rcu, _ = extract_consumed_capacity(count_resp, "query")
    current_count = int(count_resp.get("Count", 0))
    if current_count >= max_items:
        return (
            json_response(
                403,
                {
                    "error": "Plan item quota exceeded",
                    "max_items": max_items,
                    "current_count": current_count,
                },
            ),
            rcu,
            0.0,
        )

    item_id = str(uuid.uuid4())[:8]
    now = _now_iso()
    item = {
        "PK": f"TENANT#{tenant_id}",
        "SK": f"ITEM#{item_id}",
        "item_id": item_id,
        "title": title,
        "content": str(body.get("content", "")),
        "status": status,
        "created_by": username,
        "created_at": now,
        "updated_at": now,
    }
    put_resp = table.put_item(
        Item=item,
        ConditionExpression="attribute_not_exists(PK)",
        ReturnConsumedCapacity="TOTAL",
    )
    _, wcu = extract_consumed_capacity(put_resp, "write")
    return json_response(201, {"item": item}), rcu, wcu


def _get_item(table: Any, tenant_id: str, item_id: str) -> tuple[dict[str, Any], float, float]:
    resp = table.get_item(
        Key={"PK": f"TENANT#{tenant_id}", "SK": f"ITEM#{item_id}"},
        ReturnConsumedCapacity="TOTAL",
    )
    rcu, _ = extract_consumed_capacity(resp, "get")
    item = resp.get("Item")
    if not item:
        return json_response(404, {"error": "Item not found for this tenant"}), rcu, 0.0
    return json_response(200, {"item": item}), rcu, 0.0


def _update_item(
    table: Any,
    tenant_id: str,
    item_id: str,
    body: dict[str, Any],
) -> tuple[dict[str, Any], float, float]:
    title = str(body.get("title", "")).strip()
    content = body.get("content")
    status = body.get("status")
    if not title and content is None and status is None:
        return json_response(400, {"error": "Nothing to update"}), 0.0, 0.0

    expr_parts = ["#updated_at = :updated_at"]
    names = {"#updated_at": "updated_at"}
    values: dict[str, Any] = {":updated_at": _now_iso()}

    if title:
        expr_parts.append("#title = :title")
        names["#title"] = "title"
        values[":title"] = title
    if content is not None:
        expr_parts.append("#content = :content")
        names["#content"] = "content"
        values[":content"] = str(content)
    if status is not None:
        normalized_status = str(status).upper()
        if normalized_status not in ALLOWED_STATUSES:
            return (
                json_response(400, {"error": f"status must be one of {sorted(ALLOWED_STATUSES)}"}),
                0.0,
                0.0,
            )
        expr_parts.append("#status = :status")
        names["#status"] = "status"
        values[":status"] = normalized_status

    try:
        resp = table.update_item(
            Key={"PK": f"TENANT#{tenant_id}", "SK": f"ITEM#{item_id}"},
            UpdateExpression="SET " + ", ".join(expr_parts),
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
            ConditionExpression="attribute_exists(PK) AND attribute_exists(SK)",
            ReturnValues="ALL_NEW",
            ReturnConsumedCapacity="TOTAL",
        )
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return json_response(404, {"error": "Item not found for this tenant"}), 0.0, 0.0
        raise

    _, wcu = extract_consumed_capacity(resp, "write")
    return json_response(200, {"item": resp.get("Attributes", {})}), 0.0, wcu


def _delete_item(table: Any, tenant_id: str, item_id: str) -> tuple[dict[str, Any], float, float]:
    try:
        resp = table.delete_item(
            Key={"PK": f"TENANT#{tenant_id}", "SK": f"ITEM#{item_id}"},
            ConditionExpression="attribute_exists(PK) AND attribute_exists(SK)",
            ReturnConsumedCapacity="TOTAL",
        )
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return json_response(404, {"error": "Item not found for this tenant"}), 0.0, 0.0
        raise

    _, wcu = extract_consumed_capacity(resp, "write")
    return json_response(200, {"deleted": True, "item_id": item_id}), 0.0, wcu


def _get_tenant_usage(
    table: Any,
    tenant_id: str,
    plan: str,
    max_items: int,
) -> tuple[dict[str, Any], float, float]:
    usage_resp = table.query(
        KeyConditionExpression=Key("PK").eq(f"TENANT#{tenant_id}") & Key("SK").begins_with("USAGE#"),
        ReturnConsumedCapacity="TOTAL",
    )
    items_resp = table.query(
        KeyConditionExpression=Key("PK").eq(f"TENANT#{tenant_id}") & Key("SK").begins_with("ITEM#"),
        Select="COUNT",
        ReturnConsumedCapacity="TOTAL",
    )
    rcu1, _ = extract_consumed_capacity(usage_resp, "query")
    rcu2, _ = extract_consumed_capacity(items_resp, "query")
    return (
        json_response(
            200,
            {
                "tenant_id": tenant_id,
                "plan": plan,
                "max_items": max_items,
                "current_items": int(items_resp.get("Count", 0)),
                "daily_usage": usage_resp.get("Items", []),
            },
        ),
        rcu1 + rcu2,
        0.0,
    )


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Handle /items, /items/{itemId}, and /tenant/usage with strict tenant isolation."""
    started = time.perf_counter()
    method = str(event.get("httpMethod", "")).upper()
    path = str(event.get("path", ""))

    if method == "OPTIONS":
        return json_response(200, {"status": "ok"})

    req_ctx = event.get("requestContext") or {}
    authorizer = req_ctx.get("authorizer") or {}
    tenant_id = str(authorizer.get("tenantId", "")).strip().lower()
    username = str(authorizer.get("username", "")).strip().lower()
    plan = str(authorizer.get("plan", "FREE")).strip()
    max_items = int(authorizer.get("maxItems", 5))
    expected_api_key_id = str(authorizer.get("expectedApiKeyId", "")).strip()

    if not tenant_id:
        return json_response(401, {"error": "Missing tenant authorization context"})

    actual_api_key_id = str((req_ctx.get("identity") or {}).get("apiKeyId", "")).strip()
    memory_mb = int(getattr(context, "memory_limit_in_mb", 256) or 256)

    if not expected_api_key_id or actual_api_key_id != expected_api_key_id:
        duration_ms = (time.perf_counter() - started) * 1000
        emit_usage_log(
            tenant_id=tenant_id,
            plan=plan,
            method=method,
            path=path,
            status_code=403,
            duration_ms=duration_ms,
            memory_mb=memory_mb,
            dynamodb_rcu=0.0,
            dynamodb_wcu=0.0,
            security_event="API_KEY_TENANT_MISMATCH",
        )
        return json_response(403, {"error": "API key does not belong to authorized tenant"})

    body = parse_json_body(event)
    query_params = event.get("queryStringParameters") or {}
    spoof_candidates: list[str] = []
    for mapping in (query_params, body):
        for raw_key, val in mapping.items():
            key_lower = str(raw_key).lower()
            if key_lower in ("tenant_id", "tenantid", "pk") and val is not None:
                norm_val = str(val).strip().lower()
                if norm_val.startswith("tenant#"):
                    norm_val = norm_val[len("tenant#") :]
                if norm_val:
                    spoof_candidates.append(norm_val)
    if any(candidate != tenant_id for candidate in spoof_candidates):
        duration_ms = (time.perf_counter() - started) * 1000
        emit_usage_log(
            tenant_id=tenant_id,
            plan=plan,
            method=method,
            path=path,
            status_code=403,
            duration_ms=duration_ms,
            memory_mb=memory_mb,
            dynamodb_rcu=0.0,
            dynamodb_wcu=0.0,
            security_event="CROSS_TENANT_SPOOF_ATTEMPT",
        )
        return json_response(403, {"error": "Cross-tenant access denied: tenant_id mismatch"})

    table = _get_table()
    path_params = event.get("pathParameters") or {}
    item_id = unquote(str(path_params.get("itemId", ""))).strip()

    rcu = 0.0
    wcu = 0.0
    if path.endswith("/tenant/usage") and method == "GET":
        resp, rcu, wcu = _get_tenant_usage(table, tenant_id, plan, max_items)
    elif item_id and method == "GET":
        resp, rcu, wcu = _get_item(table, tenant_id, item_id)
    elif item_id and method == "PUT":
        resp, rcu, wcu = _update_item(table, tenant_id, item_id, body)
    elif item_id and method == "DELETE":
        resp, rcu, wcu = _delete_item(table, tenant_id, item_id)
    elif not item_id and method == "GET":
        resp, rcu, wcu = _list_items(table, tenant_id)
    elif not item_id and method == "POST":
        resp, rcu, wcu = _create_item(table, tenant_id, username, max_items, body)
    else:
        resp = json_response(404, {"error": "Route not found"})

    duration_ms = (time.perf_counter() - started) * 1000
    _record_daily_usage(table, tenant_id, rcu, wcu, duration_ms)
    emit_usage_log(
        tenant_id=tenant_id,
        plan=plan,
        method=method,
        path=path,
        status_code=int(resp["statusCode"]),
        duration_ms=duration_ms,
        memory_mb=memory_mb,
        dynamodb_rcu=rcu,
        dynamodb_wcu=wcu,
    )
    return resp
