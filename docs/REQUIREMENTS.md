# SpecRuby – Requirements

Status: **Draft for approval** · Source: `SpecRuby_Project_Analysis.pdf` (8 pages) + master development instructions.

Each requirement has an ID that is referenced by the other docs and by tests. Tags:
`[PDF]` stated in the project analysis PDF · `[MDI]` added by the master development instructions ·
`[DERIVED]` needed to make a stated requirement work · `[FUTURE]` listed by the PDF as a future enhancement.

---

## 1. Purpose and users

Convert engineering drawings into manufacturing cost estimates, feasibility reports, process plans and
customer quotations for SME manufacturers. `[PDF §A, §L]`

| Role (system) | Real-world user | Can do |
|---|---|---|
| `platform_admin` | SpecRuby operator | Manage organizations, plans, credits, benchmark data, global master data |
| `org_owner` | Company owner | Everything in the org, billing/subscription, user management |
| `org_admin` | Admin / manager | Users, machines, materials, rates, quotation templates |
| `engineer` | Manufacturing engineer | Review/correct extracted data, **approve** critical manufacturing decisions |
| `estimator` | Cost estimator | Create RFQs, run analysis, costing, draft quotations |
| `viewer` | Procurement / purchasing | Read-only access to RFQs, reports and quotations |

`[PDF §L main users]`, role split `[MDI §5, §6]`.

---

## 2. Functional requirements

### FR-01 Authentication and user management `[PDF §9][MDI]`
- FR-01.1 Register an organization with an owner account; email + password login.
- FR-01.2 JWT access token + rotating refresh token; logout revokes refresh token.
- FR-01.3 Password reset via emailed one-time token. `[DERIVED]`
- FR-01.4 Org owner/admin invites users and assigns roles; users can be deactivated.
- FR-01.5 Login rate limiting and lockout after repeated failures. `[MDI §6]`

### FR-02 Organization and subscription management `[PDF §9]`
- FR-02.1 Organization profile (legal name, address, tax ID, logo, currency) used on quotations.
- FR-02.2 Subscription plans with limits (users, RFQs/month, storage) and a credit allowance.
- FR-02.3 Credit ledger: every credit-consuming action (e.g. drawing analysis) is debited with a reason; balance is derived from the ledger, never edited directly.
- FR-02.4 Account upgrade/downgrade between plans.
- FR-02.5 Referral credits: a referred organization's activation grants credits to the referrer.
- FR-02.6 Onboarding checklist (profile → machines → materials → rates → first RFQ) and a support request form.

### FR-03 RFQ management `[PDF §A, §F][MDI]`
- FR-03.1 Create/edit RFQs: customer, part name/number, revision, quantities (multiple batch quantities), due date, notes.
- FR-03.2 Status workflow: `draft → in_analysis → in_review → costed → approved → quoted → won | lost | cancelled`.
- FR-03.3 List with search, filters (status, customer, date) and pagination.
- FR-03.4 Customer master (name, contacts, quotation preferences, premium flag).
- FR-03.5 Every status change and edit is written to the audit log.

### FR-04 Drawing and document upload `[PDF §1]`
- FR-04.1 Upload PDF drawings, 2D drawing images (PNG/JPG/TIFF) and 3D STEP (`.step/.stp`) models.
- FR-04.2 Upload supporting documents (customer standards, specs; PDF/DOCX/XLSX/images) — at least **6 per RFQ** as described in the demo.
- FR-04.3 Validate type by content (magic bytes), not only extension/MIME; enforce size limit.
- FR-04.4 Files stored privately per organization; downloads only through authorized, short-lived links.
- FR-04.5 Document revisions: re-uploading a drawing creates a new revision, old ones are retained.

### FR-05 AI drawing analysis and dimension extraction `[PDF §2][MDI §5]`
- FR-05.1 Extract text from vector PDFs with page coordinates; OCR for raster drawings/scans.
- FR-05.2 Parse dimensions (linear, diameter, radius, angle, thread), tolerances (±, limit, ISO fits such as H7), surface finish (Ra), GD&T callouts, material, heat treatment, title-block fields.
- FR-05.3 STEP: compute bounding box, volume, surface area, and detect basic features (holes, cylindrical/planar faces).
- FR-05.4 Each extracted value stores: source document + page + bounding box (or STEP entity), raw text, confidence 0–1, method.
- FR-05.5 Runs as a background job with progress status; failures are reported, not hidden.
- FR-05.6 LLM may be used only to structure/explain extracted text and suggest clarifications; its outputs must cite source spans and are tagged `inferred`.

### FR-06 Missing / conflicting specification identification `[PDF §2]`
- FR-06.1 Rule checklist: material, quantity, general tolerance, surface finish, heat treatment, critical dims toleranced, units, drawing revision, title block.
- FR-06.2 Flag conflicts (e.g. material in title block ≠ material in notes; drawing vs supporting standard).
- FR-06.3 For each gap, suggest how to close it (clarification question for the customer).
- FR-06.4 Export a clarification list to send to the customer.

