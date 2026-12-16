# Agent B Backend Gap Analysis

**Inspection baseline:** `agent-b/backend`, 2026-12-15; runtime verification updated 2026-12-16. Agent A research and `datasets/bis_demo.json` are present. The backend directory, root `.gitignore`, this analysis, API docs and handoff were working-tree deliverables at inspection; the shared rules were already modified. Those files and the prior upload-retention work were preserved. No commit, push, deployment, or destructive Git action was performed.

## Local verification

Using Python 3.12.10 from the existing backend virtual environment, `python -m compileall -q app tests` succeeded and `python -m pytest -v` passed all 30 tests. Nine live API smoke checks returned HTTP 200: health, dashboard, standards catalog, manufacturers, certifications, trust ledger, bulk verification, standards comparison and compliance query. `/docs` also returned HTTP 200. The local API ran with the memory repository and mock AI provider and was stopped after verification. These checks use synthetic demonstration data; they do not establish official BIS verification or production readiness. AWS integrations (DynamoDB, S3 and Bedrock) were not runtime-verified.

## Agent A alignment by module

| Module | Alignment | Evidence and remaining gaps |
|---|---|---|
| CertiTrace | Partial | Manufacturer search, collision ambiguity, pagination and provenance serialization exist (`app/services/certitrace.py`, routes and `models/domain.py`). Local records are synthetic and appropriately labeled. The backend certification contract still differs from Agent A's schema: `category` uses `cml`/`crs`, `record_status` is a separate current/historical/unverified taxonomy, `lifecycle_status` omits `unknown` as an explicit value, and source provenance lacks publisher, evidence type, source publication date and content hash. `status_raw` and validity dates have now been added to the model, but the old synthetic seed does not populate them. No live BIS lookup is supported or claimed. |
| BulkVerify | Partial | CSV parsing, duplicate/ambiguous/unknown outcomes, size limits and formula-safe output exist (`services/bulk_verify.py`, `api/routes/bulk_verify.py`). It searches the loaded backend certification catalog only. A miss cannot mean non-compliance or absence from BIS; the response disclaimer correctly preserves this distinction. No official bulk source/API is established by research. |
| StandardChange | Partial; sourced catalog now loaded | The app now validates and loads Agent A's one sourced `Standard` record and exposes it at `GET /api/v1/standards`; the comparison route remains separate at `POST /api/v1/standards/compare`. The title, designation, null status/date, source URL, publisher, retrieval time, evidence type and `synthetic:false` map to the research schema. Catalog output warns that the source does not establish current status or provide a standards document. Comparison still uses uploaded/caller text or synthetic corpus documents and is not an edition/status verification service. |
| Compliance Navigator | Partial | Retrieval is limited to ingested corpus passages and weak retrieval returns insufficient evidence (`ai/rag.py`, `services/compliance.py`). The shipped corpus is synthetic; it is not Agent A source material and does not establish BIS requirements. Citation metadata is useful for corpus text but does not meet the `SourceRef` contract for imported BIS claims. |
| TrustLedger | Partial | Events have historical/current context, linked/unlinked state and an explicit warning that historical notices do not establish current status. Shipped events are synthetic with null source URLs (`models/domain.py`, `services/trust_ledger.py`, synthetic seed). Backend event types and fields do not map one-to-one to Agent A's `PublicNotice` schema; event publication date is required as a string, while notice publication/effective dates are independently nullable. There is no complete or machine-readable notice registry evidenced by research. |

## Evidence and data integrity findings

- `datasets/bis_demo.json` contains exactly one standard, `IS 13108:2019`, with the verbatim designation `IS 13108 : 2019`, the researched title, null status and publication date, a BIS-hosted guide URL, retrieval timestamp, `official_document`, and `synthetic:false`. Certification and public-notice arrays are empty by design. The guide supports displayed designation/title only; it does not prove current status or a licence relationship.
- Before this update the backend never read `datasets/bis_demo.json`; it served `app/data/synthetic_seed.json` only. A strict Pydantic-backed loader now validates standard fields and nested source metadata, and the memory and DynamoDB adapters expose this separate catalog. The DynamoDB-backed manufacturer/certification/event datasets remain separate and are not populated from the BIS demo file.
- Existing synthetic certification `record_status: current` and `lifecycle_status` values describe fixture assertions only. They are not evidence of current BIS state. Keep the dataset warning and provenance classification visible; do not map these fixtures to real organizations or official status.
- `Provenance` remains materially thinner than research `SourceRef`, and is permissive (`classification` is free text; URL/date/evidence type/hash are not schema-validated). This is acceptable only for the explicitly synthetic fixture today; imported records need a richer source-reference contract before ingestion.
- Certification schema mismatch remains: Agent A's normalized `status` combines lifecycle outcomes including `application`, `surrendered`, and `unknown`; backend splits record presence/currentness from lifecycle, lacks raw status in seed data, and models validity/scope differently. Do not infer “active” from an empty search or an old notice.
- Trust events are normalized timeline entries rather than raw notice assertions. They lack a separate effective date and structured SourceRef, so they cannot safely represent Agent A public notices without a deliberate mapping/model change.
- Research found no supported public API, bulk feed terms, permission for automation, or unified current-status source. Current backend behavior makes no such integration claim and does not automate BIS portals.
- Existing multipart comparison reads the uploaded bytes in memory and does not persist the uploads. The previous upload-retention fix is preserved.

## Severity

- **Critical:** none identified in the inspected local/mock path. The backend does not claim official BIS verification or deploy resources.
- **High:** certification and notice records cannot safely accept sourced Agent A-style claims without richer source provenance and a deliberate status/date mapping. The current certification catalog is synthetic-only; no authoritative lookup or complete notice feed is available. The one sourced standard is narrow metadata with no current-status assertion.

## Remaining work before frontend integration

1. Frontend should use `GET /api/v1/standards` for catalog metadata and `POST /api/v1/standards/compare` only with user-provided or separately licensed document text/files. Render `status: null` as unknown/not supplied, not active.
2. Align the UI to the existing CertiTrace/BulkVerify outcome vocabulary while labeling all local fixture records synthetic and making clear that results cover only loaded records.
3. Do not present TrustLedger's synthetic events as BIS notices. If real notices are later imported, model source publication/effective dates and SourceRef independently from current certification status.
4. Before any certification/notice ingestion or automated source access, resolve BIS authorization, source terms, field semantics and a current-status authority. Add schema validation and fixtures for those contracts before enabling imports.
5. Regression coverage includes the sourced standard catalog and dashboard route/count contract. The full local suite passed (30 tests); the live smoke checks cover the mock-mode API only. Do not treat these results as verification of AWS production integrations or live BIS data.

## Files inspected

Agent A handoff, source inventory, data availability, data dictionary, technical feasibility, shared rules, all three JSON Schemas, `datasets/bis_demo.json`, prior gap analysis, backend models, schemas, repositories, seed data/loader, services, API routes, configuration, and backend tests. See the task handoff for the detailed changed-file list.
