# SpecRuby

Manufacturing RFQ automation and cost estimation for SME manufacturers: engineering drawings in,
cost estimates, feasibility reports, process plans and quotations out.

**Status:** infrastructure (Phase 2) is complete, and the full UI runs in **demo mode**. Every screen works
against a demo data store in the browser. Cost and quotation maths always run on the real backend `Decimal`
engines. The persistent backend for each module is delivered phase by phase; see
[docs/DEVELOPMENT_PHASES.md](docs/DEVELOPMENT_PHASES.md).

## Demo mode

| What | How it works now | Becomes real in |
|---|---|---|
| Sign-in, register, roles | Demo accounts in the browser (password `demo123`); role permissions enforced in the UI | Phase 4 (JWT, server-side RBAC) |
| RFQs, documents, review, plans, feasibility, quality, quotations, masters, users, audit | Browser `localStorage` store, seeded with fictional data labelled "(Demo)" | Phases 5–13 |
| Piece cost, quotation totals | **Live backend** `POST /api/v1/calculations/*` (Decimal engines) | Already real |
| Drawing analysis (OCR/PDF/STEP) | Pre-analysed demo RFQs; new RFQs take manual entry (shown as user-entered) | Phase 6 |

All demo data is fictional. "Reset demo data" in the top banner restores the original demo company.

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

# Backend integration tests (real Postgres/Redis, separate test database)
docker compose run --rm -e DATABASE_URL=postgresql+psycopg://specruby:<password>@db:5432/specruby_test api pytest -m integration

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