### FR-07 Engineering review of extracted data `[MDI §4, §5]`
- FR-07.1 Side-by-side view: drawing with highlighted source regions + extracted value table.
- FR-07.2 Engineer can confirm, correct, reject or add values; originals are kept.
- FR-07.3 Value provenance is always one of: `extracted`, `inferred`, `calculated`, `user_entered`, `user_confirmed`.
- FR-07.4 Costing can only use confirmed or user-entered values for critical fields.

### FR-08 Machine and material management `[PDF §3, §4, §7]`
- FR-08.1 Machine master: type, make/model, capacity envelope (max dia/length/travel X/Y/Z, spindle power, tonnage), achievable tolerance, achievable Ra, supported operations, hourly rate, availability flag.
- FR-08.2 Material master: grade, standard (IS/EN/AISI), density, form (bar/plate/forging/casting), buying rate per kg, scrap resale rate.
- FR-08.3 Secondary process master (heat treatment, plating, painting, grinding…) with rate basis (per kg/per piece/per area).
- FR-08.4 Rates are versioned with effective dates; changing a rate never alters existing estimates. `[MDI §4]`
- FR-08.5 Bulk import/export via Excel.

### FR-09 Manufacturing cost estimation `[PDF §3][MDI §5]`
- FR-09.1 Deterministic Python engine (Decimal arithmetic) — no LLM involvement in numbers.
- FR-09.2 Cost elements: raw material (gross weight from stock size × density × rate, less scrap credit), machining per operation (cycle time × machine rate), setup amortised over batch, labour, tooling (tool cost ÷ tool life × usage), secondary processes, packaging/freight, rejection allowance, overhead %, margin %.
- FR-09.3 Cost per batch quantity (price breaks).
- FR-09.4 Every estimate snapshots its inputs and rate versions so it is reproducible.
- FR-09.5 Estimates are versioned; history is retained and comparable. `[MDI §4]`
- FR-09.6 Every input shows its provenance; missing inputs block calculation with a clear message (no silent zeroes).

### FR-10 Manufacturing feasibility `[PDF §4]`
- FR-10.1 Compare part envelope, tolerances, finish and required operations against each machine's capabilities.
- FR-10.2 Report per operation: feasible machines, infeasible reasons.
- FR-10.3 Suggest outsourcing or investment (machine type needed) for unsupported operations.
- FR-10.4 Feasibility verdict requires engineer approval. `[MDI §5]`

### FR-11 Process planning `[PDF §5]`
- FR-11.1 Recommend operation sequence (rule-based templates by part family + features), editable by engineer.
- FR-11.2 Each operation: machine, setup time, cycle time, tools, gauges, inspection.
- FR-11.3 Highlight missing resources (machine, tool, gauge not in inventory).
- FR-11.4 Process plan feeds cycle times into costing.

### FR-12 Cutting tools and gauge requirements `[PDF §5]`
- FR-12.1 Tool master (type, size, grade, cost, life) and gauge master (type, size, tolerance class, cost).
- FR-12.2 Derive tool list from operations/features and gauge list from toleranced dimensions (e.g. H7 bore → plug gauge).
- FR-12.3 Flag items not in inventory with estimated procurement cost.

### FR-13 Quality plan generation `[PDF §5]`
- FR-13.1 Generate inspection plan rows: characteristic, specification, tolerance, method/gauge, sample size, frequency, stage.
- FR-13.2 Critical characteristics flagged from drawing symbols/notes.
- FR-13.3 Export as PDF/Excel.

### FR-14 VA/VE analysis `[PDF §6]`
- FR-14.1 Identify tolerances tighter than required by machine capability or function rules.
- FR-14.2 Suggest alternative material grades from the material master.
- FR-14.3 Suggest alternative routes (e.g. forging vs bar stock) and compute the cost delta with the costing engine.
- FR-14.4 Each suggestion: description, estimated saving (calculated), implementation risk, approval status.

### FR-15 Quotation generation `[PDF §7]`
- FR-15.1 Generate quotation from an approved estimate: line items, quantities/price breaks, taxes, terms, validity.
- FR-15.2 Company default template + customer-specific templates (premium customers).
- FR-15.3 Output PDF and Excel.
- FR-15.4 Quotation versions (revisions R0, R1…) with history; sent quotations are immutable.

### FR-16 BOM and assembly costing `[PDF §8]`
- FR-16.1 Create BOM with up to **50 child parts**, quantities and optional nesting.
- FR-16.2 Child part cost either entered manually (known cost) or linked to an RFQ estimate (costed from drawing).
- FR-16.3 Assembly cost = Σ child costs × qty + assembly operations + overhead/margin.
- FR-16.4 Missing child costs block the total and are listed (no silent zero).
- FR-16.5 BOM import from Excel.

