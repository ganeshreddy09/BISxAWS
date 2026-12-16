# BIS Nexus API Integration Guide

## Run locally

From the `backend/` directory, create/activate a virtual environment, install `requirements.txt`, then run `uvicorn app.main:app --reload --port 8000`. The OpenAPI UI is at `http://localhost:8000/docs`; the checked-in contract is [OPENAPI.yaml](OPENAPI.yaml).

The default local configuration uses an in-memory synthetic demonstration dataset, a local object store, and the mock AI provider. It does not require AWS credentials and does not call Bedrock. Copy `.env.example` to `.env` only when you need to override defaults; do not place secrets in source control.

## Base URL and common response shape

Use `http://localhost:8000` as the local base URL. JSON responses generally use `{ "data": ..., "warnings": [...], "meta": ... }`; paginated endpoints include `meta` with `page`, `page_size`, `total`, and `pages`. Errors use `{ "error": { "code": "...", "message": "...", "details": [] }`. Requests and responses can include `X-Request-ID`.

Configure the frontend origin with `CORS_ORIGINS` (comma-separated). The default allows `http://localhost:5173` and `http://localhost:3000`.

## Routes

| Route | Integration notes |
|---|---|
| `GET /health` | Liveness and selected app/data/AI modes. |
| `GET /api/v1/dashboard` | Dataset counts, module availability, and limitations. |
| `GET /api/v1/manufacturers?q=&state=&page=&page_size=` | CertiTrace search. Search confidence describes name matching only. |
| `GET /api/v1/manufacturers/{manufacturer_id}` | Manufacturer details and its loaded certifications. |
| `GET /api/v1/certifications?manufacturer_id=&category=&record_status=&identifier=&page=&page_size=` | Certification filters. `record_status` includes `unknown` and `unverified`. |
| `POST /api/v1/bulk-verify` | Multipart field `file` must be CSV with an `identifier` column. Optional columns: `identifier_type`, `manufacturer_name`, `standard_ref`. Add `?download=csv` to receive a result CSV. |
| `GET /api/v1/standards?q=&page=&page_size=` | Curated standard metadata from Agent A, including source provenance. Null status is unknown/not supplied; the endpoint does not provide a standard file or current-status verification. |
| `POST /api/v1/standards/compare` | JSON accepts `document_id_a`/`document_id_b` or `text_a`/`text_b`. Multipart accepts `file_a` and `file_b` plus optional labels and `explain_implications`. Text, Markdown and text-based PDF uploads are supported. |
| `POST /api/v1/compliance/query` | JSON requires `question`; optional `product_context`, `document_ids`, and `use_ai_explanation`. Check `evidence_status` and cite returned passages. |
| `GET /api/v1/trust-ledger?manufacturer_id=&event_type=&event_time_context=&link_status=&page=&page_size=` | Paginated events; event date/context and source-link status must be displayed. |

Upload size defaults to 1 MiB per file and BulkVerify defaults to 1,000 data rows. These are configurable. See [OPENAPI.yaml](OPENAPI.yaml) for request and response formats.

## Frontend handling guidance

- Display each response's `warnings` and provenance alongside records.
- Treat `matched` as a match in the loaded dataset only. `unmatched`, `unknown`, `ambiguous`, and `duplicate` do not establish fraud, non-compliance, or absence from an official BIS register.
- Keep AI prose visually separate from source records and show its citations. `insufficient` means no passage met the configured threshold.
- Do not convert missing `source_url`, `retrieved_at`, lifecycle status, page, or manufacturer link into a negative assertion. Render it as unknown/unavailable.
- Standard comparison is a textual extraction comparison. Surface extraction warnings and confidence limitations.

## Configuration

The complete local template is `backend/.env.example`. Principal settings:

| Variable | Default | Purpose |
|---|---|---|
| `APP_ENV` | `local` | Environment label. |
| `DATA_BACKEND` | `memory` | `memory` or explicitly configured `dynamodb`. |
| `AI_PROVIDER` | `mock` | `mock` or explicitly configured `bedrock`. |
| `AWS_REGION` | `ap-south-1` | AWS data client region. |
| `BEDROCK_REGION` | `ap-south-1` | Bedrock runtime region. |
| `BEDROCK_CHAT_MODEL_ID` | `amazon.nova-micro-v1:0` | Chat model ID when Bedrock is selected. |
| `BEDROCK_EMBED_MODEL_ID` | `amazon.titan-embed-text-v2:0` | Embedding model ID when Bedrock is selected. |
| `DYNAMODB_TABLE_NAME` | `bis-nexus-mvp` | Existing table used in DynamoDB mode. |
| `DYNAMODB_ENDPOINT_URL` | unset | Optional local DynamoDB-compatible endpoint. |
| `S3_BUCKET_NAME` | `bis-nexus-mvp-documents` | Bucket used by the S3 store adapter. |
| `S3_ENDPOINT_URL` | unset | Optional S3-compatible endpoint. |
| `CORS_ORIGINS` | localhost ports 5173, 3000 | Allowed browser origins. |
| `MAX_UPLOAD_BYTES` | `1048576` | Maximum bytes per uploaded file. |
| `MAX_BULK_ROWS` | `1000` | Maximum CSV data rows. |
| `RETRIEVAL_SCORE_THRESHOLD` | `0.25` | Minimum evidence retrieval score. |
| `RETRIEVAL_TOP_K` | `4` | Maximum passages considered. |

AWS mode requires a preconfigured data source and credentials. This project does not provision data, deploy infrastructure, or verify remote table rows against official BIS sources. AWS use can incur charges; deployment and paid service enablement require explicit user approval.
