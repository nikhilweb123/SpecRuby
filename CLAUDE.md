# SpecRuby – Project Context

Manufacturing RFQ automation SaaS. Requirements source: `SpecRuby_Project_Analysis.pdf` (user's Downloads),
captured in `docs/REQUIREMENTS.md`. Approved design: `docs/ARCHITECTURE.md`, `docs/DATABASE_SCHEMA.md`,
`docs/API_STRUCTURE.md`. Work order and acceptance checks: `docs/DEVELOPMENT_PHASES.md`.

## Current status

- Phase 1 (docs): approved.
- Phase 2 (setup & infrastructure): **done and verified (2026-11-28)**. Full compose stack healthy; unit tests
  (py3.12 + 3.13), integration tests (migration down/up, readiness, Celery round trip), frontend
  typecheck/tests/build, readiness 503 when Redis is stopped, Nginx security headers.
- Next: Phase 3 (UI/UX design system + dashboard shell).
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
- Frontend: `src/app` (shell, routing), `src/features/<domain>`, `src/lib/api.ts` (`apiFetch`, `ApiError`).
  Tailwind v4 tokens live in `src/index.css` (`navy-50…900`). The Vite dev server proxies `/api` to :8000.

## Commands

- Backend unit tests: `cd backend && .venv/Scripts/python -m pytest -m "not integration"`
- Lint/format: `.venv/Scripts/python -m ruff check . && .venv/Scripts/python -m ruff format --check .`
- Integration (Docker): `docker compose run --rm -e DATABASE_URL=...specruby_test api pytest -m integration`
  (worker must be running for the Celery round-trip test)
- Frontend: `cd frontend && npm run typecheck && npm test && npm run build`
- Full stack: `docker compose up --build`, then open http://localhost:8080

## Environment notes (this machine)

- Windows 11, Git Bash plus PowerShell. Docker Desktop + WSL2 installed; if `docker` isn't on PATH in a shell,
  it's at `C:\Program Files\Docker\Docker\resources\bin`. Python 3.13 is the local venv (Docker uses 3.12). Node 26.
- A native PostgreSQL 15 service exists but is stopped. Don't use it. Compose Postgres is on host port **5433**.
- `.env` (git-ignored) holds generated local secrets. `.env.example` is the template.
