# Agent C Frontend Handoff

**Branch:** `agent-c/frontend`
**Base checkpoint:** Agent B commit `1c71387cec7f2143f74246273563383283c75f14` (`origin/agent-b/backend`)
**Git state:** frontend work remains uncommitted and unstaged; no Agent C remote tracking branch is configured.

## Architecture

The frontend is a React 18, TypeScript 5, and Vite 6 single-page app in `frontend/`. Hash navigation selects the six screens. A shared API client in `src/api/client.ts` targets `VITE_API_BASE_URL` (default `http://127.0.0.1:8000`), unwraps the backend response envelope, and normalizes network and API errors. Vite binds to `localhost:5173`, which is allowed by the backend's local CORS configuration. No paid service is required for local development.

## Module status

All five product modules have working local MVP screens and use the Agent B API or the backend's disclosed synthetic workspace documents:

- **CertiTrace — implemented:** manufacturer search, certification filters, detail, confidence/ambiguity, and provenance. Unknown record/lifecycle values remain unknown. CM/L and CRS identifiers are described as certification-record identifiers, not physical-product identifiers.
- **BulkVerify — implemented:** CSV submission, five returned outcomes, row details and CSV export. The UI says unmatched is not proof of non-compliance and labels local outcomes synthetic. The browser defers object-URL cleanup after export so the download can start.
- **StandardChange — implemented:** sourced metadata catalog and comparison of the backend's synthetic workspace text or caller-supplied documents. Comparison warnings and extraction confidence remain visible; optional impact text is identified as an interpretation. Catalog metadata does not claim current status.
- **Compliance Navigator — implemented:** product context, passage query, evidence state, follow-up prompts, citations and provider/generation labels. The corpus and answers are identified as synthetic/demo and not official determinations.
- **TrustLedger — implemented:** event/time/link filters and dated event timeline. Synthetic fixture events and source availability are disclosed; event linkage and historical context do not imply current certification status.

## API integration mapping

Routes and payload fields were checked against `docs/api/OPENAPI.yaml` and the backend implementation:

| Frontend use | Backend contract |
| --- | --- |
| API status | `GET /health` |
| Overview counts and workspace document choices | `GET /api/v1/dashboard` |
| CertiTrace manufacturer search/detail | `GET /api/v1/manufacturers`, `GET /api/v1/manufacturers/{manufacturer_id}` |
| CertiTrace certification filtering | `GET /api/v1/certifications` |
| BulkVerify upload/export | `POST /api/v1/bulk-verify` with multipart `file`; CSV export uses `?download=csv` |
| Standards reference and comparison | `GET /api/v1/standards`; `POST /api/v1/standards/compare` with JSON document IDs or multipart `file_a`, `file_b`, optional `explain_implications` |
| Compliance Navigator | `POST /api/v1/compliance/query` with `question`, optional `product_context`, `use_ai_explanation` |
| TrustLedger | `GET /api/v1/trust-ledger` with the documented event, time-context, and link-status filters |

## Verification on 2026-12-16

- Frontend API-client tests: **6 passed** (`pnpm test`).
- TypeScript check and Vite production build: **passed** (`pnpm build`).
- Backend integration: **9 checks returned HTTP 200** — GET `/health`, `/api/v1/dashboard`, `/api/v1/standards`, `/api/v1/manufacturers`, `/api/v1/certifications`, `/api/v1/trust-ledger`; POST `/api/v1/bulk-verify`, `/api/v1/standards/compare`, `/api/v1/compliance/query`.
- Frontend root returned HTTP 200. CORS preflight returned HTTP 200 and `Access-Control-Allow-Origin: http://localhost:5173`.
- Browser review visited all six screens and captured viewport screenshots. Layout was inspected at the available 712 px viewport; document width matched viewport width (no horizontal overflow). Compare interaction rendered the expected synthetic clause-change results; TrustLedger filters showed four fixture events. Browser console error log was empty.
- The final review correction changes only deferred cleanup timing for the BulkVerify downloadable blob URL; the backend API contract and data are untouched.

## Local startup

In PowerShell, start the backend from `backend/`:

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In another terminal, start the frontend from `frontend/`:

```powershell
pnpm install
Copy-Item .env.example .env
pnpm dev
```

Open `http://localhost:5173`. Set `VITE_API_BASE_URL` in the local `.env` if the API uses another base URL; configure backend `CORS_ORIGINS` to allow the exact frontend origin. `.env` is ignored by Git.

## Known limitations

- The local memory dataset, certification/manufacturer fixtures, comparison corpus, and trust events are synthetic. The Agent A catalog has sourced standard metadata only; the frontend does not obtain standard files or establish current standard/certification status.
- AWS production integrations and production credentials/services were not exercised. The local mock provider is not a production AI result.
- Standard comparison depends on caller-supplied or synthetic text and backend extraction quality. It is not a legal compliance determination.
- Frontend response types reflect the current Agent B API payloads; update them if that contract changes.
