# SpecRuby – Architecture

Status: **Draft for approval**. Requirement IDs refer to [REQUIREMENTS.md](REQUIREMENTS.md).

## 1. Overview

A **modular monolith** API plus background workers. One deployable backend keeps transactions,
migrations and auth simple for the team size; each domain is a self-contained module so it can be split
out later if needed.

```
                ┌──────────────────────────────┐
  Browser ───▶  │ Nginx  (TLS, static SPA,      │
                │        /api reverse proxy,    │
                │        upload size limit)     │
                └──────┬───────────────┬───────┘
                       │ static        │ /api/v1
                       ▼               ▼
              React SPA (Vite)   FastAPI app (uvicorn, N replicas)
                                   │   │   │
                     ┌─────────────┘   │   └──────────────┐
                     ▼                 ▼                  ▼
               PostgreSQL 16      Redis 7           File storage
              (data, audit,     (Celery broker,     (local volume now; S3, private
               Alembic)          rate limits,        bucket, SSE encryption)
                                 job progress)             ▲
                                       │                   │
                                       ▼                   │
                              Celery workers ──────────────┘
                              • analysis queue  (OCR, PDF, STEP, LLM)
                              • documents queue (PDF/Excel generation)
                              • default queue   (emails, imports)
```

## 2. Layers and repository layout

```
SPECRUBY/
├── frontend/                 React + Vite + TypeScript + Tailwind
│   └── src/
│       ├── app/              router, providers, auth guard, layout shell
│       ├── components/ui/    design system: Button, Input, Table, Modal, Badge, Tabs, Card, Chart…
│       ├── features/<domain>/  pages, forms, hooks, API calls per domain
│       ├── lib/              api client (fetch wrapper, token refresh), formatters, zod schemas
│       └── types/            generated OpenAPI types
├── backend/
│   ├── app/
│   │   ├── core/             config (pydantic-settings), security, logging, errors, rate limit, deps
│   │   ├── db/               engine, session, base model, tenant mixin, Alembic env
│   │   ├── modules/
│   │   │   ├── auth/  organizations/  subscriptions/  rfqs/  documents/
│   │   │   ├── analysis/  masters/ (machines, materials, processes, tools, gauges)
│   │   │   ├── costing/  feasibility/  process_planning/  quality/  vave/
│   │   │   ├── quotations/  bom/  benchmarking/  reports/  admin/  audit/
│   │   │   └── <each>: models.py schemas.py repository.py service.py router.py
│   │   └── main.py           app factory, router registration
│   ├── engines/              pure, framework-free Python (no DB, no HTTP) — unit-tested heavily
│   │   ├── costing/          cost formulas (Decimal)
│   │   ├── feasibility/      capability matching
│   │   ├── planning/         operation templates, tool/gauge derivation
│   │   └── vave/             rule checks
│   ├── ai/                   drawing pipeline (see §5) — no DB, returns typed results
│   ├── worker/               Celery app + tasks (thin: load → call ai/engines → persist)
│   ├── alembic/
│   └── tests/                unit (engines, ai parsers) · integration (API + Postgres)
├── infra/nginx/  docker-compose.yml  docker-compose.prod.yml
└── docs/
```

**Rule:** routers → services → repositories/engines. Engines and `ai/` never import FastAPI or SQLAlchemy,
so the costing maths and parsers can be tested with plain inputs.

## 3. Multi-tenancy and security

