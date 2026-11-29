# SpecRuby – Development Phases

Status: Approved. **Phase 1 ✅ · Phase 2 ✅ · Phase 3 ✅ (UI in demo mode) · Phase 4 ✅ · Phase 5 ✅ · Phase 6 ✅ · Phase 7 ✅ · Phases 8–10 ✅ (2026-11-29: feasibility, planning, tools/gauges, quality, VA/VE)** · Phases 11–13 implemented 2026-11-30 but **not marked done**: acceptance checks needing a real PDF library and browser have not run. Phases 8–10 deferred PDF/XLSX exports of plans and reports, ISO 286 fit-limit calculation (fits without written limits are flagged, never guessed), part-length checks and alternative routes. Phase 7 deferred the Excel import/export of masters, gauges and the benchmark comparison. Phase 6 deferred STEP geometry (OCP) and the optional LLM step. Page previews moved to Phase 6 (they need PyMuPDF rendering). Each phase ends with: migrations + API + UI + tests passing + docs/CLAUDE.md
updated. A phase is only marked done after its acceptance checks have actually been run.

## UI-first change (2026-11-28)

At the user's request the complete UI (Phases 3–13 screens) was built before their backends, running on a clearly
labelled browser demo store (`frontend/src/demo/`). Money maths already uses the real backend engines through
`/api/v1/calculations/*`. Each later phase now means **persistence + API + server-side rules + replacing that
feature's demo calls**, keeping the tested screen behaviour. The feasibility, plan-template and quality rules in
`demo/rules.ts` move to `backend/engines` in Phases 8 and 9.

## Priorities