### FR-17 City-wise and machine-wise benchmarking `[PDF §10]`
- FR-17.1 Benchmark rates by city × machine type × route (OEM / series production / prototype).
- FR-17.2 Benchmarks for raw materials and secondary operations.
- FR-17.3 Compare an estimate against benchmark ranges.
- FR-17.4 Benchmark data maintained by platform admin; versioned with source and date.
- Target coverage from demo: 15 cities, 78 machine types, 40 raw materials, 37 secondary operations — **real data not provided; see §5**.

### FR-18 Admin dashboard `[MDI]`
- FR-18.1 Platform admin: organizations, plans, credit adjustments, usage, job failures.
- FR-18.2 Org dashboard: open RFQs by status, pending reviews/approvals, quotes sent, win rate.

### FR-19 Reports and analytics `[MDI][PDF §J FUTURE partial]`
- FR-19.1 RFQ turnaround time, quote win/loss, value quoted per period/customer.
- FR-19.2 Historical quotation analysis for a part number. `[FUTURE in PDF, included by MDI §4]`
- FR-19.3 CSV/Excel export.

### FR-20 Audit and history `[MDI §6]`
- FR-20.1 Append-only audit log: who, what, when, before/after, for all create/update/approve actions.
- FR-20.2 Approval records for critical decisions (extracted data, feasibility, process plan, estimate, quotation).

---

## 3. Non-functional requirements `[PDF §E][MDI §6]`

| ID | Area | Requirement (measurable target proposed) |
|---|---|---|
| NFR-01 | Performance | API p95 < 500 ms for CRUD; analysis of a 1-page vector PDF < 60 s in background |
| NFR-02 | Accuracy | All extracted values carry confidence + source; nothing used in costing unconfirmed |
| NFR-03 | Security | OWASP ASVS L2 baseline; argon2 passwords; JWT; rate limiting; secrets from env only |
| NFR-04 | Privacy | Org-level isolation on every query; private object storage; encryption at rest for files |
| NFR-05 | Reliability | Background jobs retried with idempotency; failures visible in UI |
| NFR-06 | Scalability | Stateless API, horizontally scalable workers |
| NFR-07 | Usability | Responsive (desktop/tablet/mobile); consistent design system |
| NFR-08 | Maintainability | Modular domains, typed code, migrations, ≥ 80 % backend coverage on calc/feasibility engines |
| NFR-09 | Compatibility | PDF, PNG/JPG/TIFF, STEP AP203/AP214; DOCX/XLSX for supporting docs |
| NFR-10 | Auditability | Full version history for estimates, quotations, rates |

---

## 4. Out of scope (PDF §J future enhancements)

Mobile app, ERP integration, machine availability integration, automated customer communication,
multi-language, actual-vs-estimated cost comparison, quarterly cost amendment impact analysis.
The architecture keeps these possible (versioned rates make cost-amendment analysis straightforward later).

---

## 5. Missing requirements and open questions (need your decision)

| # | Question | Proposed default if you don't specify |
|---|---|---|
| Q1 | Currency, tax (GST?) and units | INR, GST configurable per org, metric units |
| Q2 | Benchmark data (15 cities / 78 machines / 40 materials / 37 ops) — is there a real dataset? | Ship clearly labelled **demo** data; admin import via Excel |
| Q3 | LLM provider and whether customer drawings may be sent to an external LLM API | Provider adapter; LLM **off by default** per org; Anthropic Claude as first adapter |
| Q4 | "Not storing drawings on servers" (demo claim) — required? | Store encrypted, with per-org retention policy and delete-on-request |
| Q5 | 2D formats: are DXF/DWG required? | DXF supported (open format); DWG out of scope (proprietary) |
| Q6 | Customer-specific quotation format: what does a customer supply? | Org uploads a template (HTML/Excel) with placeholders mapped to quote fields |
| Q7 | Payment gateway for subscriptions | Manual credit/plan assignment by platform admin; gateway (Razorpay/Stripe) later |
| Q8 | Referral credit rules and credit cost per action | Configurable in admin; demo values |
| Q9 | Max file size and max documents per RFQ | 50 MB per file; 1 drawing set + up to 10 supporting docs |
| Q10 | Email provider (invites, password reset) | SMTP via env; console backend in dev |
| Q11 | Hosting target | Docker Compose on a single VM; cloud-agnostic |
| Q12 | Drawing standards to parse | ISO 129/1101 and ASME Y14.5 notation for common symbols |

---

## 6. Honest feasibility notes

- **Vector PDFs** (exported from CAD) contain real text with coordinates → dimension extraction is reliable.
- **Scanned / raster drawings** need OCR; accuracy on dimension callouts, GD&T frames and rotated text is limited. These will commonly produce low-confidence values that require review — this is expected and is why FR-07 exists.
- **Automatic feature recognition** from 2D drawings (counting holes, pockets) is research-grade; v1 uses text extraction + engineer input. STEP gives reliable geometry (volume, bounding box, cylindrical faces).
- No feature will be presented as AI-driven if it is rule-based; the UI shows the method used.