| Concern | Design |
|---|---|
| Tenant isolation | Every tenant table has `organization_id` (FK, indexed). Repositories receive the current org from the auth context and always filter by it; a base `TenantRepository` makes un-scoped queries impossible by default. Integration tests attempt cross-org access on every endpoint. Postgres Row-Level Security added in Phase 14 as defence-in-depth. |
| Authentication | Email + password (argon2id). Access JWT (15 min, in memory on client) + refresh token (7 days, httpOnly Secure SameSite=Strict cookie, stored hashed, rotated on use, revocable). |
| Authorization | Role → permission map in code (`rfq:create`, `estimate:approve`, …). FastAPI dependency `require(permission)`. Approval endpoints require `engineer`+ role. |
| Files | Private storage (local volume in dev, S3 bucket in prod), key `org/{org_id}/rfq/{rfq_id}/{uuid}`; original filename only in DB. Encryption at rest. Downloads streamed through the API (local) or a presigned URL (S3, 5 min) after permission check. Content sniffing (magic bytes), size limit, filename sanitisation. Optional ClamAV scan (Phase 14). |
| Rate limiting | Redis-backed (slowapi): strict on auth endpoints, per-org on analysis. |
| Secrets | Only from environment / `.env` (git-ignored); `.env.example` committed. |
| Audit | Append-only `audit_log` written in the same transaction as the change. |
| Errors | Central exception handlers → `{error: {code, message, details, request_id}}`; no stack traces to clients. Structured JSON logs with request_id and org_id. |
| CORS / headers | Strict origin list; security headers (CSP, HSTS, X-Content-Type-Options) at Nginx. |

## 4. Data provenance model (core to AI rules)

Every manufacturing fact about a part (dimension, tolerance, material, finish, envelope…) is a
`part_characteristic` row with:

- `value`, `unit`, `characteristic_type`
- `provenance`: `extracted | inferred | calculated | user_entered | user_confirmed`
- `source_document_id`, `page`, `bbox`, `raw_text`, `method` (`pdf_text`, `ocr`, `step`, `llm`, `rule`)
- `confidence` (0–1), `review_status` (`pending | confirmed | corrected | rejected`)
- corrections create a new row linked via `supersedes_id` — originals are never overwritten

Costing, feasibility and planning read only `user_confirmed`/`user_entered`/`calculated` values for
critical fields. This enforces "never invent, keep sources separate, engineer approves".

## 5. AI drawing analysis pipeline (`backend/ai/`)

Runs in the `analysis` Celery queue. Each stage is a pure function with typed output.

```
document ──▶ 1. classify  (magic bytes → pdf_vector | pdf_raster | image | step | dxf | other)
         ──▶ 2. extract text with positions
                 pdf_vector → PyMuPDF words + bbox (exact text, confidence 1.0 for text)
                 pdf_raster / image → render 300 dpi → OpenCV (deskew, threshold, denoise)
                                      → Tesseract OCR (word bbox + confidence)
                 dxf → ezdxf (TEXT/MTEXT/DIMENSION entities)
                 step → OCP (OpenCascade): bbox, volume, area, cylindrical faces → hole candidates
         ──▶ 3. parse  (deterministic grammar/regex)
                 dimensions: Ø25, R5, 45°, M10x1.5, 25±0.05, 25 +0.02/-0.01, Ø25 H7, Ra 1.6, GD&T frames
                 title block: material, part no, revision, scale, general tolerance standard
         ──▶ 4. gap & conflict rules (FR-06) → findings with suggested clarifications
         ──▶ 5. optional LLM step (org opt-in, FR-05.6)
                 input: extracted text spans only; output: structured JSON (validated by schema),
                 every field must cite span ids; unverifiable fields dropped; provenance = inferred
         ──▶ 6. persist characteristics + findings + job report
```

- LLM access is behind an `LLMProvider` interface (first adapter: Anthropic Claude). It never receives
  rates and is never asked for costs, cycle times or prices.
- Confidence: vector text 0.95+, OCR uses Tesseract word confidence × parse certainty, LLM-inferred capped at 0.6.

## 6. Calculation engines

- **Decimal** arithmetic everywhere for money; quantize to 2 dp only at presentation/quote lines; money columns `NUMERIC(14,4)`.
- Cost engine input is a fully resolved, immutable `CostInput` (characteristics + rate versions + plan).
  Output includes every intermediate line so the breakdown is explainable. Input JSON is snapshotted on the estimate.
- Rates (`material_rates`, `machine_rates`, `process_rates`) have `effective_from/effective_to`; the engine
  resolves the version valid at the estimate date. No business rate is hardcoded; demo seed data lives in a
  labelled seed script.
