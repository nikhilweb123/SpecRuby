/** Domain types for the UI. They mirror docs/DATABASE_SCHEMA.md so the demo store can be swapped for the real API. */

export type Role = "platform_admin" | "org_owner" | "org_admin" | "engineer" | "estimator" | "viewer";
export type UserStatus = "active" | "invited" | "disabled";

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  status: UserStatus;
  password: string; // demo only: real auth (Phase 4) stores argon2 hashes server-side
  last_login_at: string | null;
}

export interface Organization {
  id: string;
  name: string;
  legal_name: string;
  gstin: string;
  address: string;
  city: string;
  currency: "INR";
  gst_pct: string;
  plan_code: string;
  quote_terms: string;
  quote_validity_days: number;
  /** Org cost settings: defaults offered on new estimates, editable per estimate. */
  default_overhead_pct: string;
  default_margin_pct: string;
}

export interface Plan {
  code: string;
  name: string;
  monthly_credits: number;
  max_users: number;
  price_per_month: string;
}

export interface CreditEntry {
  id: string;
  delta: number;
  reason: "plan_grant" | "purchase" | "referral" | "admin_adjust" | "analysis" | "refund";
  note: string;
  created_at: string;
}

export interface Customer {
  id: string;
  name: string;
  code: string;
  city: string;
  is_premium: boolean;
  contact_name: string;
  contact_email: string;
}

export type RfqStatus =
  | "draft"
  | "in_analysis"
  | "in_review"
  | "costed"
  | "approved"
  | "quoted"
  | "won"
  | "lost"
  | "cancelled";

export const RFQ_STATUSES: RfqStatus[] = [
  "draft",
  "in_analysis",
  "in_review",
  "costed",
  "approved",
  "quoted",
  "won",
  "lost",
  "cancelled",
];

export type PartFamily = "shaft" | "flange" | "housing" | "bracket" | "bush" | "other";

export interface Rfq {
  id: string;
  rfq_number: string;
  customer_id: string;
  part_name: string;
  part_number: string;
  part_revision: string;
  part_family: PartFamily;
  quantities: number[];
  due_date: string;
  status: RfqStatus;
  notes: string;
  assigned_to: string | null;
  created_at: string;
  updated_at: string;
}

export type DocumentKind = "drawing_pdf" | "drawing_image" | "step_model" | "dxf" | "customer_standard" | "supporting";

export interface RfqDocument {
  id: string;
  rfq_id: string;
  kind: DocumentKind;
  filename: string;
  content_type: string;
  size_bytes: number;
  revision: number;
  uploaded_by: string;
  uploaded_at: string;
}

export type Provenance = "extracted" | "inferred" | "calculated" | "user_entered" | "user_confirmed";
export type ReviewStatus = "pending" | "confirmed" | "corrected" | "rejected";

export interface Characteristic {
  id: string;
  rfq_id: string;
  characteristic_type: string;
  label: string;
  nominal_value: string | null;
  unit: string | null;
  upper_tol: string | null;
  lower_tol: string | null;
  fit_code: string | null;
  text_value: string | null;
  is_critical: boolean;
  provenance: Provenance;
  method: "pdf_text" | "ocr" | "step" | "dxf" | "llm" | "rule" | "manual";
  source_document_id: string | null;
  page: number | null;
  raw_text: string | null;
  confidence: number;
  review_status: ReviewStatus;
  reviewed_by: string | null;
  supersedes_id: string | null;
}

export interface Finding {
  id: string;
  rfq_id: string;
  finding_type: "missing" | "conflict" | "unclear" | "info";
  severity: "critical" | "major" | "minor";
  field: string;
  message: string;
  suggested_clarification: string;
  status: "open" | "resolved" | "waived";
  resolution_note: string | null;
}

export interface AnalysisRun {
  rfq_id: string;
  status: "succeeded" | "failed";
  finished_at: string;
  methods: string[];
  credits_used: number;
}

export interface Machine {
  id: string;
  name: string;
  machine_type: string;
  make: string;
  model: string;
  max_diameter_mm: number | null;
  max_length_mm: number | null;
  travel_x_mm: number | null;
  travel_y_mm: number | null;
  travel_z_mm: number | null;
  achievable_tolerance_mm: string;
  achievable_ra_um: string;
  operations: string[];
  hourly_rate: string;
  is_available: boolean;
}

