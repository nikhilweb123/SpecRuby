# SpecRuby – Project Context

Manufacturing RFQ automation SaaS. Requirements source: `SpecRuby_Project_Analysis.pdf` (user's Downloads),
captured in `docs/REQUIREMENTS.md`. Approved design: `docs/ARCHITECTURE.md`, `docs/DATABASE_SCHEMA.md`,
`docs/API_STRUCTURE.md`. Work order and acceptance checks: `docs/DEVELOPMENT_PHASES.md`.

## Current status

- Phase 1 (docs): approved.
- Phase 2 (setup & infrastructure): **done and verified (2026-11-28)**. Full compose stack healthy; unit tests
  (py3.12 + 3.13), integration tests (migration down/up, readiness, Celery round trip), frontend
  typecheck/tests/build, readiness 503 when Redis is stopped, Nginx security headers.
- Full UI built in **demo mode** (2026-11-28, at the user's request, ahead of the phase order): auth, dashboard,
  RFQs (documents, drawing review, process & quality, feasibility, costing, quotation tabs), quotations, machines,
  materials, users, organisation & plan, audit log, platform admin. Data lives in a browser store
  (`frontend/src/demo/`); money maths calls the real backend `/api/v1/calculations/*` endpoints.
- Next: replace the demo store module by module with real persistence, starting with Phase 4 (auth + orgs). Keep
  each screen's behaviour; swap `demo/service.ts` calls for `lib/api.ts` calls one feature at a time.
- Open questions (REQUIREMENTS.md §5) are unanswered, so the documented defaults apply: INR + configurable GST,
  demo-labelled benchmark data, LLM off by default (Claude adapter first), DXF but not DWG, manual plan/credit
  assignment, synthetic test drawings.

## Non-negotiable rules (from the user's master instructions)

- Never invent dimensions, tolerances or materials. Keep provenance separate:
  extracted / inferred / calculated / user_entered / user_confirmed, with source reference and confidence.
- All money maths is deterministic Python using `Decimal` in `backend/engines/`. An LLM never determines costs.
- No hardcoded business rates. Demo data must be labelled as demo.
- No fake functionality or dead buttons. Never claim a feature works without testing it.
- Every tenant table has `organization_id`; every query is org-scoped.
- One phase at a time: models + migration + API + UI + tests together, then update docs and this file.
- Git: commits carry only the user's name. **No Claude co-author or attribution lines.**

## Layout and conventions

- `backend/app/core/` config (pydantic-settings, `get_settings()`), logging (JSON, request id), errors
  (`AppError` subclasses → `{"error": {code, message, details, request_id}}`), middleware, storage (`Storage`
  interface, `LocalStorage`; S3 comes in Phase 14).
- `backend/app/db/` `Base` with naming convention, `UUIDPrimaryKeyMixin`, `TimestampMixin`, `get_db`.
  **Register new model modules in `app/db/models.py`** so Alembic sees them.
- `backend/app/modules/<domain>/` models, schemas, repository, service, router. Routers are mounted under `/api/v1` in
  `app/main.py`.
- `backend/engines/` pure functions with no FastAPI or SQLAlchemy imports. They reject floats and raise on missing
  inputs instead of using zero.
- `backend/worker/` Celery app (`worker.celery_app`), queues `default`, `analysis`, `documents`. Tasks must be
  idempotent (acks_late).
- Migrations: `backend/alembic/versions/`, file names `YYYYMMDD_<rev>_<slug>.py`, sequential short revision ids
  (`0001`, `0002`, ...). Every migration must downgrade cleanly; the integration test checks this.
- Frontend: `src/app` (shell, routing, `auth.tsx` with the role→permission map), `src/components/ui` (Button, Field/
  Input/Select, Card/PageHeader/StatTile, DataTable, Modal/ConfirmDialog, Tabs, Badge/EnumBadge, Toast, States),
  `src/features/<domain>`, `src/lib/api.ts` (`apiFetch`, `ApiError`), `src/lib/calculations.ts` (backend engines),
  `src/lib/mutation.ts` (`useAppMutation`: invalidate + toast). Tailwind v4 tokens are in `src/index.css`
  (`navy-50…900`). The Vite dev server proxies `/api` to 127.0.0.1:8000.
- Demo layer: `src/demo/types.ts` mirrors DATABASE_SCHEMA; `seed.ts` (bump `DEMO_DB_VERSION` when its shape
  changes); `service.ts` mirrors API_STRUCTURE; `rules.ts` holds the feasibility/plan-template/quality rules (move them
  to `backend/engines` in Phases 8 and 9). Seeded estimate and quote numbers come from the Python engines and must stay
  consistent with them.
- UI rules: no dead controls (hide what a role can't do), every list has empty/loading/error states, scroll
  containers are `relative overflow-x-auto`, and Cards are `min-w-0` (both prevent page-level horizontal overflow).
  A blank required input never becomes 0. For example, secondary cost is required when the plan has outsourced ops.

## Commands

- Backend unit tests: `cd backend && .venv/Scripts/python -m pytest -m "not integration"`
- Lint/format: `.venv/Scripts/python -m ruff check . && .venv/Scripts/python -m ruff format --check .`
- Integration (Docker): `docker compose run --rm -e DATABASE_URL=...specruby_test api pytest -m integration`
  (worker must be running for the Celery round-trip test)
- Frontend: `cd frontend && npm run typecheck && npm test && npm run build`
  (on this laptop use `npx vitest run --no-file-parallelism --testTimeout=120000`; RAM and CPU are very tight)
- Browser tour: run the API natively and `npm run dev`, then `npx playwright test` (375/768/1440 px; fails on console
  errors or horizontal overflow; `SHOT_DIR=<dir>` saves screenshots). `node e2e/probe-overflow.mjs <path> <width>`
  finds what overflows.
- Full stack: `docker compose up --build`, then open http://localhost:8080

## Environment notes (this machine)

- Windows 11, Git Bash plus PowerShell. Docker Desktop + WSL2 installed; if `docker` isn't on PATH in a shell,
  it's at `C:\Program Files\Docker\Docker\resources\bin`. Python 3.13 is the local venv (Docker uses 3.12). Node 26.
- A native PostgreSQL 15 service exists but is stopped. Don't use it. Compose Postgres is on host port **5433**.
- `.env` (git-ignored) holds generated local secrets. `.env.example` is the template. For a native API, copy it to
  `backend/.env` (also git-ignored).
- Use `127.0.0.1`, not `localhost`, for host-side service URLs. Windows resolves localhost to IPv6 first, and Docker
  only forwards IPv4, which made connections take 2–20 s. Vite itself listens on `localhost` (IPv6).
- The machine has 7.7 GB RAM with Docker, VS Code and Chrome running. Stop the compose stack (`docker compose stop`)
  when it isn't needed.
