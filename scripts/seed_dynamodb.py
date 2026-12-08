"""Seed script to load data/resume.json into Amazon DynamoDB."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import ClientError

DEFAULT_JSON_PATH = Path(__file__).resolve().parent.parent / "data" / "resume.json"


def build_dynamodb_items(resume: dict[str, Any]) -> list[dict[str, Any]]:
    """Transform a resume.json document into DynamoDB items with pk and sk."""
    resume_id = str(resume.get("resume_id", "default"))
    pk = f"RESUME#{resume_id}"
    items: list[dict[str, Any]] = []

    if "personal" in resume:
        items.append({"pk": pk, "sk": "SECTION#PERSONAL", "data": resume["personal"]})

    for idx, exp in enumerate(resume.get("experience", []), start=1):
        item_id = str(exp.get("id", f"{idx:03d}"))
        items.append({"pk": pk, "sk": f"SECTION#EXPERIENCE#{item_id}", **exp})

    for idx, edu in enumerate(resume.get("education", []), start=1):
        item_id = str(edu.get("id", f"{idx:03d}"))
        items.append({"pk": pk, "sk": f"SECTION#EDUCATION#{item_id}", **edu})

    if "skills" in resume:
        items.append({"pk": pk, "sk": "SECTION#SKILLS", "data": resume["skills"]})

    return items


def ensure_table_exists(dynamodb_client: Any, table_name: str) -> None:
    """Create the DynamoDB table with pk/sk keys if it does not already exist."""
    try:
        dynamodb_client.describe_table(TableName=table_name)
        print(f"Table '{table_name}' already exists.")
        return
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") != "ResourceNotFoundException":
            raise

    print(f"Creating DynamoDB table '{table_name}'...")
    dynamodb_client.create_table(
        TableName=table_name,
        KeySchema=[
            {"AttributeName": "pk", "KeyType": "HASH"},
            {"AttributeName": "sk", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "pk", "AttributeType": "S"},
            {"AttributeName": "sk", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )
    waiter = dynamodb_client.get_waiter("table_exists")
    waiter.wait(TableName=table_name)
    print(f"Table '{table_name}' is now ACTIVE.")


def seed_table(
    table_name: str,
    json_path: Path = DEFAULT_JSON_PATH,
    region: str | None = None,
    create_table: bool = False,
) -> int:
    """Load resume.json and batch-write items into the target DynamoDB table."""
    with json_path.open("r", encoding="utf-8") as fh:
        resume = json.load(fh)

    items = build_dynamodb_items(resume)
    session = boto3.session.Session(region_name=region)

    if create_table:
        ensure_table_exists(session.client("dynamodb"), table_name)

    table = session.resource("dynamodb").Table(table_name)
    with table.batch_writer() as batch:
        for item in items:
            batch.put_item(Item=item)

    print(f"Seeded {len(items)} items into DynamoDB table '{table_name}'.")
    return len(items)


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed DynamoDB with resume.json data.")
    parser.add_argument("--table", default="ResumeData", help="DynamoDB table name")
    parser.add_argument("--region", default=None, help="AWS region")
    parser.add_argument("--json-file", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument(
        "--create-table",
        action="store_true",
        help="Create the DynamoDB table if it does not exist",
    )
    args = parser.parse_args()
    seed_table(
        table_name=args.table,
        json_path=args.json_file,
        region=args.region,
        create_table=args.create_table,
    )


if __name__ == "__main__":
    main()
