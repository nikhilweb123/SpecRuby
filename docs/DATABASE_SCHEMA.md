# SpecRuby – Database Schema

Status: Approved. PostgreSQL 16, SQLAlchemy 2.0, Alembic. **Implemented so far (0001–0004):** analysis_jobs, extracted_text_spans, part_characteristics, analysis_findings, documents, organizations, users, memberships, invitations, refresh_tokens, password_reset_tokens, plans, subscriptions, credit_ledger, customers, rfqs, rfq_status_history, audit_log.

## Conventions

- Primary keys: `id UUID` (generated server-side, `gen_random_uuid()`).
- Every table: `created_at`, `updated_at` (`timestamptz`); user-changed tables also `created_by`, `updated_by`.
- Tenant tables: `organization_id UUID NOT NULL` FK + index; marked **[T]** below.
- Money: `NUMERIC(14,4)`; quantities/dimensions: `NUMERIC(14,6)`; percentages: `NUMERIC(7,4)`.
- Enums stored as `VARCHAR` + CHECK constraint (easier to migrate than PG enums).
- Soft delete (`deleted_at`) only on master data; transactional records are never deleted, only cancelled.
- Versioned business records use `version INT` + `is_current BOOL` with a partial unique index.

---

## 1. Identity, organizations, subscriptions

**organizations** — id, name, legal_name, tax_id, address (jsonb), currency (CHAR(3)), timezone, logo_object_key, city_id → cities, plan_id → plans, status (`active|suspended`), referral_code (unique), referred_by_org_id, llm_enabled (bool, default false), file_retention_days

**users** — id, email (unique, citext), password_hash, full_name, is_active, is_platform_admin, last_login_at, failed_login_count, locked_until

**memberships** [T] — id, organization_id, user_id, role (`org_owner|org_admin|engineer|estimator|viewer`), status (`invited|active|disabled`) · unique(organization_id, user_id)

**invitations** [T] — id, organization_id, email, role, token_hash, expires_at, accepted_at

**refresh_tokens** — id, user_id, token_hash, family_id, expires_at, revoked_at, user_agent, ip

**password_reset_tokens** — id, user_id, token_hash, expires_at, used_at

**plans** — id, code (unique), name, monthly_credits, max_users, max_rfqs_per_month, max_storage_mb, price (NUMERIC), is_active

**subscriptions** [T] — id, organization_id, plan_id, status (`trial|active|past_due|cancelled`), period_start, period_end

**credit_ledger** [T] — id, organization_id, delta (INT, ±), reason (`plan_grant|purchase|referral|admin_adjust|analysis|refund`), reference_type, reference_id, created_by · balance = SUM(delta); index(organization_id, created_at)

**referrals** — id, referrer_org_id, referred_org_id (unique), credits_granted, granted_at

**onboarding_progress** [T] — organization_id (PK), steps (jsonb)

**support_requests** [T] — id, organization_id, user_id, subject, body, status

## 2. Master data (machines, materials, processes, tools, gauges)

**cities** — id, name, state, country *(global, platform-admin maintained)*

**machine_types** — id, code, name, category (`turning|milling|grinding|drilling|press|…`) *(global)*

**operation_types** — id, code, name (e.g. `turning_od`, `boring`, `drilling`, `tapping`, `face_milling`) *(global)*

**machines** [T] — id, organization_id, machine_type_id, name, make, model, max_diameter_mm, max_length_mm, travel_x_mm, travel_y_mm, travel_z_mm, spindle_power_kw, max_rpm, tonnage, achievable_tolerance_mm, achievable_ra_um, is_available, notes

**machine_operations** [T] — machine_id, operation_type_id (PK pair)

**machine_rates** [T] — id, organization_id, machine_id, hourly_rate, labour_rate_per_hour, effective_from, effective_to · exclusion constraint: no overlapping periods per machine

**materials** [T] — id, organization_id, grade, standard, category (`steel|stainless|aluminium|brass|cast_iron|plastic|…`), density_kg_m3, machinability_index, notes

**material_rates** [T] — id, organization_id, material_id, form (`bar|plate|tube|forging|casting|sheet`), rate_per_kg, scrap_rate_per_kg, effective_from, effective_to

**secondary_processes** [T] — id, organization_id, name, category (`heat_treatment|plating|painting|grinding|…`), rate_basis (`per_kg|per_piece|per_dm2|per_batch`), vendor

**process_rates** [T] — id, organization_id, secondary_process_id, rate, min_charge, effective_from, effective_to

**cutting_tools** [T] — id, organization_id, tool_type, size_desc, grade, unit_cost, tool_life_minutes, in_stock_qty

**gauges** [T] — id, organization_id, gauge_type (`plug|ring|snap|thread_plug|thread_ring|height|cmm`), size_desc, tolerance_class, unit_cost, in_stock_qty

