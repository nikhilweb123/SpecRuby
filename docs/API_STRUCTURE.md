# SpecRuby – API Structure

Status: Approved. **Implemented:** Auth, Organization & users, Invitations, Subscription & credits (`/plans`, `/subscription`), Customers, RFQs (+ status, history), Documents (upload, list, metadata, download, delete, page images), Analysis (start job, results, job status, characteristic confirm/correct/reject/add, finding resolve/waive), `/dashboard` (RFQ figures), `/audit`, Platform admin (`/admin/organizations`, plan, credits), Calculations. The other groups are still planned. REST, JSON, base path `/api/v1`. OpenAPI docs at `/api/docs` (disabled in production).

## Conventions

- Auth: `Authorization: Bearer <access JWT>`; refresh token in httpOnly cookie. The JWT carries `sub` (user) and
  `org` (active organization); the server re-checks membership and role on every request.
- All tenant resources are implicitly scoped to the active organization — there is no `org_id` in tenant URLs.
- Pagination: `?page=1&page_size=25` → `{items, total, page, page_size}`. Sorting `?sort=-created_at`. Filters as query params.
- Errors: `{"error": {"code": "RFQ_NOT_FOUND", "message": "...", "details": {...}, "request_id": "..."}}`
  with 400/401/403/404/409/413/415/422/429/500.
- Long tasks return `202 {job_id}`; poll `GET /jobs/{id}`.
- Optimistic concurrency on editable records via `version` (409 on conflict).
- Permission listed per endpoint group (O=owner, A=admin, E=engineer, S=estimator, V=viewer, P=platform admin).

## Endpoints

### Auth `/auth`
| Method | Path | Purpose | Who |
|---|---|---|---|
| POST | /auth/register | Create organization + owner | public |
| POST | /auth/login | Issue access + refresh; lockout after 5 failures | public (rate-limited) |
| GET | /auth/invitations/{token} | Preview an invitation | public (rate-limited) |
| POST | /auth/invitations/accept | Accept (new user sets a password; an existing user confirms theirs) | public (rate-limited) |
| POST | /auth/refresh | Rotate refresh, new access; reusing a rotated token revokes the family | cookie (not IP-limited) |
| POST | /auth/logout | Revoke refresh family | any |
| POST | /auth/password/forgot · /auth/password/reset | Reset flow | public |
| GET | /auth/me | Current user, memberships, permissions | any |
| POST | /auth/switch-organization | Change active org | any member |

### Organization & users `/organization`, `/users`, `/invitations`
- GET/PATCH `/organization` (O,A) · POST `/organization/logo`
- GET `/users` (O,A) · PATCH `/users/{id}` role/status (O,A)
- POST `/invitations` (O,A) · GET `/invitations` · DELETE `/invitations/{id}` · POST `/invitations/accept` (public w/ token)

### Subscription & credits `/subscription`, `/credits`, `/referrals`, `/onboarding`, `/support`
- GET `/subscription` · POST `/subscription/change-plan` (O)
- GET `/plans` (any)
- GET `/credits/balance` · GET `/credits/ledger`
- GET `/referrals` (code, referred orgs, credits earned)
- GET/PATCH `/onboarding`
- POST/GET `/support-requests`

### Customers `/customers` (S+ write, V read)
- CRUD `/customers`, `/customers/{id}`

### RFQs `/rfqs`
- GET `/rfqs` (filters: status, customer_id, q, from, to) · POST `/rfqs`
- GET/PATCH `/rfqs/{id}` · POST `/rfqs/{id}/status` `{to_status, comment}` (transition rules enforced)
- GET `/rfqs/{id}/history` (status + audit trail)
- GET `/rfqs/{id}/summary` (one call for the RFQ workspace: docs, analysis state, current estimate, quote)

### Documents `/rfqs/{id}/documents`, `/documents`
- POST `/rfqs/{id}/documents` multipart `{kind, file}` → 201 (validated, stored, sha256)
- GET `/rfqs/{id}/documents`
- GET `/documents/{doc_id}` metadata · GET `/documents/{doc_id}/download`: streams the decrypted bytes as an attachment
  (`nosniff`, `no-store`, sandbox CSP) and writes an audit entry. A presigned URL replaces this with S3 in Phase 14.
