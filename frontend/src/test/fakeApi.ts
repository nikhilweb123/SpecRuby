/**
 * A tiny in-test backend: routes fetch() calls to handlers so UI tests exercise the real API client
 * (bearer tokens, refresh-on-401, error shapes) without a server.
 */
import { vi } from "vitest";

import { DEMO_CUSTOMER, DEMO_RFQ } from "../demo/ids";
import type { Me, OrgRole } from "../lib/backend";

type Handler = (req: { body: unknown; url: URL; headers: Headers }) => [number, unknown] | Promise<[number, unknown]>;

const PERMISSIONS: Record<OrgRole, string[]> = {
  org_owner: ["rfq:read", "rfq:write", "analysis:review", "engineering:approve", "quote:write", "quote:approve", "templates:write", "masters:write", "users:manage", "org:manage", "billing:manage", "audit:view"],
  org_admin: ["rfq:read", "rfq:write", "quote:write", "quote:approve", "templates:write", "masters:write", "users:manage", "org:manage", "audit:view"],
  engineer: ["rfq:read", "rfq:write", "analysis:review", "engineering:approve", "quote:write"],
  estimator: ["rfq:read", "rfq:write", "quote:write"],
  viewer: ["rfq:read"],
};

export const ORG = {
  id: "40000000-0000-4000-8000-000000000001",
  name: "Demo Precision Components (Demo)",
  legal_name: "Demo Precision Components Pvt Ltd",
  gstin: "27AAACD0000D1Z0",
  address: "Plot 00",
  city: "Pune",
  currency: "INR",
  status: "active",
  referral_code: "DEMO0001",
  settings: { gst_pct: "18", quote_validity_days: 30, quote_terms: "Terms", default_overhead_pct: "12", default_margin_pct: "15" },
};

export function meFor(role: OrgRole, name = "Asha Menon"): Me {
  return {
    user: { id: "30000000-0000-4000-8000-000000000001", email: "owner@demo.example.com", full_name: name, is_platform_admin: false },
    organization: ORG,
    role,
    permissions: PERMISSIONS[role],
    memberships: [{ organization_id: ORG.id, organization_name: ORG.name, role }],
  };
}

export const CUSTOMERS = [
  { id: DEMO_CUSTOMER(1), name: "Kaveri Drivetrain Systems (Demo)", code: "KDS", city: "Chennai", is_premium: true, contact_name: "", contact_email: "" },
  { id: DEMO_CUSTOMER(2), name: "Sahyadri Hydraulics (Demo)", code: "SHY", city: "Pune", is_premium: false, contact_name: "", contact_email: "" },
];

export function rfq(n: number, overrides: Record<string, unknown> = {}) {
  const base: Record<number, Record<string, unknown>> = {
    1: { part_name: "Coupling flange", part_number: "FL-2290", part_family: "flange", quantities: [500], status: "quoted", customer_id: DEMO_CUSTOMER(1) },
    3: { part_name: "Hydraulic manifold block", part_number: "HM-118", part_family: "housing", quantities: [200], status: "in_review", customer_id: DEMO_CUSTOMER(2) },
    6: { part_name: "Impeller housing cover", part_number: "IH-020", part_family: "housing", quantities: [150], status: "draft", customer_id: DEMO_CUSTOMER(2) },
  };
  return {
    id: DEMO_RFQ(n), rfq_number: `RFQ-${1000 + n}`, part_revision: "A", due_date: "2026-12-31", notes: "", assigned_to: null,
    created_at: "2026-11-20T10:00:00Z", updated_at: "2026-11-20T10:00:00Z", ...base[n], ...overrides,
  };
}

export interface FakeApi {
  calls: { method: string; path: string; query: string; body: unknown; auth: string | null }[];
  on: (method: string, path: string | RegExp, handler: Handler) => void;
}