**cost_settings** [T] — id, organization_id, overhead_pct, margin_pct, rejection_pct, packaging_pct, freight_pct, effective_from, effective_to *(org defaults; overridable per estimate)*

## 3. Customers and RFQs

**customers** [T] — id, organization_id, name, code, gstin, address (jsonb), contacts (jsonb), is_premium, quotation_template_id, payment_terms

**rfqs** [T] — id, organization_id, rfq_number (unique per org), customer_id, part_name, part_number, part_revision, part_family (`shaft|flange|housing|bracket|bush|other`), status, due_date, notes, assigned_to · index(organization_id, status)

**rfq_quantities**: *implemented as* `rfqs.quantities INT[]` (sorted, unique, 1–10 values). A separate table is deferred until per-quantity data (annual volume, price breaks) is needed.

**rfq_status_history** [T] — id, rfq_id, from_status, to_status, changed_by, comment

## 4. Documents and analysis

**documents** [T] — id, organization_id, rfq_id, kind (`drawing_pdf|drawing_image|step_model|dxf|customer_standard|supporting`), original_filename, content_type, detected_type, size_bytes, sha256, object_key (server-generated `org/{org}/rfq/{rfq}/{id}`, unique), revision, supersedes_id, uploaded_by, deleted_at, deleted_by · *implemented in 0003*

**analysis_jobs** [T] — id, organization_id, rfq_id, document_id, job_type (`drawing_analysis|step_analysis|quote_pdf|import`), status (`queued|running|succeeded|failed`), progress_pct, error_code, error_message, credits_reserved, started_at, finished_at, celery_task_id

**extracted_text_spans** [T] — id, document_id, page, bbox (jsonb [x0,y0,x1,y1]), text, method (`pdf_text|ocr|dxf`), confidence

**part_characteristics** [T] — id, organization_id, rfq_id, characteristic_type (`linear_dim|diameter|radius|angle|thread|tolerance|surface_finish|gdt|material|heat_treatment|hardness|coating|envelope|volume|mass|note|general_tolerance`), label, nominal_value, unit, upper_tol, lower_tol, fit_code, text_value, is_critical, provenance (`extracted|inferred|calculated|user_entered|user_confirmed`), method (`pdf_text|ocr|step|dxf|llm|rule|manual`), source_document_id, source_span_ids (uuid[]), page, bbox, raw_text, confidence, review_status (`pending|confirmed|corrected|rejected`), reviewed_by, reviewed_at, supersedes_id

**analysis_findings** [T] — id, rfq_id, job_id, finding_type (`missing|conflict|unclear|info`), severity (`critical|major|minor`), field, message, suggested_clarification, evidence (jsonb: span ids/doc refs), status (`open|resolved|waived`), resolved_by, resolution_note

## 5. Engineering outputs

> **As built (migration 0006, Phases 8–10).** `gauges` [T] (name, gauge_type, size, in_stock, soft delete). `process_plans`, `feasibility_reports`, `quality_plans` [T] share: rfq_id, version (unique per RFQ), status `draft|approved|superseded`, assumptions and risks (jsonb), created_by, approved_by, approved_at, approval_note. Plan operations, report items/requirements/machine capabilities/characteristic ids, and quality rows are jsonb on their document (a version is a self-contained snapshot) rather than child tables. Reports keep plan_id and plan_version. `vave_proposals` [T]: rfq_id, estimate_id/version, rule, title, rationale, change, assumptions, risks, savings (jsonb), quantified, status `proposed|accepted|rejected|withdrawn`, decided_by/at, decision_note.

**process_plans** [T] — id, rfq_id, version, is_current, status (`draft|approved`), approved_by, approved_at, notes

**process_operations** [T] — id, process_plan_id, sequence, operation_type_id, machine_id (nullable), description, setup_time_min, cycle_time_min, cycle_time_provenance, is_outsourced, secondary_process_id

**operation_tools** [T] — id, process_operation_id, cutting_tool_id (nullable), tool_description, usage_minutes, in_inventory

**operation_gauges** [T] — id, process_operation_id, gauge_id (nullable), gauge_description, characteristic_id, in_inventory

**feasibility_reports** [T] — id, rfq_id, process_plan_id, version, verdict (`feasible|feasible_with_outsourcing|not_feasible`), status (`draft|approved`), approved_by, approved_at

**feasibility_items** [T] — id, report_id, process_operation_id, characteristic_id, result (`ok|no_machine|tolerance|envelope|finish`), candidate_machine_ids (uuid[]), reason, recommendation (`outsource|invest|change_design`)

**quality_plans** [T] — id, rfq_id, version, is_current, status, approved_by

**quality_plan_items** [T] — id, quality_plan_id, characteristic_id, specification, method, gauge_id, sample_size, frequency, stage (`incoming|in_process|final`), is_critical

