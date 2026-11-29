/** Typed client for the persistent backend modules (docs/API_STRUCTURE.md). */
import type { Characteristic, Customer, DocumentKind, Finding, PartFamily, Rfq, RfqStatus } from "../demo/types";
import { api, apiBlob, apiFetch, setAccessToken } from "./api";

export type OrgRole = "org_owner" | "org_admin" | "engineer" | "estimator" | "viewer";

export interface OrganizationSettings {
  gst_pct: string | null;
  quote_validity_days: number | null;
  quote_terms: string;
  default_overhead_pct: string | null;
  default_margin_pct: string | null;
  default_rejection_pct?: string | null;
  default_wastage_pct?: string | null;
}

export interface Organization {
  id: string;
  name: string;
  legal_name: string;
  gstin: string;
  address: string;
  city: string;
  currency: string;
  status: string;
  referral_code: string;
  settings: OrganizationSettings;
}

export interface Me {
  user: { id: string; email: string; full_name: string; is_platform_admin: boolean };
  organization: Organization | null;
  role: OrgRole | null;
  permissions: string[];
  memberships: { organization_id: string; organization_name: string; role: OrgRole }[];
}

export interface Member {
  user_id: string;
  email: string;
  full_name: string;
  role: OrgRole;
  status: "active" | "disabled";
  last_login_at: string | null;
}

export interface Invitation {
  id: string;
  email: string;
  full_name: string;
  role: OrgRole;
  expires_at: string;
  created_at: string;
  invite_url: string | null;
}

export interface Plan {
  code: string;
  name: string;
  monthly_credits: number;
  max_users: number;
  max_rfqs_per_month: number;
  price_per_month: string;
}

export interface Subscription {
  plan: Plan;
  status: string;
  period_end: string;
  balance: number;
  seats_used: number;
  effective_status: string;
  pending_request: { id: string; from_plan: string; to_plan: string; created_at: string } | null;
  referrals: { referred_organizations: number; credits_earned: number };
  ledger: { id: string; delta: number; reason: string; note: string; created_at: string }[];
}

export interface AuditEntry {
  id: number;
  created_at: string;
  actor_name: string;
  action: string;
  entity_type: string;
  entity_id: string | null;
  entity_label: string;
  detail: string;
}

export interface RfqPage {
  items: Rfq[];
  total: number;
  page: number;
  page_size: number;
}

export interface Dashboard {
  open_rfqs: number;
  pending_approvals: number;
  pending_review: number;
  open_findings: number;
  by_status: Partial<Record<RfqStatus, number>>;
  due_soon: Rfq[];
  quotations: { quoted: number; won: number; lost: number; open: number; win_rate_pct: string | null };
}

export interface AdminOrg {
  id: string;
  name: string;
  city: string;
  status: string;
  plan_code: string;
  balance: number;
  active_users: number;
  subscription_status: string;
  effective_status: string;
  period_end: string;
}

export type RfqInput = {
  customer_id: string;
  part_name: string;
  part_number: string;
  part_revision: string;
  part_family: PartFamily;
  quantities: number[];
  due_date: string;
  notes: string;
};

type Token = { access_token: string; expires_in: number };
const keep = (t: Token) => {
  setAccessToken(t.access_token);
  return t;
};

export const authApi = {
  login: async (email: string, password: string) => keep(await api.post<Token>("/auth/login", { email, password })),
  register: async (body: { company: string; city: string; full_name: string; email: string; password: string; referral_code?: string }) =>
    keep(await api.post<Token>("/auth/register", body)),
  logout: async () => {
    try {
      await api.post("/auth/logout");
    } finally {
      setAccessToken(null);
    }
  },
  me: () => api.get<Me>("/auth/me"),
  switchOrganization: async (organization_id: string) => keep(await api.post<Token>("/auth/switch-organization", { organization_id })),
  forgotPassword: (email: string) => api.post<{ message: string }>("/auth/password/forgot", { email }),
  resetPassword: (token: string, password: string) => api.post<null>("/auth/password/reset", { token, password }),
  previewInvitation: (token: string) =>
    api.get<{ organization_name: string; email: string; full_name: string; role: OrgRole; existing_user: boolean }>(
      `/auth/invitations/${encodeURIComponent(token)}`,
    ),
  acceptInvitation: async (token: string, password: string, full_name?: string) =>
    keep(await api.post<Token>("/auth/invitations/accept", { token, password, full_name })),
};