/** Install the fake backend. `me` = signed-in user (refresh succeeds), or null = no session. */
export function installFakeApi(me: Me | null): FakeApi {
  const routes: { method: string; path: string | RegExp; handler: Handler }[] = [];
  const api: FakeApi = {
    calls: [],
    on: (method, path, handler) => routes.unshift({ method, path, handler }),
  };
  let signedIn = me;
  if (me) localStorage.setItem("specruby.session", "1"); // as if the user signed in on an earlier visit
  const ok = (body: unknown): [number, unknown] => [200, body];

  api.on("POST", "/auth/refresh", () => (signedIn ? ok({ access_token: "token-1", expires_in: 900 }) : [401, { error: { code: "NO_SESSION", message: "Sign in to continue" } }]));
  api.on("GET", "/auth/me", () => (signedIn ? ok(signedIn) : [401, { error: { code: "UNAUTHORIZED", message: "Sign in" } }]));
  api.on("POST", "/auth/logout", () => {
    signedIn = null;
    return [204, null];
  });
  api.on("GET", "/customers", () => ok(CUSTOMERS));
  api.on("GET", "/rfqs", () => ok({ items: [rfq(1), rfq(3), rfq(6)], total: 3, page: 1, page_size: 100 }));
  api.on("GET", /^\/rfqs\/[^/]+$/, ({ url }) => {
    const n = [1, 3, 6].find((i) => url.pathname.endsWith(DEMO_RFQ(i)));
    return n ? ok(rfq(n)) : [404, { error: { code: "RFQ_NOT_FOUND", message: "RFQ not found" } }];
  });
  api.on("GET", /^\/rfqs\/[^/]+\/history$/, () => ok([{ from_status: null, to_status: "draft", changed_by_name: "Asha Menon", comment: "Created", created_at: "2026-11-20T10:00:00Z" }]));
  api.on("GET", "/dashboard", () => ok({ quotations: { quoted: 0, won: 0, lost: 0, open: 0, win_rate_pct: null }, pending_review: 3, open_findings: 2, open_rfqs: 2, by_status: { quoted: 1, in_review: 1, draft: 1 }, due_soon: [rfq(3)] }));
  api.on("GET", "/audit", () => ok([]));
  api.on("GET", /^\/rfqs\/[^/]+\/documents$/, () => ok([]));
  api.on("GET", /^\/rfqs\/[^/]+\/analysis$/, () => ok({ run: null, characteristics: [], findings: [] }));
  api.on("GET", "/users", () => ok([]));

  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = new URL(String(input), "http://localhost");
    const path = url.pathname.replace(/^\/api\/v1/, "");
    const method = (init?.method ?? "GET").toUpperCase();
    const headers = new Headers(init?.headers);
    const body = init?.body instanceof FormData ? init.body : init?.body ? JSON.parse(String(init.body)) : undefined;
    api.calls.push({ method, path, query: url.search, body, auth: headers.get("Authorization") });
    if (path === "/auth/login" && method === "POST" && !routes.some((r) => r.path === "/auth/login")) {
      // default login: any password "demo123" works for the configured user
      const b = body as { password: string };
      if (b.password !== "demo123") return json(401, { error: { code: "INVALID_CREDENTIALS", message: "Incorrect email or password" } });
      signedIn = me ?? meFor("estimator");
      return json(200, { access_token: "token-1", expires_in: 900 });
    }
    const route = routes.find((r) => r.method === method && (typeof r.path === "string" ? r.path === path : r.path.test(path)));
    if (!route) return json(404, { error: { code: "NOT_FOUND", message: `No fake route for ${method} ${path}` } });
    const [status, payload] = await route.handler({ body, url, headers });
    return json(status, payload);
  });
  return api;
}

function json(status: number, body: unknown) {
  return new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

/** A characteristic as returned by GET /rfqs/{id}/analysis. */
export function characteristic(over: Record<string, unknown>) {
  return {
    id: "c-1", rfq_id: DEMO_RFQ(1), characteristic_type: "diameter", label: "Bore", nominal_value: "40", unit: "mm",
    upper_tol: null, lower_tol: null, fit_code: "H7", text_value: null, is_critical: true, provenance: "extracted",
    method: "pdf_text", source_document_id: "60000000-0000-4000-8000-000000000001", page: 1, bbox: [0.1, 0.2, 0.4, 0.23],
    raw_text: "Bore Ø40 H7", confidence: 0.95, review_status: "pending", reviewed_by: null as string | null, supersedes_id: null, ...over,
  };
}