- Feasibility engine: per operation, filter machines by envelope ⊇ part, tolerance capability ≤ required,
  Ra capability ≤ required, operation supported → verdict + reasons.

## 7. Background jobs

- Celery + Redis; tasks are idempotent (keyed by job id), retried with backoff on transient errors,
  `analysis_jobs` table holds status/progress/errors so the UI can poll (`GET /jobs/{id}`).
- Queues: `analysis` (CPU-heavy, concurrency = cores), `documents` (PDF/Excel), `default`.
- Credits are reserved when a job is queued and committed/refunded on completion/failure.

## 8. Documents output

- PDF: Jinja2 HTML templates → **WeasyPrint** (runs in Docker image with its system libraries).
- Excel: **openpyxl**.
- Customer-specific quotation templates stored per org/customer as versioned Jinja2 HTML with a whitelisted
  field set (sandboxed environment — no arbitrary code).

## 9. Frontend

- React 18 + TypeScript + Vite + Tailwind; **TanStack Query** (server state), **React Router**, **React Hook Form + Zod**,
  **TanStack Table**, **Recharts**, **react-pdf** (drawing viewer with bbox highlights).
- API types generated from FastAPI OpenAPI (`openapi-typescript`) so frontend/backend contracts stay in sync.
- Design tokens: navy primary (`#1E3A5F` / Tailwind custom `navy-50…900`), white surfaces, slate greys,
  Inter font, 4-px spacing scale, one table/form/modal component set. No decorative animation.
- Layout: left sidebar (collapsible on tablet, drawer on mobile), top bar with org switcher/user menu.

## 10. Environments and deployment

| Env | How |
|---|---|
| Dev | `docker compose up --build`: Postgres, Redis, migrate (one-shot), API, worker, Nginx+SPA. API and Vite can also run natively against the compose Postgres (host port 5433) and Redis |
| Test | pytest against a disposable Postgres (compose service), Vitest + Playwright for frontend |
| Prod | `docker-compose.prod.yml`: Nginx + API + workers + Postgres + Redis + S3-compatible storage (managed S3 or a self-hosted alternative); Alembic migrate on deploy |

**Windows note:** Celery is not officially supported on Windows and Tesseract/OpenCascade installs are fiddly,
so workers run in Docker during development. Docker Desktop is therefore a prerequisite.

## 11. Key dependency choices (pinned versions decided in Phase 2)

| Purpose | Choice | Why |
|---|---|---|
| API | FastAPI, Pydantic v2, uvicorn | already in use, typed |
| ORM / migrations | SQLAlchemy 2.0, Alembic, psycopg 3 | standard, async-optional |
| Auth | pyjwt, argon2-cffi | maintained, no heavy framework |
| Jobs | Celery 5, Redis | required by brief |
| Storage | `Storage` interface: local-volume backend (Phase 2), S3 backend via boto3 (Phase 14) | MinIO stopped publishing community Docker images in 2025, so no MinIO dependency; callers never see the backend |
| PDF read | PyMuPDF | fast, word bboxes, renders pages |
| OCR | **RapidOCR** (PaddleOCR models on ONNX Runtime) + OpenCV pre-processing | offline (drawings never leave the server), pip-installable on Windows and Linux; replaced Tesseract in Phase 6 |
| STEP | OCP (cadquery-ocp wheels) | pip-installable OpenCascade |
| DXF | ezdxf | pure Python |
| PDF/Excel out | WeasyPrint, openpyxl | HTML templates, mature |
| Rate limit | slowapi | Redis backend |
| Tests | pytest, httpx, factory-boy; Vitest, Playwright | |

## 12. What happens to the existing prototype

The current `backend/app` (single-file API, float money, `create_all`, stub analysis) and `frontend/src/main.jsx`
are replaced in Phase 2 by the structure above. The working ideas (RFQ CRUD, cost breakdown, feasibility
matching, assembly sum) are carried forward into the new modules with their existing tests ported.
