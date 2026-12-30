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
| `DYNAMODB_QUERY_MAX_PAGES` | `100` | Maximum pages per repository query. |
| `DYNAMODB_QUERY_MAX_ITEMS` | `10000` | Maximum items read per repository query. |
| `S3_BUCKET_NAME` | `bis-nexus-mvp-documents` | Bucket used by the S3 store adapter. |
| `S3_ENDPOINT_URL` | unset | Optional S3-compatible endpoint. |
| `CORS_ORIGINS` | localhost ports 5173, 3000 | Allowed browser origins. |
| `MAX_UPLOAD_BYTES` | `1048576` | Maximum bytes per uploaded file. |
| `MAX_BULK_ROWS` | `1000` | Maximum CSV data rows. |
| `RETRIEVAL_SCORE_THRESHOLD` | `0.25` | Minimum evidence retrieval score. |
| `RETRIEVAL_TOP_K` | `4` | Maximum passages considered. |
| `RAG_MAX_DOCUMENTS` | `100` | Maximum documents in the corpus. |
| `RAG_MAX_CHUNKS` | `1000` | Maximum chunks in the complete index. |
| `RAG_MAX_DOCUMENT_CHARS` | `200000` | Maximum Unicode characters per document. |

AWS mode requires a preconfigured data source and credentials. This project does not provision data, deploy infrastructure, or verify remote table rows against official BIS sources. AWS use can incur charges; deployment and paid service enablement require explicit user approval.

## Document retrieval and packaged data

DynamoDB retrieval queries the `DOCUMENT` partition. Each item must contain a
`payload` matching `CorpusDocument`, including its text. Standards metadata is
loaded separately from the packaged JSON catalog and does not supply document
text. Empty document partitions yield insufficient evidence. Unavailable or
over-limit queries return an error rather than partial results.

Cosine similarity ranges from -1 to 1. The evidence threshold must be finite
and in (0, 1], requiring a positive match. The default remains 0.25.
An answer requires at least one qualifying passage for sufficient evidence.

On each retrieval, the index loads the bounded document list and hashes its
content and metadata in a stable order. DynamoDB document queries request
strongly consistent reads. An unchanged hash reuses the process-local index.
A changed hash triggers a complete replacement build. Failed loads or builds
return an error and the old index is never used for that request. The next
request checks freshness again. DynamoDB pagination does not provide an atomic
snapshot across pages, so concurrent writes can produce a mixed view. Memory
mode checks its supplied document list. No persistent vector index or S3
ingestion pipeline is included.

Document and chunk limits are safety controls with configurable defaults,
not measured optimal values. Exceeding either returns HTTP 503 with
`RAG_DOCUMENT_LIMIT_EXCEEDED` or `RAG_CHUNK_LIMIT_EXCEEDED`. Both limits are
checked before embedding begins. Query bounds also apply while loading.

Each index is published as an immutable snapshot. Retrieval and response
metadata use the same snapshot. The compliance service checks its snapshot
again just before returning the response. A locally observed replacement or
failed refresh invalidates earlier responses, which return
`RAG_SNAPSHOT_SUPERSEDED` (503) and can be retried. This check does not reread
DynamoDB and cannot detect changes that this process has not observed, or
changes after the check. Separate processes maintain independent snapshots.

Text and metadata limits are checked before hashing and parsing. Document
metadata fields are capped at 4,096 characters each. Limits bound indexing
work, while database reads remain subject to the separate query limits.

The current schema has no authoritative corpus revision, so each retrieval
reads the bounded document partition to compute a content hash. Strong reads
can consume more read capacity than eventual reads. Repeated reads, hashing,
and serialized refreshes add latency and cost as the corpus and traffic grow.
Strong consistency on individual pages does not make the entire paginated
query atomic. Concurrent writes can yield a mixed revision.

A future design can publish immutable document revisions and atomically
advance a corpus pointer after all documents are ready. Readers would check
the pointer and load only its immutable revision when it changes. Before
public deployment, measure read capacity, query pages, corpus size, hashing
and indexing time, memory, refresh frequency, embedding calls, request
latency and failure rates under concurrent traffic.

The canonical source is `datasets/bis_demo.json`. Update its packaged copy
`backend/app/data/bis_demo.json` when it changes. Before packaging, run the
following release validation from the repository root and stop if it fails.

```powershell
python backend/scripts/validate_release.py
```

Make this a required release gate and stop packaging on a nonzero exit.
The command exits nonzero when either file is missing or their bytes differ.
Release enforcement is manual. There is no release workflow in the repository
that invokes the validator, and the SAM template does not invoke it.

Mandatory release sequence

1. From the repository root, run `python backend/scripts/validate_release.py`.
   Stop on a nonzero exit. Synchronize the packaged copy with the canonical
   source and repeat validation if needed.
2. From `backend/`, run `python -m pytest -p no:cacheprovider -q` in the
   existing backend environment. Stop on failure.
3. Only after both checks succeed, proceed to the separately authorized
   packaging step. Repeat validation if either dataset changes.