1. **P0 – core workflow** (the PDF's "implement the core workflow first"): auth → RFQ → upload → analysis + review → costing → feasibility → process plan → quotation.
2. **P1 – completes the brief**: quality plan, tools/gauges, VA/VE, BOM/assembly, subscriptions/credits.
3. **P2 – data-dependent / analytics**: benchmarking (needs real data), reports, admin analytics.

## Phases

| # | Phase | Delivers | Acceptance checks | Req IDs |
|---|---|---|---|---|
| 1 | Requirements, architecture, DB design | These docs, open questions | Your approval | all |
| 2 | Project setup & infrastructure | New backend layout, config, logging, error handling, Alembic, Docker Compose (Postgres, Redis, migrate, API, worker, Nginx), local file storage behind a `Storage` interface, TS+Tailwind frontend scaffold, CI-ready test commands, `.env.example`, CLAUDE.md. Prototype replaced; its tests ported | `docker compose up` healthy; `/health/ready` green; pytest + vitest + build pass; migration upgrade/downgrade works | NFR-03,05,08 |
| 3 | UI/UX & dashboard shell | Design tokens, component library (table, form fields, modal, tabs, badge, empty/error/loading states, charts), app layout (sidebar, top bar, responsive), dashboard page wired to real `/dashboard` (empty states until data exists) | Component tests; visual check at 375/768/1440 px; no dead buttons | NFR-07, FR-18.2 |
| 4 | Auth & organization management | Register/login/refresh/logout/reset, RBAC, memberships, invitations, org profile, plans + credit ledger + referral codes, onboarding checklist, audit log foundation, rate limiting | Cross-org access tests on every endpoint; role matrix tests; lockout test | FR-01, FR-02, FR-20 |
| 5 | RFQ & document management | Customers, RFQs + status workflow, multi-qty, secure upload to private storage (sniffing, size limits, revisions), authorised downloads, page previews, RFQ workspace UI | Upload each supported type; rejected types/oversize; other org cannot download | FR-03, FR-04 |
| 6 | AI drawing analysis | Celery pipeline: PDF text, OCR, DXF, STEP geometry, dimension/tolerance parser, gap/conflict rules, optional LLM adapter, characteristics + findings, review UI with bbox highlights, confirm/correct/approve, clarification sheet export, credit debit/refund | Parser unit tests on a labelled corpus of sample drawings (demo set committed); measured precision/recall reported honestly; job failure path tested | FR-05, FR-06, FR-07 |
| 7 | Cost estimation | Master data (machines, materials, processes, rates with effective dates, cost settings) + Excel import; Decimal cost engine; estimate preview/versioning/compare/approve; breakdown UI | Engine unit tests with hand-calculated cases; rate change doesn't alter old estimates; missing inputs block | FR-08, FR-09 |
| 8 | Manufacturing feasibility | Capability matching engine, report UI, outsourcing/investment recommendations, approval, PDF export | Engine tests: envelope, tolerance, finish, unsupported op | FR-10 |
| 9 | Process planning & quality | Rule-based plan generation by part family, editable operations, tools & gauges derivation + inventory check, missing resources, quality plan generation, approvals, exports; cycle times feed costing | Plan generation tests per part family; H7 bore → plug gauge; plan → estimate integration test | FR-11, FR-12, FR-13 |
| 10 | VA/VE | Rule checks (tight tolerance, alt material, alt route), alternative estimates via cost engine, saving + risk, accept/reject | Savings equal difference of two engine runs | FR-14 |
| 11 | Quotations | Templates (org + customer-specific, sandboxed), quotation drafts from approved estimates, price breaks, tax, PDF/XLSX rendering job, revisions, lock on send | Rendered PDF content test; sent quote immutable; revision history | FR-15 |
| 12 | BOM & assembly costing | Assemblies, ≤50 items, sub-assemblies, known cost vs linked estimate, Excel import, assembly estimate | 50-item limit; missing child cost blocks total; nested BOM sum | FR-16 |
| 13 | Benchmarking & analytics | Benchmark datasets (demo-labelled seed + admin import), estimate vs benchmark, reports (turnaround, win/loss, quoted value, part history), platform admin dashboard | Report numbers checked against seeded fixtures | FR-17, FR-18, FR-19 |
| 14 | Testing, security & deployment | Postgres RLS, security headers, dependency audit, ClamAV option, Playwright E2E of core workflow, load test of API, prod compose + Nginx TLS, S3 storage backend, backup/restore script, deployment guide | E2E green; `pip-audit`/`npm audit` clean or justified; restore tested | NFR all |

## Technical risks

| Risk | Impact | Mitigation |
|---|---|---|
| OCR accuracy on raster drawings (rotated text, GD&T symbols) | Wrong/missing dims | Prefer vector PDF text; confidence + mandatory review; measure on test corpus; never auto-confirm |
| STEP parsing library install (OpenCascade) | Build friction, image size | `cadquery-ocp` wheels in worker image only; STEP optional if install fails on a platform |
| Celery/Tesseract on Windows dev machine | Dev blocked | Run workers in Docker; Docker Desktop prerequisite |
| WeasyPrint system deps on Windows | PDF gen fails locally | Generate in worker container |
| No real benchmark data | Module would be meaningless | Demo-labelled data + import tool; flag in UI |
| Sending customer drawings to external LLM | Confidentiality breach | LLM off by default, org opt-in, text-only spans, provider with no-training terms |
| Cost-rule correctness depends on each shop's practice | Mistrusted estimates | Every formula explainable line by line; configurable percentages; engineer approval |
| Scope size (18 modules) | Long timeline | Strict phase order, P0 first, no phase starts before previous passes |

## Dependencies between phases

```
2 → 3 → 4 → 5 → 6 → 7 → (8, 9) → 10 → 11
                       7 → 12
               4 → (subscriptions used by 6 for credits)
                       7 → 13 (benchmarks compare estimates)
all → 14
```

## Prerequisites on your machine

- Docker Desktop with WSL2 (for Postgres, Redis, workers)
- Node.js 20 LTS+, Python 3.12 (3.13 is installed; 3.12 recommended for OCR/CAD wheel compatibility — Docker images will use 3.12)
- Sample engineering drawings (vector PDF, scanned PDF, STEP) you are allowed to use for testing — or I create synthetic ones