export const orgApi = {
  get: () => api.get<Organization>("/organization"),
  update: (body: Partial<Omit<Organization, "settings">> & { settings?: OrganizationSettings }) => api.patch<Organization>("/organization", body),
  members: () => api.get<Member[]>("/users"),
  updateMember: (userId: string, body: { role?: OrgRole; status?: "active" | "disabled" }) => api.patch<Member>(`/users/${userId}`, body),
  invitations: () => api.get<Invitation[]>("/invitations"),
  invite: (body: { email: string; full_name: string; role: OrgRole }) => api.post<Invitation>("/invitations", body),
  revokeInvitation: (id: string) => api.delete(`/invitations/${id}`),
  subscription: () => api.get<Subscription>("/subscription"),
  plans: () => api.get<Plan[]>("/plans"),
  audit: (params?: { entity_type?: string; entity_id?: string }) => api.get<AuditEntry[]>("/audit", params),
};

export const rfqApi = {
  list: (params: { status?: string; customer_id?: string; q?: string; page?: number; page_size?: number } = {}) =>
    api.get<RfqPage>("/rfqs", { page_size: 100, ...params }),
  get: (id: string) => api.get<Rfq>(`/rfqs/${id}`),
  create: (body: RfqInput) => api.post<Rfq>("/rfqs", body),
  update: (id: string, body: Partial<RfqInput>) => api.patch<Rfq>(`/rfqs/${id}`, body),
  changeStatus: (id: string, to_status: RfqStatus, comment = "") => api.post<Rfq>(`/rfqs/${id}/status`, { to_status, comment }),
  history: (id: string) =>
    api.get<{ from_status: string | null; to_status: string; changed_by_name: string; comment: string; created_at: string }[]>(`/rfqs/${id}/history`),
  dashboard: () => api.get<Dashboard>("/dashboard"),
  customers: () => api.get<Customer[]>("/customers"),
  createCustomer: (body: Omit<Customer, "id">) => api.post<Customer>("/customers", body),
};

export const adminApi = {
  organizations: () => api.get<AdminOrg[]>("/admin/organizations"),
  setPlan: (orgId: string, plan_code: string) => api.post<Plan>(`/admin/organizations/${orgId}/plan`, { plan_code }),
  adjustCredits: (orgId: string, delta: number, note: string) => api.post<null>(`/admin/organizations/${orgId}/credits`, { delta, note }),
};

export interface RfqDocument {
  id: string;
  rfq_id: string;
  kind: DocumentKind;
  filename: string;
  detected_type: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  revision: number;
  uploaded_by_name: string | null;
  uploaded_at: string;
}

