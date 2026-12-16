# BIS Nexus Frontend

React, TypeScript and Vite interface for the Agent B backend.

## Local development

1. Start the backend from `../backend/`:

   ```powershell
   .\.venv\Scripts\Activate.ps1
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```

2. In `frontend/`, install packages and start Vite:

   ```powershell
   pnpm install
   Copy-Item .env.example .env
   pnpm dev
   ```

3. Open `http://localhost:5173`. Set `VITE_API_BASE_URL` in `.env` if the backend uses a different base URL. The default points to `http://127.0.0.1:8000`.

## Commands

- `pnpm test` runs API client tests.
- `pnpm build` type-checks the app and creates the static bundle in `dist/`.
- `pnpm preview` serves the production bundle locally after building.

The default backend uses a local synthetic memory dataset and mock AI provider. Results are demo data, not live BIS verification or official compliance determinations. For integration guidance and data limitations, see `../docs/api/API_INTEGRATION_GUIDE.md` and `../docs/handoffs/AGENT_B_HANDOFF.md`.
