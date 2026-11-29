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
- Phase 4 is done (2026-11-29): auth (argon2id, 15-minute access JWT kept in memory, rotating httpOnly refresh cookie
  with reuse detection, lockout, Redis rate limits), organisations, memberships and roles, invitations, plans,
  subscriptions, the credit ledger, referral credits, platform admin and the audit log. The customer and RFQ APIs
  (CRUD, server-side filters, workflow and history, dashboard) also landed early from Phase 5. Migration 0002.
  `python -m app.cli seed-demo` creates the demo company with fixed UUIDs.
- Phase 5 is done (2026-11-29): RFQ documents are live. Migration 0003. Upload is content-sniffed
  (`modules/documents/sniff.py`: the bytes must match both the extension and the kind), limited to 50 MB and 20 per RFQ,
  stored AES-256-GCM encrypted (`EncryptedStorage`, key in `STORAGE_ENCRYPTION_KEY`, object key as AAD), with
  revisions by filename. Downloads are attachment-only and audited; deletes are soft and limited to owner/admin.
  `seed-demo` stores synthetic demo files.
- Phase 6 is done (2026-11-29): drawing analysis is live. Migration 0004 (analysis_jobs, extracted_text_spans,
  part_characteristics, analysis_findings). `backend/ai/` is pure: `extract.py` (PyMuPDF text layer with line bboxes;
  pages with < 20 characters are rendered at 300 dpi, then OpenCV clean-up and RapidOCR, offline ONNX; DXF via ezdxf,
  where DIMENSION entities count as dimensions), `parse.py` (regex rules; values only when written; fit codes are kept
  as codes and ISO 286 limits are NOT computed; OCR text like "40 H7" without Ø becomes an *inferred* diameter at ≤ 0.6
  confidence; a lost ± ("28-0.05") is left unparsed), `gaps.py` (missing, conflict and low-confidence findings).
  The job runs in Celery (`analysis.run_drawing_analysis`, idempotent) and charges
  `ANALYSIS_CREDITS_PER_DOCUMENT` (10), refunded on failure. A re-run replaces only unreviewed machine readings.
  Review: confirm, correct (new row supersedes; the original is kept), reject, manual entry; findings are resolved
  or waived with a note. Costing, feasibility and quality read only confirmed or entered values from the API.
  STEP geometry is NOT analysed yet (no OCP), and the LLM step is not implemented (off by default anyway).
- Phase 7 is done (2026-11-29): masters and costing are live. Migration 0005 (machines, materials, secondary_processes, cutting_tools, their effective-dated `*_rates`, cost_estimates). Engine `engines/costing/estimate.py` (`ENGINE_VERSION estimate/1.0`; every line rounded half-up to 0.01 and totals are sums of rounded lines; scrap credit only when net weight is given). `modules/costing/service.py` `resolve()` fills blank rates from the master rate in force today, records overrides, takes blank percentages from organisation settings, and snapshots sources and rate ids into the estimate. Approve (`engineering:approve`) supersedes the previous approved version. RFQ status `costed` needs an estimate and `approved` an approved estimate (409 `PRECONDITION`). `/calculations/piece-cost` was removed. `seed-demo` seeds masters (ids 70…/71…/72…/73…) and approved estimates through the real service. Not built: Excel import, gauges, benchmark comparison.
- Phases 8–10 are done (2026-11-29): feasibility, process planning, tool and gauge requirements, quality plans and VA/VE are live. Migration 0006 (gauges, process_plans, feasibility_reports, quality_plans, vave_proposals). Engines `engines/engineering/` (`common.py` part requirements traced to their characteristic; `feasibility.py`: capability ≤ half the band, thin margin when > a third, envelope by swing or sorted XYZ travel; `planning.py`: family templates plus thread/heat-treatment/coating ops, times never generated; `resources.py`: H7 → plug, k6 → snap, threads, 10:1 instrument rule; `quality.py`; `vave.py`: savings = two runs of `costing.estimate.from_snapshot`). Fit codes without written limits are flagged as a risk, never computed. Service `modules/engineering/service.py` reads only `review_status == confirmed`. Documents are versioned draft → approved → superseded; approval needs `engineering:approve`; RFQ `approved` also needs an approved plan and a not-`not_feasible` approved report for it. Editing a plan supersedes its reports; approving a report or quality plan whose drawing values or machines changed is 409 `STALE`. `seed-demo` confirms readings with confidence ≥ 0.8 for RFQs 1/2/4 and builds their documents through the services (gauge ids 75…). Not built: PDF/XLSX exports, ISO 286 limits, part-length checks.
- Phases 11–13 are implemented (2026-11-30): quotations and templates (`modules/quotations`, `engines/quotation`; price breaks are alternative options, never summed; issued quotes are locked and their PDF/XLSX stored), BOM/assembly costing (`engines/bom`, ≤ 50 rows), subscription renewal/expiry/change requests, benchmarks, reports. Migration 0007. The browser demo store is gone (`src/demo/` keeps only shared types, ids and the status map). `/calculations/*` was removed.
- **They are not accepted yet.** Audit reports are in `docs/audit/` (kept local: the repo is public, do not commit them). NOT production ready: no email delivery, no production stack/TLS/backups; real PDF reading and rendering, the Celery queue, `citext`, the production build and responsive layout are unverified.
- Anything that reads a total and then adds to it (credits, seats, monthly RFQs) must call `subscriptions.service.lock_limits` first; `tests/integration/test_concurrency.py` guards this.
- New routes must pass `tests/integration/test_api_surface.py` (auth on every route, viewer can't write, no 500s) as well as tenant isolation.
- Next: close the audit blockers, then Phase 14.
  a time and keep the screen behaviour.
- Open questions (REQUIREMENTS.md §5) are unanswered, so the documented defaults apply: INR + configurable GST,
  demo-labelled benchmark data, LLM off by default (Claude adapter first), DXF but not DWG, manual plan/credit
  assignment, synthetic test drawings.

## Non-negotiable rules (from the user's master instructions)

- Never invent dimensions, tolerances or materials. Keep provenance separate:
  extracted / inferred / calculated / user_entered / user_confirmed, with source reference and confidence.
- All money maths is deterministic Python using `Decimal` in `backend/engines/`. An LLM never determines costs.
- No hardcoded business rates. Demo data must be labelled as demo.
- No fake functionality or dead buttons. Never claim a feature works without testing it.
- Every tenant table has `organization_id`; every query is org-scoped through `ctx.org_id` from `require(...)` in
  `app/modules/identity/deps.py`. Another tenant's id must return **404** (never 403, so ids can't be probed). Membership
  and role are re-checked in the database on every request (the token alone is not trusted).
  `tests/integration/test_tenant_isolation.py` must keep passing. Add every new endpoint to it.