**vave_suggestions** [T] — id, rfq_id, base_estimate_id, suggestion_type (`tolerance_relax|material_change|route_change|process_change`), description, rationale, alternative_estimate_id, estimated_saving, saving_pct, risk_level (`low|medium|high`), risks, status (`proposed|accepted|rejected`), decided_by

## 6. Costing

> **As built (migration 0005, Phase 7).** `machines`, `machine_rates` (hourly_rate, labour_rate_per_hour, effective_from; unique per machine and date, no effective_to: the latest date ≤ today wins), `materials`, `material_rates` (rate_per_kg, scrap_rate_per_kg), `secondary_processes` (rate_basis `per_piece|per_kg|per_batch`), `process_rates` (rate, minimum_charge), `cutting_tools` (unit_cost, parts_per_tool). Machine operations are a string array on `machines` for now. Masters are soft-deleted. `cost_estimates`: id, organization_id, rfq_id, version (unique per RFQ), status `draft|approved|superseded`, quantities, inputs (jsonb: resolved inputs, sources, rate ids, rates_as_of), result (jsonb: lines and totals per quantity), engine_version, notes, created_by, approved_by, approved_at. Lines and totals are stored in `result` rather than in separate tables; approving a version supersedes the previous approved one. Organisation-level percentages live in organisation settings. Gauges and cost_settings are not built yet.

**cost_estimates** [T] — id, rfq_id, process_plan_id, version, is_current, status (`draft|approved|superseded`), currency, input_snapshot (jsonb — full resolved CostInput incl. rate version ids), engine_version, approved_by, approved_at

**cost_estimate_lines** [T] — id, estimate_id, quantity (batch), category (`material|machining|setup|labour|tooling|secondary|packaging|freight|rejection|overhead|margin`), description, basis (jsonb: formula inputs), amount_per_piece, amount_total, sequence

**cost_estimate_totals** [T] — estimate_id, quantity, cost_per_piece, price_per_piece, total_price *(one row per batch qty)*

## 7. Quotations

**quotation_templates** [T] — id, organization_id, customer_id (nullable → org default), name, format (`pdf|xlsx`), template_body / object_key, field_map (jsonb), version, is_active

**quotations** [T] — id, organization_id, rfq_id, customer_id, quote_number, revision, status (`draft|sent|accepted|rejected|expired`), template_id, valid_until, currency, terms, tax_pct, subtotal, tax_amount, grand_total, pdf_object_key, xlsx_object_key, sent_at, locked (bool — true after sent) · unique(organization_id, quote_number, revision)

**quotation_lines** [T] — id, quotation_id, estimate_id, description, quantity, unit_price, line_total, sequence

## 8. BOM and assemblies

**assemblies** [T] — id, organization_id, rfq_id (nullable), name, assembly_number, revision, notes

**bom_items** [T] — id, assembly_id, parent_item_id (nullable, for sub-assemblies), sequence, part_name, part_number, quantity, cost_source (`known_cost|rfq_estimate`), known_unit_cost, linked_rfq_id, linked_estimate_id · CHECK ≤ 50 items per assembly enforced in service

**assembly_estimates** [T] — id, assembly_id, version, assembly_ops_cost, overhead_pct, margin_pct, total_cost, input_snapshot, status

## 9. Benchmarking (global, platform-admin maintained)

**benchmark_datasets** — id, name, source, collected_on, is_demo (bool), version, is_active

**machine_rate_benchmarks** — id, dataset_id, city_id, machine_type_id, route (`oem|series|prototype`), rate_min, rate_typical, rate_max, unit

**material_price_benchmarks** — id, dataset_id, city_id (nullable), material_grade, form, price_min, price_typical, price_max

**secondary_process_benchmarks** — id, dataset_id, city_id, process_name, rate_basis, rate_min, rate_typical, rate_max

## 10. Audit

**audit_log** — id (bigserial), organization_id (nullable for platform actions), actor_user_id, action (`create|update|delete|approve|login|export|…`), entity_type, entity_id, before (jsonb), after (jsonb), ip, request_id, created_at · append-only (no UPDATE/DELETE grant for app role); index(organization_id, entity_type, entity_id)

**approvals** [T] — id, entity_type (`characteristic_set|feasibility|process_plan|estimate|quotation|vave`), entity_id, decision (`approved|rejected`), comment, decided_by, decided_at

---

## Key relationships

```
organizations 1─* memberships *─1 users
organizations 1─* rfqs 1─* documents 1─* extracted_text_spans
rfqs 1─* part_characteristics *─1 documents
rfqs 1─* process_plans 1─* process_operations ─* operation_tools / operation_gauges
rfqs 1─* cost_estimates 1─* cost_estimate_lines
rfqs 1─* quotations 1─* quotation_lines *─1 cost_estimates
assemblies 1─* bom_items ─? rfqs/cost_estimates
machines 1─* machine_rates ; materials 1─* material_rates  (effective-dated)
```
