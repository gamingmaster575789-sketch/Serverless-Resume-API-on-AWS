# Serverless Resume API on AWS

A serverless REST API built with **Amazon API Gateway**, **AWS Lambda (Python 3.12)**, **Amazon DynamoDB**, and **AWS SAM** to serve professional resume data with API Key authentication and rate-limiting Usage Plans.

## Architecture

```mermaid
flowchart LR
    C["Client / Recruiter"] -->|"HTTPS GET + x-api-key"| APIGW["Amazon API Gateway<br/>(API Key + Usage Plan Throttling)"]
    APIGW --> L["AWS Lambda<br/>(src/handler.py)"]
    L -->|"Primary: Query pk/sk"| DDB["Amazon DynamoDB<br/>(ResumeData)"]
    L -.->|"Fallback / DATA_SOURCE=json"| JSON["data/resume.json"]
```

## Project Structure

- [template.yaml](file:///c:/Users/HP/Downloads/Edquest/CC/serverless-resume-api/template.yaml) — AWS SAM template provisioning API Gateway, API Key, Usage Plan, Lambda, and DynamoDB.
- [src/handler.py](file:///c:/Users/HP/Downloads/Edquest/CC/serverless-resume-api/src/handler.py) — Lambda handler supporting DynamoDB queries and `resume.json` fallback.
- [data/resume.json](file:///c:/Users/HP/Downloads/Edquest/CC/serverless-resume-api/data/resume.json) — Structured resume dataset.
- [scripts/seed_dynamodb.py](file:///c:/Users/HP/Downloads/Edquest/CC/serverless-resume-api/scripts/seed_dynamodb.py) — Script to create the DynamoDB table and seed items from `resume.json`.
- [tests/test_handler.py](file:///c:/Users/HP/Downloads/Edquest/CC/serverless-resume-api/tests/test_handler.py) — Unit tests for all endpoints and error paths.

## API Endpoints

All endpoints require the `x-api-key` header and are throttled at **10 req/sec** (burst **20**) with a **1,000 req/day** quota.

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/resume` | Full resume payload |
| `GET` | `/resume/personal` | Personal contact & summary |
| `GET` | `/resume/experience` | Work experience history |
| `GET` | `/resume/education` | Education history |
| `GET` | `/resume/skills` | Technical skills & certifications |

## DynamoDB Key Design

- **Table Name:** `ResumeData`
- **Partition Key (`pk`, String):** `RESUME#<resume_id>` (e.g., `RESUME#default`)
- **Sort Key (`sk`, String):**
  - `SECTION#PERSONAL`
  - `SECTION#EXPERIENCE#001`, `SECTION#EXPERIENCE#002`
  - `SECTION#EDUCATION#001`
  - `SECTION#SKILLS`

### Create Table via AWS CLI (Optional Manual Step)

```bash
aws dynamodb create-table \
  --table-name ResumeData \
  --attribute-definitions AttributeName=pk,AttributeType=S AttributeName=sk,AttributeType=S \
  --key-schema AttributeName=pk,KeyType=HASH AttributeName=sk,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST
```

### Seed Resume Data into DynamoDB

```bash
python scripts/seed_dynamodb.py --table ResumeData --region us-east-1
```

## Deploy with AWS SAM

```bash
cd serverless-resume-api
sam build
sam deploy --guided
```

## Test the Deployed API

1. Retrieve the API Key secret value from the `ApiKeyId` stack output:
   ```bash
   aws apigateway get-api-key --api-key <ApiKeyId> --include-value --query 'value' --output text
   ```
2. Query an endpoint:
   ```bash
   curl -H "x-api-key: <YOUR_API_KEY>" https://<API_ID>.execute-api.<REGION>.amazonaws.com/prod/resume/personal
   ```
   Requests without `x-api-key` return `403 Forbidden`.

## Run Unit Tests Locally

```bash
python -m unittest discover -s serverless-resume-api/tests -v
```
