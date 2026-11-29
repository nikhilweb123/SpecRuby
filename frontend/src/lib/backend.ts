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
  pending_review: number;
  open_findings: number;
  by_status: Partial<Record<RfqStatus, number>>;
  due_soon: Rfq[];
}

export interface AdminOrg {
  id: string;
  name: string;
  city: string;
  status: string;
  plan_code: string;
  balance: number;
  active_users: number;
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
