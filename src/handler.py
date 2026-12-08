"""AWS Lambda handler for the Serverless Resume REST API."""

from __future__ import annotations

import json
import logging
import os
from decimal import Decimal
from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger("resume_api")
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO").upper())

DEFAULT_JSON_PATH = Path(__file__).resolve().parent.parent / "data" / "resume.json"

# Maps normalized REST paths to resume sections (None means full resume).
ROUTE_SECTION_MAP: dict[str, str | None] = {
    "/resume": None,
    "/resume/personal": "personal",
    "/resume/experience": "experience",
    "/resume/education": "education",
    "/resume/skills": "skills",
}

CORS_HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET,OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type,X-Api-Key",
}


class DecimalEncoder(json.JSONEncoder):
    """JSON encoder that converts DynamoDB Decimal values to int or float."""

    def default(self, obj: Any) -> Any:
        if isinstance(obj, Decimal):
            return int(obj) if obj % 1 == 0 else float(obj)
        return super().default(obj)


def _response(status_code: int, body: Any) -> dict[str, Any]:
    """Build an API Gateway proxy response object."""
    return {
        "statusCode": status_code,
        "headers": CORS_HEADERS,
        "body": json.dumps(body, cls=DecimalEncoder),
    }


def _normalize_path(raw_path: str) -> str:
    """Strip trailing slashes and stage prefixes if present."""
    cleaned = raw_path.rstrip("/") or "/"
    # Handle API Gateway stage prefix (e.g. /prod/resume/skills -> /resume/skills)
    idx = cleaned.find("/resume")
    if idx != -1:
        return cleaned[idx:]
    return cleaned


def load_from_json(
    section: str | None,
    json_path: Path | None = None,
) -> Any:
    """Load full resume or a specific section from the local resume.json file."""
    target = json_path or Path(os.environ.get("RESUME_JSON_PATH", str(DEFAULT_JSON_PATH)))
    with target.open("r", encoding="utf-8") as fh:
        data = json.load(fh)

    if section is None:
        return data
    if section not in data:
        return None
    return {section: data[section]}


def _strip_keys(item: dict[str, Any]) -> dict[str, Any]:
    """Remove DynamoDB partition/sort keys from an item."""
    return {k: v for k, v in item.items() if k not in ("pk", "sk")}


def load_from_dynamodb(
    section: str | None,
    table_name: str,
    resume_id: str = "default",
    dynamodb_resource: Any | None = None,
) -> Any:
    """Query resume data from DynamoDB using pk and sk prefix."""
    ddb = dynamodb_resource or boto3.resource("dynamodb")
    table = ddb.Table(table_name)
    pk_value = f"RESUME#{resume_id}"

    if section is None:
        resp = table.query(
            KeyConditionExpression="pk = :pk",
            ExpressionAttributeValues={":pk": pk_value},
        )
        items = resp.get("Items", [])
        if not items:
            return None
        return _assemble_full_resume(resume_id, items)

    sk_prefix = f"SECTION#{section.upper()}"
    resp = table.query(
        KeyConditionExpression="pk = :pk AND begins_with(sk, :sk_prefix)",
        ExpressionAttributeValues={":pk": pk_value, ":sk_prefix": sk_prefix},
    )
    items = resp.get("Items", [])
    if not items:
        return None

    if section in ("experience", "education"):
        return {section: [_strip_keys(item) for item in items]}

    # Single-object sections (personal, skills) store payload under 'data' or flat attributes
    cleaned = _strip_keys(items[0])
    return {section: cleaned.get("data", cleaned)}


def _assemble_full_resume(resume_id: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    """Reconstruct the full resume document from DynamoDB partition items."""
    resume: dict[str, Any] = {
        "resume_id": resume_id,
        "personal": {},
        "experience": [],
        "education": [],
        "skills": {},
    }
    for item in items:
        sk = str(item.get("sk", ""))
        cleaned = _strip_keys(item)
        if sk == "SECTION#PERSONAL":
            resume["personal"] = cleaned.get("data", cleaned)
        elif sk.startswith("SECTION#EXPERIENCE#"):
            resume["experience"].append(cleaned)
        elif sk.startswith("SECTION#EDUCATION#"):
            resume["education"].append(cleaned)
        elif sk == "SECTION#SKILLS":
            resume["skills"] = cleaned.get("data", cleaned)
    return resume


def lambda_handler(
    event: dict[str, Any],
    context: Any = None,
    dynamodb_resource: Any | None = None,
    json_path: Path | None = None,
) -> dict[str, Any]:
    """AWS Lambda entry point for the Serverless Resume API."""
    method = str(event.get("httpMethod", "GET")).upper()
    if method == "OPTIONS":
        return _response(200, {"message": "OK"})
    if method != "GET":
        return _response(405, {"error": f"Method {method} not allowed. Use GET."})

    path = _normalize_path(str(event.get("path", "/resume")))
    if path not in ROUTE_SECTION_MAP:
        return _response(
            404,
            {
                "error": f"Route '{path}' not found.",
                "available_routes": list(ROUTE_SECTION_MAP.keys()),
            },
        )

    section = ROUTE_SECTION_MAP[path]
    query_params = event.get("queryStringParameters") or {}
    resume_id = str(query_params.get("id", "default"))

    table_name = os.environ.get("RESUME_TABLE_NAME", "").strip()
    data_source = os.environ.get("DATA_SOURCE", "").strip().lower()
    use_dynamodb = bool(table_name) and data_source != "json"

    try:
        if use_dynamodb:
            payload = load_from_dynamodb(
                section=section,
                table_name=table_name,
                resume_id=resume_id,
                dynamodb_resource=dynamodb_resource,
            )
        else:
            payload = load_from_json(section=section, json_path=json_path)

        if payload is None:
            return _response(404, {"error": f"Resume section '{section or 'all'}' not found."})

        return _response(200, payload)
    except ClientError as exc:
        logger.error("DynamoDB error querying table '%s': %s", table_name, exc)
        return _response(500, {"error": "Internal error retrieving resume data."})
    except (OSError, json.JSONDecodeError) as exc:
        logger.error("Failed to read resume JSON: %s", exc)
        return _response(500, {"error": "Internal error loading resume JSON."})