- Upload errors: 415 `UNSUPPORTED_FILE` (content doesn't match the type or extension, or is empty), 413
  `FILE_TOO_LARGE`, 409 `DOCUMENT_LIMIT` / `RFQ_CLOSED`, 422 `INVALID_KIND`
- GET `/documents/{doc_id}/pages/{n}/image`: PNG preview of a PDF page or image (for the review viewer); bboxes
  are normalised 0–1 so the UI highlights regions at any size
- DELETE `/documents/{doc_id}` (O,A; soft, audited)

### Analysis `/rfqs/{id}/analysis`
- POST `/rfqs/{id}/analysis` `{document_ids[], use_llm}` → 202 job (debits credits)
- GET `/jobs/{job_id}` status/progress/error
- GET `/rfqs/{id}/characteristics` (filters: provenance, review_status, type)
- POST `/rfqs/{id}/characteristics` manual add (E,S) → `user_entered`
- PATCH `/characteristics/{cid}` correct (E) → creates superseding row
- POST `/characteristics/{cid}/confirm` · `/reject` (E)
- POST `/rfqs/{id}/characteristics/approve` approve the set (E) → approval record
- GET `/rfqs/{id}/findings` · PATCH `/findings/{fid}` resolve/waive
- GET `/rfqs/{id}/findings/clarification-sheet?format=pdf|xlsx`

### Master data `/machines`, `/materials`, `/secondary-processes`, `/tools`, `/gauges`, `/cost-settings` (A write, all read)
- **Implemented (Phase 7):** `/machines`, `/materials`, `/secondary-processes`, `/tools`: GET list, POST, PUT `/{id}`, DELETE `/{id}` (soft; `masters:write`). Each item carries its `current_rate` (latest `effective_from` ≤ today).
- Rate history: `GET/POST /machines/{id}/rates`, `/materials/{id}/rates`, `/secondary-processes/{id}/rates`. Rates are effective-dated and never edited; a second rate on the same date is 409 `RATE_DATE_TAKEN`. Future dates are allowed (scheduled). Organisation defaults (`default_rejection_pct`, `default_wastage_pct`, `default_overhead_pct`, `default_margin_pct`) live in organisation settings instead of `/cost-settings`.
- **Implemented (Phases 8–10):** `/gauges` (name, gauge_type, size, in_stock; same CRUD, no rates).
- Not yet: `/cost-settings`, import/export, `/machine-types`, `/operation-types`.
- Planned:
- POST `/{resource}/import` (xlsx) → 202 job · GET `/{resource}/export`
- GET `/machine-types`, `/operation-types` (global reference lists)

### Engineering documents (implemented, Phases 8–10)
Plans, feasibility reports and quality plans are versioned: `draft → approved → superseded`. Only drafts are edited (409 `NOT_DRAFT` otherwise); `…/revise` copies an approved version into a new draft (409 `DRAFT_EXISTS` if one exists). Approval needs `engineering:approve` and supersedes the previous approved version. The engines read only engineer-confirmed drawing values; every document carries `assumptions` and `risks`. Closed RFQs → 409 `RFQ_CLOSED`. RFQ status `approved` additionally needs an approved plan and an approved, not-`not_feasible` feasibility report for that plan.
- Plans: GET `/rfqs/{id}/process-plans` · POST `…/process-plans/generate` (template by part family + operations the confirmed drawing needs; machines picked by capability and envelope; times left null) · GET/PUT `/process-plans/{pid}` (operations with machine, vendor process, setup/cycle minutes or null, tools by master id or free text; unknown or other-tenant ids → 422) · POST `/process-plans/{pid}/revise` · POST `/process-plans/{pid}/approve` `{note}` (409 `PRECONDITION` with `details.problems`: machine and times missing) · GET `/process-plans/{pid}/resources` (tool and gauge requirements with `in_stock|not_in_stock|not_in_master|missing`)
- Feasibility: POST `/rfqs/{id}/feasibility` (checks the current plan; earlier drafts superseded) · GET `/rfqs/{id}/feasibility` (`is_current` false once the plan changes) · POST `/feasibility/{rid}/approve` `{note}` (note required for `not_feasible`; 409 `STALE` if the plan, confirmed drawing values or machine capabilities changed; editing a plan supersedes its reports). Quality approval is also `STALE` if a row's drawing value was corrected or rejected
- Quality: POST `/rfqs/{id}/quality-plans/generate` · GET `/rfqs/{id}/quality-plans` · PUT `/quality-plans/{qid}` `{items}` · POST `/quality-plans/{qid}/revise` · POST `/quality-plans/{qid}/approve`
- VA/VE: POST `/rfqs/{id}/vave/generate` (rules: grinding not needed / relax ground features / cheaper material in the same category / bring an outsourced op in-house; saving = two cost-engine runs on the approved, else latest, estimate snapshot; undecided proposals are withdrawn on re-run) · GET `/rfqs/{id}/vave` · POST `/vave/{sid}/decide` `{decision: accepted|rejected, note}` (E; note required to reject)
- Not yet: PDF/XLSX exports.

Planned (original design):

### Process planning `/rfqs/{id}/process-plans`
- POST `/rfqs/{id}/process-plans/generate` → draft plan from rules
- GET `/rfqs/{id}/process-plans` · GET/PATCH `/process-plans/{pid}`
- CRUD `/process-plans/{pid}/operations` (+ tools, gauges)
- GET `/process-plans/{pid}/missing-resources`
- POST `/process-plans/{pid}/approve` (E)

### Feasibility `/rfqs/{id}/feasibility`
- POST `/rfqs/{id}/feasibility` `{process_plan_id}` → report
- GET `/rfqs/{id}/feasibility` · GET `/feasibility/{rid}` · POST `/feasibility/{rid}/approve` (E)
- GET `/feasibility/{rid}/export?format=pdf`

### Quality `/rfqs/{id}/quality-plans`
- POST `/rfqs/{id}/quality-plans/generate` · GET/PATCH · items CRUD · POST `/quality-plans/{qid}/approve` (E) · export pdf/xlsx

### Costing `/rfqs/{id}/estimates` (implemented in Phase 7, except `/benchmark`)
Request lines may reference masters (`material_id`, `machine_id`, `tool_id`, `process_id`). A blank rate takes the master's rate in force today; a typed value is an override and is recorded as such. Blank percentages take the organisation defaults. The response `inputs` holds the resolved values, `sources` (where each came from) and `rate_ids`, so a saved version never changes when rates change later. Missing values → 422 `MISSING_INPUTS` with `details.missing` (nothing becomes 0); impossible ones → 422 `INVALID_INPUTS`. Saving on a won/lost/cancelled RFQ → 409.
- POST `/rfqs/{id}/estimates/preview` (no save; returns full breakdown or list of missing inputs)
- POST `/rfqs/{id}/estimates` create version · GET `/rfqs/{id}/estimates` (history)
- GET `/estimates/{eid}` (lines + totals per quantity + input snapshot)
- GET `/estimates/compare?a=&b=` (diff of two versions)
- POST `/estimates/{eid}/approve` (E) · GET `/estimates/{eid}/benchmark` (vs benchmark ranges)

### VA/VE `/rfqs/{id}/vave`
- POST `/rfqs/{id}/vave/analyze` `{estimate_id}` → suggestions (each with a calculated alternative estimate)
- GET `/rfqs/{id}/vave` · PATCH `/vave/{sid}` accept/reject (E)

### Quotations `/quotations`, `/quotation-templates`
- POST `/rfqs/{id}/quotations` `{estimate_id, template_id, quantities, terms, valid_until}` → draft
- GET `/quotations` (filters) · GET/PATCH `/quotations/{qid}` (draft only)
- POST `/quotations/{qid}/render` → 202 job (PDF/XLSX) · GET `/quotations/{qid}/download-url?format=`
- POST `/quotations/{qid}/mark-sent` (locks) · `/revise` (new revision) · `/status` (accepted/rejected)
- CRUD `/quotation-templates` (A) · POST `/quotation-templates/{tid}/preview`

### BOM & assemblies `/assemblies`
- CRUD `/assemblies` · CRUD `/assemblies/{aid}/items` (max 50) · POST `/assemblies/{aid}/import`
- POST `/assemblies/{aid}/estimate` → total or list of missing child costs · GET `/assemblies/{aid}/estimates`

### Benchmarking `/benchmarks`
- GET `/benchmarks/machine-rates?city_id=&machine_type_id=&route=`
- GET `/benchmarks/materials?grade=&city_id=` · GET `/benchmarks/secondary-processes?…`
- GET `/cities`

### Reports & dashboard `/dashboard`, `/reports`
- GET `/dashboard` (counts by status, pending approvals, recent activity)
- GET `/reports/turnaround`, `/reports/win-loss`, `/reports/quoted-value`, `/reports/part-history?part_number=`
- `?format=csv|xlsx` export on each report

### Audit `/audit`
- GET `/audit?entity_type=&entity_id=&actor=` (O,A)

### Platform admin `/admin` (P only)
- CRUD `/admin/organizations` (suspend/activate) · POST `/admin/organizations/{id}/credits` (adjust)
- CRUD `/admin/plans` · CRUD `/admin/benchmark-datasets` + import
- CRUD `/admin/machine-types`, `/admin/operation-types`, `/admin/cities`
- GET `/admin/jobs?status=failed` · GET `/admin/usage`

### Calculations `/calculations` (implemented; stateless, persist nothing)
| Method | Path | Purpose |
|---|---|---|
| POST | /calculations/assembly-cost | BOM roll-up, ≤ 50 lines. 422 `MISSING_CHILD_COSTS` names parts without a cost |
| POST | /calculations/quotation-totals | Line totals, subtotal, GST and grand total (half-up to paise) |

Piece cost moved to `/rfqs/{id}/estimates/preview` in Phase 7. Amounts are returned as decimal **strings**. Phase 4 puts these behind authentication.

### System
- GET `/health` (liveness) · GET `/health/ready` (DB, Redis, storage checks)
