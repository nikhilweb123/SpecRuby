# SpecRuby

Manufacturing RFQ automation and cost estimation for SME manufacturers: engineering drawings in,
cost estimates, feasibility reports, process plans and quotations out.

**Status:** Phases 1, 2, 4, 5 and 6 are complete. Accounts, organisations, roles, invitations, subscriptions,
credits, customers, RFQs, documents (encrypted at rest), drawing analysis with engineer review, and the audit log
are **live** (PostgreSQL, tenant-isolated).
The remaining modules still run as browser **demo modules**. See [docs/DEVELOPMENT_PHASES.md](docs/DEVELOPMENT_PHASES.md).

## What is live and what is demo

| Area | Status |
|---|---|
| Sign-in, registration, password reset, invitations, roles, organisation settings, plans, credits, platform admin | **Live API** (JWT + rotating refresh cookie, server-side permissions) |
| Customers, RFQs, RFQ status workflow and history, dashboard RFQ figures, audit log | **Live API**, every query scoped to the caller's organisation |
| RFQ documents: upload, revisions, download, removal | **Live API**. Content-checked (magic bytes must match the extension and type), 50 MB limit, AES-256-GCM encrypted at rest, download audited, removal soft-deleted and audited |
| Machines, materials, secondary processes, cutting tools and their effective-dated rates | **Live API**. Rates are never edited: a new rate takes effect on its date, and history is kept |
| Cost estimates | **Live API**. Decimal engine (`backend/engines/costing/estimate.py`): material with wastage and scrap credit, machine and labour time, setup spread over the batch, tooling, one-time costs, secondary operations (per piece, per kg or per batch with a minimum charge), rejection, overhead and profit, for several quantities. Every line shows its formula. Versions snapshot their inputs and rate sources, can be compared, and are approved by an engineer |
| Assembly cost, quotation totals | **Live API** (`/api/v1/calculations/*`, Decimal engines) |
| Drawing analysis and engineer review | **Live API + Celery worker**. PDF text layer, OCR for scans and images (RapidOCR, offline), DXF text and dimension entities. Deterministic parser; every value keeps its source page, region, raw text and confidence; gap and conflict findings; confirm, correct (original kept), reject, manual entry; page preview with highlight; 10 credits per drawing, refunded on failure |
| Process plans, tool and gauge requirements, feasibility, quality plans, VA/VE | **Live API**, engineer-approved and versioned. Engines in `backend/engines/engineering/` read only engineer-confirmed drawing values and the machine, tool and gauge masters; every result lists its assumptions and risks. VA/VE savings are the difference of two cost-engine runs |
| Quotations | Browser demo module (`localStorage`), attached to live RFQ ids. Phase 11 makes it live |

### Demo company

```powershell
cd backend
.venv\Scripts\python -m app.cli seed-demo          # add --reset to recreate it (refused in production)
```

Sign in with `owner@ / admin@ / engineer@ / estimator@ / viewer@ / platform@demo.example.com`; the password for all of
them is `demo123`. The demo RFQs come with synthetic drawing files, each clearly marked as synthetic. HM-118 is an
image-only "scan", so it exercises OCR. `seed-demo` runs the real analysis pipeline on them, and the results wait for
engineer review. It also seeds demo-labelled machine, material, process and tool rates and approved estimates for RFQ-1001, RFQ-1002 and RFQ-1004, plus demo gauges. For those three RFQs an engineer has confirmed the clear drawing readings (low-confidence ones stay pending), and their plans, feasibility reports and quality plans are approved; RFQ-1002 has a VA/VE proposal.

Analysis runs in the Celery worker. When developing natively on Windows, start one with
`.venv\Scripts\python -m celery -A worker.celery_app worker -P solo -Q default,analysis,documents`. All demo data is fictional. Set `VITE_SHOW_DEMO_ACCOUNTS=false` to hide the account list.

Email delivery isn't configured yet. Password-reset links are written to the API log, and invitation links are
shown to the admin who creates them (never in production).

| Doc | Contents |
|---|---|
| [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) | Functional/non-functional requirements, open questions |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Layers, security, AI pipeline, deployment |
| [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) | Planned tables |
| [docs/API_STRUCTURE.md](docs/API_STRUCTURE.md) | Planned REST endpoints |
| [docs/DEVELOPMENT_PHASES.md](docs/DEVELOPMENT_PHASES.md) | Phases, acceptance checks, risks |

## Stack

React 19 + Vite + TypeScript + Tailwind · FastAPI · PostgreSQL 16 + SQLAlchemy 2 + Alembic ·
Celery + Redis · Nginx · Docker Compose

## Run everything with Docker (recommended)

Prerequisite: Docker Desktop (Windows: with WSL2).

```powershell
copy .env.example .env      # then replace the secrets in .env
docker compose up --build
```

| URL | What |
|---|---|
| http://localhost:8080 | App (Nginx serving the SPA and proxying `/api`) |
| http://localhost:8080/api/v1/docs | API docs (disabled when `ENVIRONMENT=production`) |
| http://localhost:8080/api/v1/health/ready | Readiness: database + migrations, Redis, file storage |

Migrations run automatically (`migrate` service) before the API and worker start.

## Develop natively (faster reload)

Start only the infrastructure in Docker, and run the API and frontend on the host:

```powershell
docker compose up -d db redis

cd backend
py -3.12 -m venv .venv           # 3.12 matches the Docker image
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\alembic upgrade head
.venv\Scripts\uvicorn app.main:app --reload --port 8000

cd ..\frontend
npm install
npm run dev                      # http://localhost:5173, proxies /api to :8000
```

The backend reads `../.env` values from the environment. When running natively, copy `.env` into `backend/`
or set the variables in your shell. Celery workers are not supported on Windows, so run them in Docker
(`docker compose up -d worker`).

## Tests

```powershell
# Backend unit tests (no services needed)
cd backend; .venv\Scripts\pytest -m "not integration"

# Backend integration tests: auth, roles, tenant isolation, RFQs (real Postgres + Redis, separate test DB)
$env:DATABASE_URL="postgresql+psycopg://specruby:<password>@127.0.0.1:5433/specruby_test"
$env:REDIS_URL="redis://127.0.0.1:6379/0"
cd backend; .venv\Scripts\pytest -m integration          # the Celery round-trip test needs the worker running

# Lint
cd backend; .venv\Scripts\ruff check .; .venv\Scripts\ruff format --check .

# Frontend
cd frontend; npm run typecheck; npm test; npm run build

# Responsive browser tour (375 / 768 / 1440 px): needs `npm run dev` and the API running
cd frontend; npx playwright install chromium; npx playwright test
```

On low-memory machines, run `npx vitest run --no-file-parallelism` if test workers time out.

## Repository layout

```
backend/   app/ (core, db, modules)  engines/ (pure calculations)  worker/ (Celery)  alembic/  tests/
frontend/  src/ (app, components/ui, features, demo, lib)  e2e/ (Playwright)
infra/     nginx/  postgres/init/
docs/      requirements and design documents
```
