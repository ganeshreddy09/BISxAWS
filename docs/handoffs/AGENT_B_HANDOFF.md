# Agent B Backend Handoff

## What works

- FastAPI app with the required health, dashboard, manufacturer, certification, bulk verification, standards comparison, compliance query, and TrustLedger routes.
- Local in-memory data and mock AI defaults. Shipped records are explicitly synthetic; no official BIS records are claimed.
- CertiTrace search, candidate ambiguity, detail lookup, and certification filtering.
- BulkVerify CSV classification, duplicate detection, row explanations, and formula-safe CSV export.
- StandardChange textual clause comparison for loaded documents and caller uploads, including extraction warnings and confidence limits.
- Sourced standard metadata catalog at `GET /api/v1/standards`, loaded from the validated Agent A demo dataset. This is metadata only; no current status or standard document is implied.
- Compliance Navigator retrieves indexed passages, returns citations, asks follow-up questions when context is missing, and reports insufficient evidence below threshold. Bedrock is opt-in.
- TrustLedger filtering and provenance fields, including historical/unlinked states.
- Configurable DynamoDB, S3, and Bedrock adapters/templates exist. No cloud resources were deployed.
- Checked-in OpenAPI contract and frontend integration notes: [API contract](../api/OPENAPI.yaml), [integration guide](../api/API_INTEGRATION_GUIDE.md).

## Incomplete work and limits

- Agent A artifacts are now present and the single sourced standard metadata record is validated and served separately from the synthetic fixture records. Certification and notice arrays in the Agent A demo dataset are empty; research alignment for those backend modules remains partial.
- The seed corpus is illustrative synthetic text, not official standards or source records. No live BIS source integration or official verification exists.
- DynamoDB mode is a read adapter and expects a prepopulated table with `PK`, `SK`, optional `manufacturer_id` index, and a `payload` map matching backend domain models. No importer or provisioning path is included. Empty remote results should be treated as unavailable/unknown evidence.
- S3 adapter and deployment template are configurable scaffolding; remote storage behavior has not been exercised. The checked-in SAM template is not permission to deploy.
- RAG uses a simple in-memory sparse retrieval by default. Similarity scores are retrieval signals, not calibrated probabilities or legal conclusions.
- PDF extraction is text-based and can lose layout; scanned PDFs are unsupported. Clause comparison depends on extracted headings.
- The checked-in OpenAPI contract documents current route methods, query/body forms, and response envelope shapes. Most dynamic `data` payloads remain intentionally generic because routes return untyped service dictionaries; detailed schemas should be tightened as frontend contracts stabilize.

## How to run

Verified locally on Windows with Python 3.12.10 from `backend/`:

1. Create and activate a virtual environment using Python 3.12.10.
2. Install `requirements.txt` and `requirements-dev.txt` for runtime and test dependencies.
3. Start the local API with `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`.
4. Open `http://127.0.0.1:8000/docs` or `/openapi.json`.

The default local memory/mock configuration needs no AWS credentials. Mock records and corpus text are synthetic demonstration data, not official BIS records or verification. `.env.example` lists supported overrides. `DATA_BACKEND=dynamodb` and `AI_PROVIDER=bedrock` opt into AWS services; configure credentials, source resources, and regions yourself. AWS production integrations have not been runtime-verified. AWS deployment or paid use requires explicit user approval.

## Environment variables

See `backend/.env.example` and [API_INTEGRATION_GUIDE.md](../api/API_INTEGRATION_GUIDE.md#configuration). Main settings are `APP_ENV`, `DATA_BACKEND`, `AI_PROVIDER`, `AWS_REGION`, `BEDROCK_REGION`, `BEDROCK_CHAT_MODEL_ID`, `BEDROCK_EMBED_MODEL_ID`, `DYNAMODB_TABLE_NAME`, `DYNAMODB_ENDPOINT_URL`, `S3_BUCKET_NAME`, `S3_ENDPOINT_URL`, `CORS_ORIGINS`, `MAX_UPLOAD_BYTES`, `MAX_BULK_ROWS`, `RETRIEVAL_SCORE_THRESHOLD`, and `RETRIEVAL_TOP_K`.

## API endpoints

| Method | Path | Module |
|---|---|---|
| GET | `/health` | Liveness |
| GET | `/api/v1/dashboard` | Dashboard |
| GET | `/api/v1/manufacturers` | CertiTrace search |
| GET | `/api/v1/manufacturers/{manufacturer_id}` | CertiTrace detail |
| GET | `/api/v1/certifications` | CertiTrace records |
| POST | `/api/v1/bulk-verify` | CSV verification |
| GET | `/api/v1/standards` | Sourced standard metadata catalog |
| POST | `/api/v1/standards/compare` | Edition comparison |
| POST | `/api/v1/compliance/query` | Passage-grounded query |
| GET | `/api/v1/trust-ledger` | Public notice timeline |

## Frontend integration

Use the local base URL above and allow it in `CORS_ORIGINS`. Most routes return `{data, warnings, meta?}`; errors return `{error:{code,message,details}}`. For file posts use `multipart/form-data`: BulkVerify field `file`; StandardChange fields `file_a` and `file_b`. JSON compare requests can use stored `document_id_a`/`document_id_b` or `text_a`/`text_b`. Render warnings, provenance, missing values, and citations. Keep generated answer text separate from its retrieved source passages. See [API_INTEGRATION_GUIDE.md](../api/API_INTEGRATION_GUIDE.md) and [OPENAPI.yaml](../api/OPENAPI.yaml).

## Test status

Verified from `backend/` using the local `.venv` Python 3.12.10 interpreter:

- `python -m compileall -q app tests` succeeded.
- `python -m pytest -v` passed all 30 tests.
- Nine API smoke checks returned HTTP 200: `GET /health`, `GET /api/v1/dashboard`, `GET /api/v1/standards`, `GET /api/v1/manufacturers`, `GET /api/v1/certifications`, `GET /api/v1/trust-ledger`, `POST /api/v1/bulk-verify`, `POST /api/v1/standards/compare`, and `POST /api/v1/compliance/query`.
- `GET /docs` returned HTTP 200.
- The local mock-mode API was stopped after verification.

These checks cover the local synthetic memory dataset and mock AI provider. They do not verify AWS production integrations, live BIS data, DynamoDB behavior against a deployed table, remote S3 behavior, or Bedrock calls.

## Git state and changed files

Work remains on `agent-b/backend`. Agent A's two research commits are in this branch's history and must be preserved. Backend files and the root `.gitignore` are working-tree deliverables; no commit, push, merge, or destructive Git operation was performed. The gap analysis is [AGENT_B_GAP_ANALYSIS.md](../agents/AGENT_B_GAP_ANALYSIS.md). StandardChange does not persist uploaded documents under reusable fixed local filenames.
