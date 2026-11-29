/** Typed client for quotations, assemblies, benchmarks, reports and subscription changes. */
import { api, apiBlob, apiFetch } from "./api";

/** Fetch with the bearer token, then hand the bytes to the browser as a download. */
export async function saveFile(path: string, filename: string): Promise<void> {
  const url = URL.createObjectURL(await apiBlob(path));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function upload<T>(path: string, file: File): Promise<T> {
  const form = new FormData();
  form.append("file", file, file.name);
  return (await apiFetch<T>(path, { method: "POST", body: form })).data;
}

// ── Quotations ──────────────────────────────────────────────────────────────
export type QuoteStatus = "draft" | "sent" | "accepted" | "rejected" | "expired" | "superseded";

export interface OptionTotals {
  quantity: number;
  unit_price: string;
  goods: string;
  discount: string;
  charges: string;
  freight: string;
  taxable: string;
  tax: string;
  total: string;
}

export interface QuotePricing {
  options: { quantity: number; unit_price: string; estimate_price: string; override_reason: string | null }[];
  charges: { description: string; amount: string }[];
  discount_pct: string;
  freight: string;
  tax_pct: string;
}

export interface QuoteTotalsResult {
  engine_version: string;
  options: OptionTotals[];
  charges: { description: string; amount: string }[];
}

export interface QuoteDocument {
  is_draft: boolean;
  quote_number: string;
  revision: number;
  quote_date: string;
  valid_until: string;
  rfq_number: string;
  company: { name: string; legal_name: string; gstin: string; address: string; city: string };
  customer: { name: string; contact_name: string; city: string };
  part: { name: string; number: string; revision: string };
  heading: string;
  intro: string;
  terms: string;
  footer: string;
  signature_label: string;
  tax_label: string;
  accent_color: string;
  show_rfq_reference: boolean;
  discount_pct: string;
  tax_pct: string;
  totals: QuoteTotalsResult;
}

export interface Quotation {
  id: string;
  rfq_id: string;
  rfq_number: string;
  customer_id: string;
  customer_name: string;
  quote_number: string;
  revision: number;
  status: QuoteStatus;
  estimate_id: string;
  estimate_version: number;
  estimate_is_current: boolean;
  template_id: string | null;
  template_name: string;
  pricing: QuotePricing;
  totals: QuoteTotalsResult;
  headline_total: string;
  valid_until: string;
  terms: string;
  document: QuoteDocument;
  sent_at: string | null;
  sent_by_name: string | null;
  decided_at: string | null;
  accepted_quantity: number | null;
  outcome_note: string;
  created_by_name: string | null;
  created_at: string;
}

export interface QuotationInput {
  estimate_id: string;
  template_id?: string | null;
  quantities?: number[];
  price_overrides?: { quantity: number; unit_price: string; reason: string }[];
  charges?: { description: string; amount: string }[];
  discount_pct?: string;
  freight?: string;
  tax_pct?: string | null;
  valid_until?: string | null;
  terms?: string | null;
}

export interface QuotationPreview {
  pricing: QuotePricing;
  totals: QuoteTotalsResult;
  valid_until: string;
  terms: string;
  template_id: string | null;
  template_name: string;
}

export const quotationApi = {
  list: (params?: { rfq_id?: string }) => api.get<Quotation[]>("/quotations", params),
  get: (id: string) => api.get<Quotation>(`/quotations/${id}`),
  preview: (rfqId: string, body: QuotationInput) => api.post<QuotationPreview>(`/rfqs/${rfqId}/quotations/preview`, body),
  create: (rfqId: string, body: QuotationInput) => api.post<Quotation>(`/rfqs/${rfqId}/quotations`, body),
  update: (id: string, body: QuotationInput) => api.put<Quotation>(`/quotations/${id}`, body),
  send: (id: string) => api.post<Quotation>(`/quotations/${id}/send`),
  revise: (id: string) => api.post<Quotation>(`/quotations/${id}/revise`),
  outcome: (id: string, body: { outcome: "accepted" | "rejected" | "expired"; accepted_quantity?: number; note: string }) =>
    api.post<Quotation>(`/quotations/${id}/outcome`, body),
  download: (q: Quotation, format: "pdf" | "xlsx") =>
    saveFile(`/quotations/${q.id}/document?format=${format}`, `${q.quote_number}-R${q.revision}${q.status === "draft" ? "-DRAFT" : ""}.${format}`),
};

export interface TemplateContent {
  heading: string;
  intro: string;
  terms: string;
  footer: string;
  signature_label: string;
  tax_label: string;
  validity_days: number | null;
  accent_color: string;
  show_rfq_reference: boolean;
}

export interface QuoteTemplate {
  id: string;
  name: string;
  customer_id: string | null;
  is_default: boolean;
  content: TemplateContent;
  version: number;
  updated_at: string;
}

export type TemplateInput = Pick<QuoteTemplate, "name" | "customer_id" | "is_default" | "content">;

export const templateApi = {
  list: () => api.get<QuoteTemplate[]>("/quotation-templates"),
  placeholders: () => api.get<string[]>("/quotation-templates/placeholders"),
  create: (body: TemplateInput) => api.post<QuoteTemplate>("/quotation-templates", body),
  update: (id: string, body: TemplateInput) => api.put<QuoteTemplate>(`/quotation-templates/${id}`, body),
  remove: (id: string) => api.delete(`/quotation-templates/${id}`),
};

// ── Assemblies ──────────────────────────────────────────────────────────────
export interface BomRow {
  key: string;
  parent_key: string | null;
  part_name: string;
  part_number: string;
  quantity: number;
  cost_source: "known_cost" | "estimate";
  known_unit_cost: string | null;
  cost_note: string;
  estimate_id: string | null;
  estimate_quantity: number | null;
}

export interface AssemblyInput {
  assembly_number: string;
  revision: string;
  name: string;
  rfq_id: string | null;
  notes: string;
  items: BomRow[];
  operations: { description: string; minutes: string | null; rate_per_hour: string | null }[];
  other_costs: { description: string; amount: string | null }[];
  overhead_pct: string | null;
  profit_pct: string | null;
}

export interface Assembly extends AssemblyInput {
  id: string;
  edit_version: number;
  updated_at: string;
  latest_estimate: { version: number; status: string; cost_per_assembly: string; price_per_assembly: string } | null;
}

export interface AssemblyResult {
  lines: { key: string; level: number; part_name: string; quantity: number; total_quantity: number; is_subassembly: boolean; unit_cost: string; line_total: string }[];
  operations: { description: string; amount: string }[];
  other_costs: { description: string; amount: string }[];
  parts_cost: string;
  operations_cost: string;
  other_cost: string;
  direct_cost: string;
  overhead: string;
  cost_per_assembly: string;
  profit: string;
  price_per_assembly: string;
  build_quantity: number;
  batch_cost: string;
  batch_price: string;
}

export interface AssemblyInputs {
  items: (BomRow & { unit_cost: string | null; source: string | null })[];
}

export interface AssemblyEstimate {
  id: string;
  version: number;
  status: "draft" | "approved" | "superseded";
  build_quantity: number;
  inputs: AssemblyInputs;
  result: AssemblyResult;
  created_by_name: string | null;
  approved_by_name: string | null;
  created_at: string;
}

export interface LinkableEstimate {
  estimate_id: string;
  version: number;
  rfq_number: string;
  part_name: string;
  part_number: string;
  options: { quantity: number; cost_per_piece: string }[];
}

export const assemblyApi = {
  list: () => api.get<Assembly[]>("/assemblies"),
  get: (id: string) => api.get<Assembly>(`/assemblies/${id}`),
  linkable: () => api.get<LinkableEstimate[]>("/assemblies/linkable-estimates"),
  create: (body: AssemblyInput) => api.post<Assembly>("/assemblies", body),
  update: (id: string, body: AssemblyInput & { edit_version: number }) => api.put<Assembly>(`/assemblies/${id}`, body),
  remove: (id: string) => api.delete(`/assemblies/${id}`),
  importBom: (id: string, file: File) => upload<Assembly>(`/assemblies/${id}/import`, file),
  importTemplate: () => saveFile("/assemblies/import-template", "bom-import-template.xlsx"),
  preview: (id: string, build_quantity: number) =>
    api.post<{ inputs: AssemblyInputs; result: AssemblyResult }>(`/assemblies/${id}/estimates/preview`, { build_quantity }),
  estimates: (id: string) => api.get<AssemblyEstimate[]>(`/assemblies/${id}/estimates`),
  saveEstimate: (id: string, build_quantity: number) => api.post<AssemblyEstimate>(`/assemblies/${id}/estimates`, { build_quantity }),
  approve: (estimateId: string) => api.post<AssemblyEstimate>(`/assembly-estimates/${estimateId}/approve`),
};

// ── Benchmarks ──────────────────────────────────────────────────────────────
export interface BenchmarkDataset {
  id: string;
  name: string;
  source: string;
  collected_on: string;
  is_demo: boolean;
  status: "draft" | "published" | "retired";
  row_count: number;
}

export interface BenchmarkRate {
  category: "machine" | "material" | "process";
  city: string;
  item: string;
  route: string;
  unit: string;
  low: string;
  typical: string;
  high: string;
}

export interface BenchmarkComparison {
  dataset: BenchmarkDataset;
  city: string;
  route: string;
  estimate_version: number;
  matched: number;
  lines: {
    category: string;
    label: string;
    item: string | null;
    unit: string;
    value: string;
    position: "below" | "within" | "above" | "no_benchmark";
    low: string | null;
    typical: string | null;
    high: string | null;
    difference_pct: string | null;
  }[];
}

export const benchmarkApi = {
  datasets: () => api.get<BenchmarkDataset[]>("/benchmarks/datasets"),
  cities: (id: string) => api.get<string[]>(`/benchmarks/datasets/${id}/cities`),
  rates: (id: string, params: { category?: string; city?: string; q?: string }) => api.get<BenchmarkRate[]>(`/benchmarks/datasets/${id}/rates`, params),
  compare: (estimateId: string, params: { city: string; route: string; dataset_id: string }) =>
    api.get<BenchmarkComparison>(`/estimates/${estimateId}/benchmark`, params),
  adminList: () => api.get<BenchmarkDataset[]>("/admin/benchmark-datasets"),
  adminCreate: (body: { name: string; source: string; collected_on: string; is_demo: boolean }) => api.post<BenchmarkDataset>("/admin/benchmark-datasets", body),
  adminImport: (id: string, file: File) => upload<BenchmarkDataset>(`/admin/benchmark-datasets/${id}/import`, file),
  adminPublish: (id: string) => api.post<BenchmarkDataset>(`/admin/benchmark-datasets/${id}/publish`),
  adminRetire: (id: string) => api.post<BenchmarkDataset>(`/admin/benchmark-datasets/${id}/retire`),
  adminDelete: (id: string) => api.delete(`/admin/benchmark-datasets/${id}`),
};

// ── Reports ─────────────────────────────────────────────────────────────────
export type ReportName = "win-loss" | "quoted-value" | "turnaround" | "part-history";

export interface Report {
  summary: Record<string, string | number | null>;
  rows: Record<string, string | number | boolean | null>[];
}

const query = (params: Record<string, string>) => {
  const entries = Object.entries(params).filter(([, v]) => v);
  return entries.length ? `?${new URLSearchParams(entries)}` : "";
};

export const reportApi = {
  get: (name: ReportName, params: Record<string, string>) => api.get<Report>(`/reports/${name}`, params),
  partNumbers: () => api.get<string[]>("/reports/part-numbers"),
  download: (name: ReportName, params: Record<string, string>) => saveFile(`/reports/${name}${query({ ...params, format: "csv" })}`, `${name}.csv`),
};

// ── Subscription changes & platform analytics ───────────────────────────────
export interface PlanRequest {
  id: string;
  organization_id: string;
  organization_name: string;
  from_plan: string;
  to_plan: string;
  status: string;
  note: string;
  created_at: string;
}

export interface PlatformAnalytics {
  organizations_by_status: Record<string, number>;
  subscriptions_by_plan: Record<string, number>;
  subscriptions_by_status: Record<string, number>;
  rfqs_last_30_days: number;
  quotations_sent_last_30_days: number;
  analysis_jobs_last_30_days: Record<string, number>;
  credits_used_last_30_days: number;
}

export const billingApi = {
  requestPlan: (plan_code: string, note: string) => api.post<PlanRequest>("/subscription/change-requests", { plan_code, note }),
  cancelRequest: (id: string) => api.delete(`/subscription/change-requests/${id}`),
  adminRequests: () => api.get<PlanRequest[]>("/admin/plan-requests"),
  adminDecide: (id: string, approve: boolean, note: string) => api.post<PlanRequest>(`/admin/plan-requests/${id}/decide`, { approve, note }),
  adminRenew: (orgId: string, expected_period_end: string, payment_reference: string) =>
    api.post<null>(`/admin/organizations/${orgId}/renew`, { expected_period_end, payment_reference }),
  adminStatus: (orgId: string, status: string, note: string) => api.post<null>(`/admin/organizations/${orgId}/subscription-status`, { status, note }),
  adminAnalytics: () => api.get<PlatformAnalytics>("/admin/analytics"),
};