export interface Material {
  id: string;
  grade: string;
  standard: string;
  category: string;
  density_kg_m3: number;
  form: "bar" | "plate" | "tube" | "forging" | "casting" | "sheet";
  rate_per_kg: string;
  scrap_rate_per_kg: string;
  effective_from: string;
}

export interface Operation {
  id: string;
  sequence: number;
  operation_type: string;
  description: string;
  machine_id: string | null;
  setup_time_min: number;
  cycle_time_min: number;
  tools: string[];
  gauges: string[];
  is_outsourced: boolean;
}

export interface ProcessPlan {
  rfq_id: string;
  version: number;
  status: "draft" | "approved";
  approved_by: string | null;
  approved_at: string | null;
  operations: Operation[];
}

export interface QualityItem {
  id: string;
  rfq_id: string;
  characteristic: string;
  specification: string;
  method: string;
  gauge: string;
  sample_size: string;
  frequency: string;
  stage: "incoming" | "in_process" | "final";
  is_critical: boolean;
}

export interface FeasibilityItem {
  operation: string;
  result: "ok" | "no_machine" | "tolerance" | "envelope" | "finish" | "outsourced";
  machines: string[];
  reason: string;
  recommendation: "none" | "outsource" | "invest" | "change_design";
}

export interface FeasibilityReport {
  rfq_id: string;
  version: number;
  verdict: "feasible" | "feasible_with_outsourcing" | "not_feasible";
  items: FeasibilityItem[];
  status: "draft" | "approved";
  approved_by: string | null;
  created_at: string;
}

export interface CostLine {
  category: string;
  description: string;
  amount: string;
}

export interface PieceCostResult {
  lines: CostLine[];
  cost_per_piece: string;
  price_per_piece: string;
  batch_quantity: number;
  batch_price: string;
  engine_version: string;
}

export interface CostInputs {
  material_rate_per_kg: string;
  gross_weight_kg: string;
  machine_rate_per_hour: string;
  cycle_time_hours: string;
  setup_time_hours: string;
  batch_quantity: number;
  secondary_cost_per_piece: string;
  overhead_pct: string;
  margin_pct: string;
}

export type CostInputSources = Partial<Record<keyof CostInputs, string>>;

export interface Estimate {
  id: string;
  rfq_id: string;
  version: number;
  status: "draft" | "approved" | "superseded";
  inputs: CostInputs;
  input_sources: CostInputSources;
  result: PieceCostResult;
  created_by: string;
  created_at: string;
  approved_by: string | null;
}

export interface QuoteLine {
  description: string;
  quantity: number;
  unit_price: string;
  line_total: string;
}

export interface Quotation {
  id: string;
  quote_number: string;
  revision: number;
  rfq_id: string;
  customer_id: string;
  estimate_id: string;
  status: "draft" | "sent" | "accepted" | "rejected" | "expired";
  valid_until: string;
  terms: string;
  tax_pct: string;
  lines: QuoteLine[];
  subtotal: string;
  tax_amount: string;
  grand_total: string;
  created_at: string;
  sent_at: string | null;
}

export interface AuditEntry {
  id: string;
  at: string;
  actor: string;
  action: string;
  entity: string;
  entity_label: string;
  detail: string;
}

export interface DemoDb {
  version: number;
  organization: Organization;
  plans: Plan[];
  users: User[];
  credits: CreditEntry[];
  customers: Customer[];
  rfqs: Rfq[];
  documents: RfqDocument[];
  characteristics: Characteristic[];
  findings: Finding[];
  analysisRuns: AnalysisRun[];
  machines: Machine[];
  materials: Material[];
  processPlans: ProcessPlan[];
  qualityItems: QualityItem[];
  feasibility: FeasibilityReport[];
  estimates: Estimate[];
  quotations: Quotation[];
  audit: AuditEntry[];
  /** Cutting tools and gauges the shop already owns; anything else in a plan is a missing resource. */
  inventory: string[];
  sequences: { rfq: number; quote: number };
}