export const documentApi = {
  list: (rfqId: string) => api.get<RfqDocument[]>(`/rfqs/${rfqId}/documents`),
  upload: async (rfqId: string, kind: DocumentKind, file: File) => {
    const form = new FormData();
    form.append("kind", kind);
    form.append("file", file, file.name);
    return (await apiFetch<RfqDocument>(`/rfqs/${rfqId}/documents`, { method: "POST", body: form })).data;
  },
  /** Fetch with the bearer token, then hand the bytes to the browser as a download. */
  download: async (doc: RfqDocument) => {
    const blob = await apiBlob(`/documents/${doc.id}/download`);
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = doc.filename;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
  remove: (id: string) => api.delete(`/documents/${id}`),
};

export type AnalysisCharacteristic = Characteristic & { bbox: number[] | null };

export interface AnalysisJob {
  id: string;
  status: "queued" | "running" | "succeeded" | "failed";
  progress_pct: number;
  document_ids: string[];
  methods: string[];
  warnings: string[];
  error_code: string | null;
  error_message: string | null;
  credits_charged: number;
  created_at: string;
  finished_at: string | null;
}

export interface AnalysisResult {
  run: AnalysisJob | null;
  characteristics: AnalysisCharacteristic[];
  findings: Finding[];
}

export type CharacteristicInput = Pick<
  Characteristic,
  "characteristic_type" | "label" | "nominal_value" | "unit" | "upper_tol" | "lower_tol" | "fit_code" | "text_value" | "is_critical"
>;

export const analysisApi = {
  get: (rfqId: string) => api.get<AnalysisResult>(`/rfqs/${rfqId}/analysis`),
  start: (rfqId: string, document_ids?: string[]) => api.post<AnalysisJob>(`/rfqs/${rfqId}/analysis`, { document_ids }),
  confirm: (id: string) => api.post<AnalysisCharacteristic>(`/characteristics/${id}/confirm`),
  reject: (id: string) => api.post<AnalysisCharacteristic>(`/characteristics/${id}/reject`),
  correct: (id: string, values: CharacteristicInput) => api.patch<AnalysisCharacteristic>(`/characteristics/${id}`, values),
  add: (rfqId: string, values: CharacteristicInput) => api.post<AnalysisCharacteristic>(`/rfqs/${rfqId}/characteristics`, values),
  resolveFinding: (id: string, status: "resolved" | "waived", note: string) => api.patch<Finding>(`/findings/${id}`, { status, note }),
  /** Object URL of a rendered page (revoke it when done). */
  pageImage: async (documentId: string, page: number) => URL.createObjectURL(await apiBlob(`/documents/${documentId}/pages/${page}/image`)),
};

// ── Masters (machines, materials, secondary processes, tools) ─────────────
export interface Rate {
  id: string;
  effective_from: string;
  note: string;
  created_at: string;
  hourly_rate: string | null;
  labour_rate_per_hour: string | null;
  rate_per_kg: string | null;
  scrap_rate_per_kg: string | null;
  rate: string | null;
  minimum_charge: string | null;
}

export interface MachineRecord {
  id: string;
  name: string;
  machine_type: string;
  make: string;
  model: string;
  max_diameter_mm: string | null;
  max_length_mm: string | null;
  travel_x_mm: string | null;
  travel_y_mm: string | null;
  travel_z_mm: string | null;
  achievable_tolerance_mm: string;
  achievable_ra_um: string;
  operations: string[];
  is_available: boolean;
  current_rate: Rate | null;
}

export interface MaterialRecord {
  id: string;
  grade: string;
  standard: string;
  category: string;
  form: "bar" | "plate" | "tube" | "forging" | "casting" | "sheet";
  density_kg_m3: string;
  current_rate: Rate | null;
}

export interface ProcessRecord {
  id: string;
  name: string;
  category: string;
  rate_basis: "per_piece" | "per_kg" | "per_batch";
  vendor: string;
  current_rate: Rate | null;
}

export interface ToolRecord {
  id: string;
  name: string;
  tool_type: string;
  unit_cost: string;
  parts_per_tool: number;
  in_stock: boolean;
}

export const GAUGE_TYPES = ["plug", "snap", "ring", "thread_plug", "thread_ring", "micrometer", "bore_gauge", "caliper", "roughness_tester", "hardness_tester", "coating_gauge", "other"] as const;

export interface GaugeRecord {
  id: string;
  name: string;
  gauge_type: (typeof GAUGE_TYPES)[number];
  size: string;
  in_stock: boolean;
}

export type MasterKind = "machines" | "materials" | "secondary-processes" | "tools" | "gauges";

function masterApi<T, In>(segment: MasterKind) {
  return {
    list: () => api.get<T[]>(`/${segment}`),
    create: (body: In) => api.post<T>(`/${segment}`, body),
    update: async (id: string, body: In) => (await apiFetch<T>(`/${segment}/${id}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).data,
    remove: (id: string) => api.delete(`/${segment}/${id}`),
    rates: (id: string) => api.get<Rate[]>(`/${segment}/${id}/rates`),
    addRate: (id: string, body: Record<string, string | null>) => api.post<Rate>(`/${segment}/${id}/rates`, body),
  };
}

export const mastersApi = {
  machines: masterApi<MachineRecord, Omit<MachineRecord, "id" | "current_rate">>("machines"),
  materials: masterApi<MaterialRecord, Omit<MaterialRecord, "id" | "current_rate">>("materials"),
  processes: masterApi<ProcessRecord, Omit<ProcessRecord, "id" | "current_rate">>("secondary-processes"),
  tools: masterApi<ToolRecord, Omit<ToolRecord, "id">>("tools"),
  gauges: masterApi<GaugeRecord, Omit<GaugeRecord, "id">>("gauges"),
};

// ── Estimates ─────────────────────────────────────────────────────────────
export interface EstimateRequest {
  quantities: number[];
  material: { material_id?: string | null; description?: string | null; rate_per_kg?: string | null; scrap_rate_per_kg?: string | null; gross_weight_kg?: string | null; net_weight_kg?: string | null; wastage_pct?: string | null };
  operations: { description: string; machine_id?: string | null; machine_rate_per_hour?: string | null; labour_rate_per_hour?: string | null; setup_minutes?: string | null; cycle_minutes?: string | null; operators?: string }[];
  tooling: { tool_id?: string | null; description?: string | null; tool_cost?: string | null; parts_per_tool?: string | null }[];
  one_time: { description: string; amount?: string | null; amortise_over_qty?: number | null }[];
  secondary: { process_id?: string | null; description?: string | null; basis?: string | null; rate?: string | null; minimum_charge?: string | null; weight_kg?: string | null }[];
  rejection_pct?: string | null;
  overhead_pct?: string | null;
  profit_pct?: string | null;
  notes?: string;
}

export interface EstimateLine {
  category: string;
  description: string;
  basis: string;
  amount: string;
}

export interface QuantityResult {
  quantity: number;
  lines: EstimateLine[];
  subtotals: Record<string, string>;
  direct_cost: string;
  rejection: string;
  overhead: string;
  cost_per_piece: string;
  profit: string;
  price_per_piece: string;
  batch_cost: string;
  batch_price: string;
}

export interface EstimateResultPayload {
  engine_version: string;
  warnings: string[];
  results: QuantityResult[];
}

export interface EstimateInputs {
  quantities: number[];
  sources: Record<string, string>;
  rejection_pct: string | null;
  overhead_pct: string | null;
  profit_pct: string | null;
  rates_as_of: string;
  [key: string]: unknown;
}

export interface SavedEstimate {
  id: string;
  rfq_id: string;
  version: number;
  status: "draft" | "approved" | "superseded";
  quantities: number[];
  inputs: EstimateInputs;
  result: EstimateResultPayload;
  engine_version: string;
  notes: string;
  created_by_name: string | null;
  approved_by_name: string | null;
  approved_at: string | null;
  created_at: string;
}

export interface EstimateComparison {
  a: { id: string; version: number };
  b: { id: string; version: number };
  by_quantity: { quantity: number; changes: { description: string; a: string | null; b: string | null; difference: string }[] }[];
}

export const estimateApi = {
  preview: (rfqId: string, body: EstimateRequest) => api.post<{ inputs: EstimateInputs; result: EstimateResultPayload }>(`/rfqs/${rfqId}/estimates/preview`, body),
  save: (rfqId: string, body: EstimateRequest) => api.post<SavedEstimate>(`/rfqs/${rfqId}/estimates`, body),
  list: (rfqId: string) => api.get<SavedEstimate[]>(`/rfqs/${rfqId}/estimates`),
  approve: (id: string) => api.post<SavedEstimate>(`/estimates/${id}/approve`),
  compare: (a: string, b: string) => api.get<EstimateComparison>("/estimates/compare", { a, b }),
};

// ── Engineering: process plans, feasibility, resources, quality plans, VA/VE ───────────────────────
export type DocStatus = "draft" | "approved" | "superseded";
export interface Risk { severity: "high" | "medium" | "low"; message: string }

interface EngineeringDoc {
  id: string;
  rfq_id: string;
  version: number;
  status: DocStatus;
  assumptions: string[];
  risks: Risk[];
  created_by_name: string | null;
  approved_by_name: string | null;
  approved_at: string | null;
  approval_note: string;
  created_at: string;
}

export interface PlanOperation {
  id: string;
  sequence: number;
  operation_type: string;
  description: string;
  machine_id: string | null;
  process_id: string | null;
  setup_minutes: string | null;
  cycle_minutes: string | null;
  is_outsourced: boolean;
  tools: { tool_id: string | null; name: string }[];
  reason: string;
}

export interface ProcessPlanRecord extends EngineeringDoc {
  operations: PlanOperation[];
  notes: string;
}

export interface ResourceLine {
  kind: "tool" | "gauge";
  name: string;
  status: "in_stock" | "not_in_stock" | "not_in_master" | "missing";
  used_for: string[];
  master_id: string | null;
  note: string;
}

export interface PlanResources {
  plan_id: string;
  tools: ResourceLine[];
  gauges: ResourceLine[];
  to_procure: string[];
  assumptions: string[];
}

export interface FeasibilityItem {
  check: string;
  result: "ok" | "outsourced" | "no_machine" | "envelope" | "tolerance" | "finish";
  machines: string[];
  reason: string;
  recommendation: "none" | "outsource" | "invest" | "change_design";
}

type Traced = { value: string; source: string; source_id: string } | null;

export interface FeasibilityRecord extends EngineeringDoc {
  plan_id: string;
  plan_version: number;
  verdict: "feasible" | "feasible_with_outsourcing" | "not_feasible";
  items: FeasibilityItem[];
  requirements: { tightest_band_mm: Traced; finest_ra_um: Traced; max_diameter_mm: Traced; envelope_mm: string[] | null; needs: Record<string, string[]> };
  machines: { id: string; name: string }[];
  characteristic_ids: string[];
  engine_version: string;
  is_current: boolean;
}

export interface QualityRow {
  id?: string;
  characteristic_id: string | null;
  characteristic: string;
  specification: string;
  method: string;
  gauge: string;
  sample_size: string;
  frequency: string;
  stage: "incoming" | "in_process" | "final";
  is_critical: boolean;
  source: string;
}

export interface QualityPlanRecord extends EngineeringDoc {
  items: QualityRow[];
}

export interface VaveSaving { quantity: number; base_price: string; new_price: string; saving: string; saving_pct: string }

export interface VaveRecord {
  id: string;
  rfq_id: string;
  estimate_id: string | null;
  estimate_version: number | null;
  rule: "grinding_not_needed" | "relax_for_grinding" | "alternative_material" | "insource";
  title: string;
  rationale: string;
  change: Record<string, unknown>;
  assumptions: string[];
  risks: string[];
  savings: VaveSaving[];
  quantified: boolean;
  status: "proposed" | "accepted" | "rejected" | "withdrawn";
  decided_by_name: string | null;
  decided_at: string | null;
  decision_note: string;
  created_at: string;
}

export type PlanOperationInput = Omit<PlanOperation, "id"> & { id?: string };

export const engineeringApi = {
  plans: (rfqId: string) => api.get<ProcessPlanRecord[]>(`/rfqs/${rfqId}/process-plans`),
  generatePlan: (rfqId: string) => api.post<ProcessPlanRecord>(`/rfqs/${rfqId}/process-plans/generate`),
  updatePlan: (id: string, body: { operations: PlanOperationInput[]; notes: string }) => api.put<ProcessPlanRecord>(`/process-plans/${id}`, body),
  revisePlan: (id: string) => api.post<ProcessPlanRecord>(`/process-plans/${id}/revise`),
  approvePlan: (id: string, note = "") => api.post<ProcessPlanRecord>(`/process-plans/${id}/approve`, { note }),
  resources: (planId: string) => api.get<PlanResources>(`/process-plans/${planId}/resources`),
  feasibility: (rfqId: string) => api.get<FeasibilityRecord[]>(`/rfqs/${rfqId}/feasibility`),
  runFeasibility: (rfqId: string) => api.post<FeasibilityRecord>(`/rfqs/${rfqId}/feasibility`),
  approveFeasibility: (id: string, note = "") => api.post<FeasibilityRecord>(`/feasibility/${id}/approve`, { note }),
  quality: (rfqId: string) => api.get<QualityPlanRecord[]>(`/rfqs/${rfqId}/quality-plans`),
  generateQuality: (rfqId: string) => api.post<QualityPlanRecord>(`/rfqs/${rfqId}/quality-plans/generate`),
  updateQuality: (id: string, items: QualityRow[]) => api.put<QualityPlanRecord>(`/quality-plans/${id}`, { items }),
  reviseQuality: (id: string) => api.post<QualityPlanRecord>(`/quality-plans/${id}/revise`),
  approveQuality: (id: string, note = "") => api.post<QualityPlanRecord>(`/quality-plans/${id}/approve`, { note }),
  vave: (rfqId: string) => api.get<VaveRecord[]>(`/rfqs/${rfqId}/vave`),
  generateVave: (rfqId: string) => api.post<VaveRecord[]>(`/rfqs/${rfqId}/vave/generate`),
  decideVave: (id: string, decision: "accepted" | "rejected", note: string) => api.post<VaveRecord>(`/vave/${id}/decide`, { decision, note }),
};

/** The version being worked on: newest non-superseded (a draft, else the approved one). */
export function currentDoc<T extends { status: DocStatus }>(docs: T[] | undefined): T | null {
  return docs?.find((d) => d.status !== "superseded") ?? null;
}
