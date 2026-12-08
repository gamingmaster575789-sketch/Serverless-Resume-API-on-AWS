"""Unit tests for the Serverless Resume API Lambda handler and DynamoDB seeder."""

from __future__ import annotations

import json
import os
import sys
import types
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

# Provide lightweight boto3 / botocore stubs when running in an offline test environment.
if "botocore.exceptions" not in sys.modules:
    botocore_mod = types.ModuleType("botocore")
    botocore_exc = types.ModuleType("botocore.exceptions")

    class ClientError(Exception):
        def __init__(self, error_response: dict, operation_name: str) -> None:
            self.response = error_response
            self.operation_name = operation_name
            msg = error_response.get("Error", {}).get("Message", operation_name)
            super().__init__(msg)

    botocore_exc.ClientError = ClientError
    sys.modules["botocore"] = botocore_mod
    sys.modules["botocore.exceptions"] = botocore_exc

if "boto3" not in sys.modules:
    boto3_mod = types.ModuleType("boto3")
    boto3_mod.resource = MagicMock()
    boto3_mod.client = MagicMock()
    sys.modules["boto3"] = boto3_mod

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from botocore.exceptions import ClientError  # noqa: E402
from scripts import seed_dynamodb  # noqa: E402
from src import handler  # noqa: E402


class TestResumeApiJsonMode(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["DATA_SOURCE"] = "json"
        os.environ.pop("RESUME_TABLE_NAME", None)

    def test_get_personal_info(self) -> None:
        resp = handler.lambda_handler({"httpMethod": "GET", "path": "/resume/personal"})
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["personal"]["full_name"], "Alex Rivera")

    def test_get_experience_with_stage_prefix(self) -> None:
        resp = handler.lambda_handler({"httpMethod": "GET", "path": "/prod/resume/experience"})
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertGreaterEqual(len(body["experience"]), 2)

    def test_get_education_and_skills_and_full_resume(self) -> None:
        for path, key in [
            ("/resume/education", "education"),
            ("/resume/skills", "skills"),
            ("/resume", "personal"),
        ]:
            resp = handler.lambda_handler({"httpMethod": "GET", "path": path})
            self.assertEqual(resp["statusCode"], 200)
            body = json.loads(resp["body"])
            self.assertIn(key, body)

    def test_unknown_route_returns_404(self) -> None:
        resp = handler.lambda_handler({"httpMethod": "GET", "path": "/resume/invalid"})
        self.assertEqual(resp["statusCode"], 404)

    def test_post_method_returns_405(self) -> None:
        resp = handler.lambda_handler({"httpMethod": "POST", "path": "/resume/skills"})
        self.assertEqual(resp["statusCode"], 405)

    def test_options_cors_preflight(self) -> None:
        resp = handler.lambda_handler({"httpMethod": "OPTIONS", "path": "/resume"})
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(resp["headers"]["Access-Control-Allow-Origin"], "*")


class TestResumeApiDynamoDbMode(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["DATA_SOURCE"] = "dynamodb"
        os.environ["RESUME_TABLE_NAME"] = "ResumeData"
        self.ddb = MagicMock()
        self.table = MagicMock()
        self.ddb.Table.return_value = self.table

    def test_query_education_strips_keys_and_handles_decimal(self) -> None:
        self.table.query.return_value = {
            "Items": [
                {
                    "pk": "RESUME#default",
                    "sk": "SECTION#EDUCATION#001",
                    "institution": "UT Austin",
                    "graduation_year": Decimal("2020"),
                }
            ]
        }
        resp = handler.lambda_handler(
            {"httpMethod": "GET", "path": "/resume/education"},
            dynamodb_resource=self.ddb,
        )
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["education"][0]["graduation_year"], 2020)
        self.assertNotIn("pk", body["education"][0])
        self.assertNotIn("sk", body["education"][0])

    def test_query_full_resume_assembles_all_sections(self) -> None:
        with (PROJECT_ROOT / "data" / "resume.json").open("r", encoding="utf-8") as fh:
            resume_data = json.load(fh)
        self.table.query.return_value = {
            "Items": seed_dynamodb.build_dynamodb_items(resume_data)
        }
        resp = handler.lambda_handler(
            {"httpMethod": "GET", "path": "/resume"},
            dynamodb_resource=self.ddb,
        )
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["personal"]["full_name"], "Alex Rivera")
        self.assertEqual(len(body["experience"]), 2)
        self.assertEqual(len(body["education"]), 1)
        self.assertIn("languages", body["skills"])

    def test_dynamodb_client_error_returns_500(self) -> None:
        self.table.query.side_effect = ClientError(
            {"Error": {"Code": "InternalServerError", "Message": "DDB unavailable"}},
            "Query",
        )
        resp = handler.lambda_handler(
            {"httpMethod": "GET", "path": "/resume/skills"},
            dynamodb_resource=self.ddb,
        )
        self.assertEqual(resp["statusCode"], 500)


if __name__ == "__main__":
    unittest.main()
