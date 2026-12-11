"""HTTP response, DynamoDB ConsumedCapacity extraction, and CloudWatch structured logging."""

from __future__ import annotations

import base64
import json
from decimal import Decimal
from typing import Any


CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type,Authorization,x-api-key",
    "Access-Control-Allow-Methods": "GET,POST,PUT,DELETE,OPTIONS",
}


class DecimalEncoder(json.JSONEncoder):
    """Serialize DynamoDB Decimal values cleanly to int or float."""

    def default(self, obj: Any) -> Any:
        if isinstance(obj, Decimal):
            return int(obj) if obj % 1 == 0 else float(obj)
        return super().default(obj)


def json_response(
    status_code: int,
    body: dict[str, Any],
    extra_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Build an API Gateway REST Lambda proxy response with CORS headers."""
    headers = {"Content-Type": "application/json", **CORS_HEADERS}
    if extra_headers:
        headers.update(extra_headers)
    return {
        "statusCode": status_code,
        "headers": headers,
        "body": json.dumps(body, cls=DecimalEncoder),
    }


def parse_json_body(event: dict[str, Any]) -> dict[str, Any]:
    """Safely parse JSON request body from an API Gateway proxy event."""
    raw_body = event.get("body")
    if not raw_body:
        return {}
    if isinstance(raw_body, dict):
        return raw_body
    if event.get("isBase64Encoded") and isinstance(raw_body, str):
        try:
            raw_body = base64.b64decode(raw_body).decode("utf-8")
        except Exception:
            return {}
    try:
        parsed = json.loads(raw_body)
        return parsed if isinstance(parsed, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def extract_consumed_capacity(ddb_response: dict[str, Any], operation: str) -> tuple[float, float]:
    """Return (rcu, wcu) from a DynamoDB response when ReturnConsumedCapacity='TOTAL'."""
    cap = ddb_response.get("ConsumedCapacity")
    if not cap:
        return 0.0, 0.0
    entries = cap if isinstance(cap, list) else [cap]
    units = sum(float(entry.get("CapacityUnits", 0.0)) for entry in entries if isinstance(entry, dict))
    if operation.lower() in ("read", "get", "query", "scan"):
        return units, 0.0
    return 0.0, units


def emit_usage_log(
    *,
    tenant_id: str,
    plan: str,
    method: str,
    path: str,
    status_code: int,
    duration_ms: float,
    memory_mb: int,
    dynamodb_rcu: float,
    dynamodb_wcu: float,
    security_event: str | None = None,
) -> dict[str, Any]:
    """Emit a single-line structured JSON event for CloudWatch Logs Insights cost queries."""
    record: dict[str, Any] = {
        "event_type": "TENANT_USAGE",
        "tenant_id": tenant_id,
        "plan": plan,
        "method": method,
        "path": path,
        "status_code": status_code,
        "duration_ms": round(duration_ms, 2),
        "memory_mb": memory_mb,
        "dynamodb_rcu": round(dynamodb_rcu, 2),
        "dynamodb_wcu": round(dynamodb_wcu, 2),
    }
    if security_event:
        record["security_event"] = security_event
    print(json.dumps(record))
    return record