- One phase at a time: models + migration + API + UI + tests together, then update docs and this file.
- Git: commits carry only the user's name. **No Claude co-author or attribution lines.**

## Layout and conventions

- `backend/app/core/` config (pydantic-settings, `get_settings()`), logging (JSON, request id), errors
  (`AppError` subclasses → `{"error": {code, message, details, request_id}}`), middleware, storage (`Storage`
  interface; `get_storage()` = `EncryptedStorage(LocalStorage)`. **Losing `STORAGE_ENCRYPTION_KEY` loses every file**;
  back it up with the database. S3 comes in Phase 14).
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
- Live API client: `src/lib/api.ts` (in-memory token, one shared refresh on 401, `specruby.session` hint) and
  `src/lib/backend.ts` (typed endpoints). Session: `src/app/auth.tsx` (permissions come from `/auth/me`).
- `src/lib/commercial.ts` is the typed client for quotations, assemblies, benchmarks, reports and billing. Seed ids in `backend/app/cli.py` match `src/demo/ids.ts`.
- UI rules: no dead controls (hide what a role can't do), every list has empty/loading/error states, scroll
  containers are `relative overflow-x-auto`, and Cards are `min-w-0` (both prevent page-level horizontal overflow).
  A blank required input never becomes 0. For example, secondary cost is required when the plan has outsourced ops.

## Commands

- Backend unit tests: `cd backend && .venv/Scripts/python -m pytest -m "not integration"`
- Lint/format: `.venv/Scripts/python -m ruff check . && .venv/Scripts/python -m ruff format --check .`
- Integration (native, against the compose Postgres and Redis): set `DATABASE_URL=...@127.0.0.1:5433/specruby_test`
  and `REDIS_URL=redis://127.0.0.1:6379/0`, then `pytest -m integration`. Analysis jobs run inline
  (`CELERY_TASK_ALWAYS_EAGER=true`, set by the integration conftest). Tests never flush Redis; they only delete their
  own keys.
- Sample drawings for tests live in `app/modules/documents/demo_files.py`: vector PDF, image-only noisy scan, PNG and
  DXF. Their PDFs declare WinAnsiEncoding so ±, Ø and µ render correctly (a missing encoding turned ± into –).
- Native worker for the browser tour: `.venv/Scripts/python -m celery -A worker.celery_app worker -P solo
  -Q default,analysis,documents`.
- Frontend UI tests use `src/test/fakeApi.ts`, which routes fetch to handlers so the real client is exercised.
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
