import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { DEMO_CUSTOMER, DEMO_RFQ } from "../demo/ids";
import { getDb } from "../demo/store";
import { CUSTOMERS, characteristic, installFakeApi, meFor, rfq } from "../test/fakeApi";
import { renderApp, resetDemo } from "../test/utils";

beforeEach(resetDemo);

describe("authentication", () => {
  it("redirects to sign-in, shows the server's error, then signs in and returns to the page asked for", async () => {
    const user = userEvent.setup();
    const api = installFakeApi(null);
    renderApp("/rfqs");
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Email/), "estimator@demo.example.com");
    await user.type(screen.getByLabelText(/Password/), "wrong");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password");
    await user.clear(screen.getByLabelText(/Password/));
    await user.type(screen.getByLabelText(/Password/), "demo123");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "RFQs" })).toBeInTheDocument();
    await waitFor(() => expect(api.calls.find((c) => c.path === "/rfqs")?.auth).toBe("Bearer token-1"));
  });

  it("restores the session from the refresh cookie on load", async () => {
    installFakeApi(meFor("org_owner"));
    renderApp("/");
    expect(await screen.findByText(/Good (morning|afternoon|evening), Asha/)).toBeInTheDocument();
  });

  it("refreshes an expired access token once and retries", async () => {
    const api = installFakeApi(meFor("estimator"));
    let first = true;
    api.on("GET", "/customers", () => {
      if (first) {
        first = false;
        return [401, { error: { code: "TOKEN_INVALID", message: "expired" } }];
      }
      return [200, CUSTOMERS];
    });
    renderApp("/rfqs");
    expect((await screen.findAllByRole("cell", { name: "Kaveri Drivetrain Systems (Demo)" })).length).toBeGreaterThan(0);
    expect(api.calls.filter((c) => c.path === "/auth/refresh")).toHaveLength(2); // page load + one retry
  });

  it("returns to sign-in when the session can't be refreshed", async () => {
    const user = userEvent.setup();
    const api = installFakeApi(meFor("estimator"));
    renderApp("/rfqs");
    expect(await screen.findByRole("heading", { name: "RFQs" })).toBeInTheDocument();
    api.on("POST", "/auth/refresh", () => [401, { error: { code: "SESSION_ENDED", message: "ended" } }]);
    api.on("GET", "/dashboard", () => [401, { error: { code: "TOKEN_INVALID", message: "expired" } }]);
    await user.click(within(screen.getByRole("navigation", { name: "Main" })).getByRole("link", { name: "Dashboard" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("registration sends the referral code and shows the server's error", async () => {
    const user = userEvent.setup();
    const api = installFakeApi(null);
    api.on("POST", "/auth/register", () => [409, { error: { code: "EMAIL_TAKEN", message: "An account with this email already exists. Sign in instead." } }]);
    renderApp("/register?ref=demo0001");
    await user.type(await screen.findByLabelText(/Company name/), "Test Turning Works");
    await user.type(screen.getByLabelText(/^City/), "Nashik");
    await user.type(screen.getByLabelText(/Your full name/), "Test Owner");
    await user.type(screen.getByLabelText(/Work email/), "owner@test.example.com");
    await user.type(screen.getByLabelText(/^Password/), "longpassword");
    await user.type(screen.getByLabelText(/Confirm password/), "longpassword");
    await user.click(screen.getByRole("button", { name: "Create workspace" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already exists");
    expect(api.calls.find((c) => c.path === "/auth/register")?.body).toMatchObject({ company: "Test Turning Works", referral_code: "demo0001" });
  });

  it("accepts an invitation", async () => {
    const user = userEvent.setup();
    const api = installFakeApi(null);
    api.on("GET", /^\/auth\/invitations\//, () => [200, { organization_name: "Demo Precision", email: "new@example.com", full_name: "New Person", role: "engineer", existing_user: false }]);
    api.on("POST", "/auth/invitations/accept", () => {
      api.on("GET", "/auth/me", () => [200, meFor("engineer", "New Person")]);
      return [200, { access_token: "token-2", expires_in: 900 }];
    });
    renderApp("/accept-invite?token=abcdefghijklmnop");
    expect(await screen.findByText(/invited/)).toHaveTextContent("Demo Precision invited new@example.com as Engineer");
    await user.type(screen.getByLabelText(/Choose a password/), "longpassword");
    await user.click(screen.getByRole("button", { name: "Accept and continue" }));
    expect(await screen.findByText(/Good (morning|afternoon|evening), New/)).toBeInTheDocument();
  });
});

describe("role-based access", () => {
  it("hides admin navigation from a viewer and blocks direct URLs", async () => {
    installFakeApi(meFor("viewer", "Neha Joshi"));
    renderApp("/admin/users");
    expect(await screen.findByText("You don't have access to this page")).toBeInTheDocument();
    const nav = screen.getByRole("navigation", { name: "Main" });
    expect(within(nav).queryByText("Users & roles")).not.toBeInTheDocument();
    expect(within(nav).getByText("RFQs")).toBeInTheDocument();
  });

  it("viewer sees RFQs without create actions", async () => {
    installFakeApi(meFor("viewer"));
    renderApp("/rfqs");
    expect(await screen.findByText("Coupling flange")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New RFQ" })).not.toBeInTheDocument();
  });
});

describe("RFQs", () => {
  it("validates, posts to the API and opens the new RFQ", async () => {
    const user = userEvent.setup();
    const api = installFakeApi(meFor("estimator"));
    const created = rfq(6, { id: "99999999-0000-4000-8000-000000000001", rfq_number: "RFQ-1008", part_name: "Valve body", status: "draft" });
    api.on("POST", "/rfqs", () => [201, created]);
    api.on("GET", `/rfqs/${created.id}`, () => [200, created]);
    renderApp("/rfqs");
    await user.click(await screen.findByRole("button", { name: "New RFQ" }));
    await user.click(screen.getByRole("button", { name: "Create RFQ" }));
    expect(screen.getByText("Choose a customer")).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText(/^Customer\*?$/), DEMO_CUSTOMER(2));
    await user.type(screen.getByLabelText(/Part name/), "Valve body");
    await user.type(screen.getByLabelText(/Customer part number/), "VB-9");
    await user.type(screen.getByLabelText(/Quantities/), "250, 100");
    await user.type(screen.getByLabelText(/Quotation due date/), "2026-12-20");
    await user.click(screen.getByRole("button", { name: "Create RFQ" }));
    expect(await screen.findByRole("heading", { name: "RFQ-1008 · Valve body" })).toBeInTheDocument();
    expect(api.calls.find((c) => c.method === "POST" && c.path === "/rfqs")?.body).toMatchObject({
      customer_id: DEMO_CUSTOMER(2), part_name: "Valve body", quantities: [100, 250], due_date: "2026-12-20",
    });
    await waitFor(() => expect(getDb().rfqs.some((r) => r.id === created.id)).toBe(true)); // mirrored for demo modules
  });

  it("sends list filters to the server", async () => {
    const api = installFakeApi(meFor("estimator"));
    renderApp(`/rfqs?status=won&q=bush&customer=${DEMO_CUSTOMER(1)}`);
    await screen.findByRole("heading", { name: "RFQs" });
    await waitFor(() => {
      const query = new URLSearchParams(api.calls.find((c) => c.path === "/rfqs" && c.query.includes("status"))?.query);
      expect(Object.fromEntries(query)).toMatchObject({ status: "won", q: "bush", customer_id: DEMO_CUSTOMER(1) });
    });
  });

  it("shows the server's workflow rule when a status change is refused", async () => {
    const user = userEvent.setup();
    const api = installFakeApi(meFor("estimator"));
    api.on("POST", /\/status$/, () => [409, { error: { code: "PRECONDITION", message: "Save a cost estimate before marking the RFQ as costed", request_id: "r" } }]);
    renderApp(`/rfqs/${DEMO_RFQ(3)}`);
    await user.selectOptions(await screen.findByLabelText("Change status"), "costed");
    await user.click(screen.getByRole("button", { name: "Update" }));
    expect(await screen.findByText("Save a cost estimate before marking the RFQ as costed")).toBeInTheDocument();
    expect(api.calls.some((c) => c.path === `/rfqs/${DEMO_RFQ(3)}/status`)).toBe(true);
  });

  it("checks the demo-module quoting precondition before calling the API", async () => {
    const user = userEvent.setup();
    const api = installFakeApi(meFor("estimator"));
    api.on("GET", `/rfqs/${DEMO_RFQ(6)}`, () => [200, rfq(6, { status: "approved" })]);
    renderApp(`/rfqs/${DEMO_RFQ(6)}`);
    await user.selectOptions(await screen.findByLabelText("Change status"), "quoted");
    await user.click(screen.getByRole("button", { name: "Update" }));
    expect(await screen.findByText("Send a quotation before marking the RFQ as quoted")).toBeInTheDocument();
    expect(api.calls.some((c) => c.path.endsWith("/status"))).toBe(false);
  });

  it("changes status through the API", async () => {
    const user = userEvent.setup();
    const api = installFakeApi(meFor("estimator"));
    api.on("POST", /\/status$/, ({ body }) => [200, rfq(6, { status: (body as { to_status: string }).to_status })]);
    renderApp(`/rfqs/${DEMO_RFQ(6)}`);
    await user.selectOptions(await screen.findByLabelText("Change status"), "in_analysis");
    await user.click(screen.getByRole("button", { name: "Update" }));
    await waitFor(() => expect(api.calls.find((c) => c.path === `/rfqs/${DEMO_RFQ(6)}/status`)?.body).toEqual({ to_status: "in_analysis", comment: "" }));
  });
});

describe("drawing review (live API)", () => {
  it("engineer confirms an extracted value through the API", async () => {
    const user = userEvent.setup();
    const api = installFakeApi(meFor("engineer", "Priya Nair"));
    let state = characteristic({ id: "c-bore", rfq_id: DEMO_RFQ(3) });
    api.on("GET", /\/analysis$/, () => [200, { run: { id: "j1", status: "succeeded", progress_pct: 100, document_ids: [], methods: ["OCR (scanned page)"], warnings: [], error_code: null, error_message: null, credits_charged: 10, created_at: "2026-11-29T10:00:00Z", finished_at: "2026-11-29T10:00:05Z" }, characteristics: [state], findings: [] }]);
    api.on("POST", "/characteristics/c-bore/confirm", () => {
      state = { ...state, review_status: "confirmed", provenance: "user_confirmed", reviewed_by: "Priya Nair" };
      return [200, state];
    });
    renderApp(`/rfqs/${DEMO_RFQ(3)}?tab=analysis`);
    expect(await screen.findByText("1 awaiting review")).toBeInTheDocument();
    expect(screen.getByText("Methods: OCR (scanned page) · 10 credits")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Confirm Bore" }));
    await waitFor(() => expect(screen.queryByText("1 awaiting review")).not.toBeInTheDocument());
    expect(api.calls.some((c) => c.method === "POST" && c.path === "/characteristics/c-bore/confirm")).toBe(true);
    expect(screen.queryByRole("button", { name: "Confirm Bore" })).not.toBeInTheDocument();
  });

  it("estimators can run analysis but not review", async () => {
    const user = userEvent.setup();
    const api = installFakeApi(meFor("estimator"));
    api.on("GET", /\/documents$/, () => [200, [{ id: "d1", rfq_id: DEMO_RFQ(6), kind: "drawing_pdf", filename: "IH-020.pdf", detected_type: "pdf", content_type: "application/pdf", size_bytes: 10, sha256: "x", revision: 1, uploaded_by_name: null, uploaded_at: "2026-11-29T10:00:00Z" }]]);
    api.on("GET", /\/analysis$/, () => [200, { run: null, characteristics: [characteristic({ rfq_id: DEMO_RFQ(6) })], findings: [] }]);
    api.on("POST", /\/analysis$/, () => [202, { id: "j2", status: "queued", progress_pct: 0, document_ids: ["d1"], methods: [], warnings: [], error_code: null, error_message: null, credits_charged: 10, created_at: "2026-11-29T10:00:00Z", finished_at: null }]);
    renderApp(`/rfqs/${DEMO_RFQ(6)}?tab=analysis`);
    await user.click(await screen.findByRole("button", { name: "Run analysis" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "POST" && c.path === `/rfqs/${DEMO_RFQ(6)}/analysis`)).toBe(true));
    expect(screen.queryByRole("button", { name: "Confirm Bore" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Show Bore on the drawing" })).toBeInTheDocument();
  });
});

const M = (n: number) => `70000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const planOp = (sequence: number, operation_type: string, description: string, over: Record<string, unknown> = {}) => ({ id: `op${sequence}`, sequence, operation_type, description, machine_id: null, process_id: null, setup_minutes: null, cycle_minutes: null, is_outsourced: false, tools: [], reason: "", ...over });
const doc = (over: Record<string, unknown> = {}) => ({ id: "plan-1", rfq_id: DEMO_RFQ(1), version: 1, status: "approved", assumptions: ["Setup and cycle times are left blank for the engineer"], risks: [], created_by_name: "Priya Nair", approved_by_name: "Priya Nair", approved_at: "2026-11-15T10:00:00Z", approval_note: "", created_at: "2026-11-15T09:00:00Z", ...over });
const FLANGE_PLAN = doc({
  notes: "",
  operations: [
    planOp(10, "sawing", "Saw Ø118 EN8 bar to 33.2 mm", { machine_id: M(5), setup_minutes: "10", cycle_minutes: "1.5" }),
    planOp(20, "turning", "Op 1: face, turn OD Ø114, rough bore", { machine_id: M(1), setup_minutes: "45", cycle_minutes: "7.5", tools: [{ tool_id: "tool-cnmg", name: "CNMG 120408 insert" }] }),
    planOp(30, "boring", "Op 2: face to 28 ±0.05, finish bore Ø40 H7 Ra 1.6", { machine_id: M(1), setup_minutes: "30", cycle_minutes: "5.5" }),
    planOp(40, "drilling", "Drill 4 × Ø11 on PCD Ø90", { machine_id: M(3), setup_minutes: "5", cycle_minutes: "2.5", tools: [{ tool_id: null, name: "Centre drill A3.15" }] }),
    planOp(60, "plating", "Zinc plating (vendor)", { is_outsourced: true, process_id: "proc-zn" }),
    planOp(70, "inspection", "Final inspection"),
  ],
});

describe("costing (live API)", () => {
  const rate = (over: Record<string, string | null>) => ({ id: "r", effective_from: "2026-10-20", note: "", created_at: "2026-10-20T00:00:00Z", hourly_rate: null, labour_rate_per_hour: null, rate_per_kg: null, scrap_rate_per_kg: null, rate: null, minimum_charge: null, ...over });
  const machine = (n: number, name: string, ops: string[]) => ({ id: M(n), name, machine_type: "x", make: "", model: "", max_diameter_mm: null, max_length_mm: null, travel_x_mm: null, travel_y_mm: null, travel_z_mm: null, achievable_tolerance_mm: "0.01", achievable_ra_um: "0.8", operations: ops, is_available: true, current_rate: rate({ hourly_rate: "650.00", labour_rate_per_hour: "150.00" }) });
  const preview = {
    inputs: { quantities: [500], sources: { "material.rate_per_kg": "Material master · EN8 (080M40) bar (rate from 2026-10-20)" }, rejection_pct: "2", overhead_pct: "12", profit_pct: "15", rates_as_of: "2026-11-29" },
    result: { engine_version: "estimate/1.0", warnings: [], results: [{ quantity: 500, lines: [{ category: "material", description: "Raw material: EN8 (080M40) bar", basis: "2.85 kg × (1 + 2% wastage) × ₹78/kg", amount: "226.75" }], subtotals: { material: "226.75" }, direct_cost: "306.25", rejection: "6.13", overhead: "37.49", cost_per_piece: "349.87", profit: "52.48", price_per_piece: "402.35", batch_cost: "174935.00", batch_price: "201175.00" }] },
  };

  function costingApi(role: "estimator" | "engineer" = "estimator") {
    const api = installFakeApi(meFor(role));
    api.on("GET", "/machines", () => [200, [machine(1, "LT-1 CNC Lathe", ["turning", "boring"]), machine(3, "VMC-1 Vertical Machining Centre", ["drilling"]), machine(5, "BS-1 Bandsaw", ["sawing"])]]);
    api.on("GET", "/materials", () => [200, [
      // Listed first on purpose: its first word "EN" must not match an EN8 drawing
      { id: "mat-al", grade: "EN AW-6082-T6", standard: "EN 573", category: "Aluminium", form: "plate", density_kg_m3: "2700.00", current_rate: rate({ rate_per_kg: "295.00", scrap_rate_per_kg: "120.00" }) },
      { id: "mat-en8", grade: "EN8 (080M40)", standard: "BS 970", category: "Carbon steel", form: "bar", density_kg_m3: "7850.00", current_rate: rate({ rate_per_kg: "78.00", scrap_rate_per_kg: "28.00" }) }]]);
    api.on("GET", "/secondary-processes", () => [200, [{ id: "proc-zn", name: "Zinc plating", category: "plating", rate_basis: "per_kg", vendor: "", current_rate: rate({ rate: "18.00", minimum_charge: "2500.00" }) }]]);
    api.on("GET", "/tools", () => [200, [{ id: "tool-cnmg", name: "CNMG 120408 insert", tool_type: "Insert", unit_cost: "450.00", parts_per_tool: 60, in_stock: true }]]);
    api.on("GET", /\/estimates$/, () => [200, []]);
    api.on("GET", /\/process-plans$/, () => [200, [FLANGE_PLAN]]);
    api.on("GET", /\/analysis$/, () => [200, { run: null, findings: [], characteristics: [
      characteristic({ id: "m", characteristic_type: "material", label: "Material", nominal_value: null, unit: null, fit_code: null, text_value: "EN8 (080M40)", provenance: "user_confirmed", review_status: "confirmed" }),
      characteristic({ id: "w", characteristic_type: "mass", label: "Gross weight", nominal_value: "2.85", unit: "kg", fit_code: null, provenance: "user_entered", review_status: "confirmed", source_document_id: null }),
      characteristic({ id: "p", characteristic_type: "mass", label: "Unreviewed weight", nominal_value: "9.99", unit: "kg", fit_code: null }),
    ] }]);
    return api;
  }

  it("pre-fills from confirmed values, the plan and live masters, then previews on the server", async () => {
    const user = userEvent.setup();
    const api = costingApi();
    api.on("POST", /\/estimates\/preview$/, () => [200, preview]);
    renderApp(`/rfqs/${DEMO_RFQ(1)}?tab=costing`);
    await user.click(await screen.findByRole("button", { name: "Pre-fill from RFQ data" }));
    expect(screen.getByLabelText(/^Material\*?$/)).toHaveValue("mat-en8");
    expect(screen.getByLabelText(/Gross \(stock\) weight/)).toHaveValue("2.85"); // pending 9.99 ignored
    expect(screen.getAllByLabelText(/^Operation$/).map((el) => (el as HTMLInputElement).value)).toEqual([
      "10 Saw Ø118 EN8 bar to 33.2 mm", "20 Op 1: face, turn OD Ø114, rough bore", "30 Op 2: face to 28 ±0.05, finish bore Ø40 H7 Ra 1.6", "40 Drill 4 × Ø11 on PCD Ø90",
    ]);
    // Blank rates show the master value as a placeholder: the server resolves them
    expect(screen.getAllByLabelText(/Machine ₹\/h/)[1]).toHaveAttribute("placeholder", "Master 650");
    expect(screen.getByLabelText(/Overhead %/)).toHaveAttribute("placeholder", "Org default 12");
    await user.click(screen.getByRole("button", { name: "Calculate" }));
    expect(await screen.findByText("₹402.35")).toBeInTheDocument();
    expect(screen.getByText("2.85 kg × (1 + 2% wastage) × ₹78/kg")).toBeInTheDocument();
    const call = api.calls.find((c) => c.path === `/rfqs/${DEMO_RFQ(1)}/estimates/preview`)!;
    const body = call.body as { material: Record<string, unknown>; operations: Record<string, unknown>[]; tooling: Record<string, unknown>[]; secondary: Record<string, unknown>[]; overhead_pct: unknown; quantities: number[] };
    expect(body.material).toMatchObject({ material_id: "mat-en8", gross_weight_kg: "2.85", rate_per_kg: null });
    expect(body.operations[1]).toMatchObject({ machine_id: M(1), setup_minutes: "45", cycle_minutes: "7.5", machine_rate_per_hour: null });
    expect(body.tooling).toEqual([{ tool_id: "tool-cnmg", description: null, tool_cost: null, parts_per_tool: null }]);
    expect(body.secondary[0]).toMatchObject({ process_id: "proc-zn" });
    expect(body.overhead_pct).toBeNull();
    expect(body.quantities).toEqual([500]);

    api.on("POST", /\/estimates$/, () => [201, { id: "est-2", rfq_id: DEMO_RFQ(1), version: 1, status: "draft", quantities: [500], inputs: preview.inputs, result: preview.result, engine_version: "estimate/1.0", notes: "", created_by_name: "Vikram Desai", approved_by_name: null, approved_at: null, created_at: "2026-11-29T10:00:00Z" }]);
    await user.click(screen.getByRole("button", { name: "Save as estimate v1" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "POST" && c.path === `/rfqs/${DEMO_RFQ(1)}/estimates`)).toBe(true));
  });

  it("shows exactly which inputs the engine is missing", async () => {
    const user = userEvent.setup();
    const api = costingApi();
    api.on("POST", /\/estimates\/preview$/, () => [422, { error: { code: "MISSING_INPUTS", message: "Missing cost inputs", details: { missing: ["material.gross_weight_kg", "operations[0].cycle_minutes"] }, request_id: "x" } }]);
    renderApp(`/rfqs/${DEMO_RFQ(6)}?tab=costing`);
    await user.click(await screen.findByRole("button", { name: "Calculate" }));
    expect(await screen.findByText(/The engine needs: Material: gross weight kg, Operation 1: cycle minutes/)).toBeInTheDocument();
  });

  it("engineers approve saved versions; estimators can't", async () => {
    const user = userEvent.setup();
    const saved = { id: "est-1", rfq_id: DEMO_RFQ(6), version: 1, status: "draft", quantities: [500], inputs: preview.inputs, result: preview.result, engine_version: "estimate/1.0", notes: "", created_by_name: "Vikram Desai", approved_by_name: null, approved_at: null, created_at: "2026-11-29T10:00:00Z" };
    const api = costingApi("engineer");
    api.on("GET", /\/estimates$/, () => [200, [saved]]);
    api.on("POST", "/estimates/est-1/approve", () => [200, { ...saved, status: "approved", approved_by_name: "Asha Menon" }]);
    renderApp(`/rfqs/${DEMO_RFQ(6)}?tab=costing`);
    await user.click(await screen.findByRole("button", { name: "Approve" }));
    await waitFor(() => expect(api.calls.some((c) => c.path === "/estimates/est-1/approve")).toBe(true));
  });
});

describe("documents (live)", () => {
  const doc = {
    id: "60000000-0000-4000-8000-000000000099", rfq_id: DEMO_RFQ(6), kind: "drawing_pdf", filename: "IH-020_RevB.pdf",
    detected_type: "pdf", content_type: "application/pdf", size_bytes: 2048, sha256: "ab".repeat(32), revision: 1,
    uploaded_by_name: "Vikram Desai", uploaded_at: "2026-11-29T10:00:00Z",
  };

  it("uploads as multipart to the API and lists the result", async () => {
    const user = userEvent.setup();
    const api = installFakeApi(meFor("estimator"));
    let stored: unknown[] = [];
    api.on("GET", /\/documents$/, () => [200, stored]);
    api.on("POST", /\/documents$/, () => {
      stored = [doc];
      return [201, doc];
    });
    renderApp(`/rfqs/${DEMO_RFQ(6)}?tab=documents`);
    const file = new File(["%PDF-1.4 test"], "IH-020_RevB.pdf", { type: "application/pdf" });
    await user.upload(await screen.findByLabelText("Upload documents"), file);
    expect(await screen.findByText("IH-020_RevB.pdf")).toBeInTheDocument();
    const call = api.calls.find((c) => c.method === "POST" && c.path === `/rfqs/${DEMO_RFQ(6)}/documents`)!;
    const form = call.body as FormData;
    expect(form.get("kind")).toBe("drawing_pdf");
    expect((form.get("file") as File).name).toBe("IH-020_RevB.pdf");
    expect(call.auth).toBe("Bearer token-1");
    // estimators can't delete; owners/admins can
    expect(screen.queryByRole("button", { name: "Remove IH-020_RevB.pdf" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download IH-020_RevB.pdf" })).toBeInTheDocument();
  });

  it("shows the server's content-check rejection", async () => {
    const user = userEvent.setup();
    const api = installFakeApi(meFor("estimator"));
    api.on("POST", /\/documents$/, () => [415, { error: { code: "UNSUPPORTED_FILE", message: "This file type isn't supported (or the file is damaged)" } }]);
    renderApp(`/rfqs/${DEMO_RFQ(6)}?tab=documents`);
    await user.upload(await screen.findByLabelText("Upload documents"), new File(["MZ"], "evil.pdf", { type: "application/pdf" }));
    expect(await screen.findByText("This file type isn't supported (or the file is damaged)")).toBeInTheDocument();
  });

  it("blocks wrong extensions before uploading", async () => {
    const user = userEvent.setup({ applyAccept: false });
    const api = installFakeApi(meFor("estimator"));
    renderApp(`/rfqs/${DEMO_RFQ(6)}?tab=documents`);
    await user.upload(await screen.findByLabelText("Upload documents"), new File(["x"], "virus.exe"));
    expect(await screen.findByText(/\.exe is not accepted/)).toBeInTheDocument();
    expect(api.calls.some((c) => c.method === "POST" && c.path.endsWith("/documents"))).toBe(false);
  });
});

describe("engineering (live API)", () => {
  function engineeringApi(role: "estimator" | "engineer", plans: unknown[] = []) {
    const api = installFakeApi(meFor(role));
    api.on("GET", "/machines", () => [200, []]);
    api.on("GET", "/secondary-processes", () => [200, []]);
    api.on("GET", "/tools", () => [200, []]);
    api.on("GET", /\/process-plans$/, () => [200, plans]);
    api.on("GET", /\/quality-plans$/, () => [200, []]);
    api.on("GET", /\/resources$/, () => [200, { plan_id: "plan-1", tools: [{ kind: "tool", name: "Cutting tool for 30 boring", status: "missing", used_for: ["30 boring"], master_id: null, note: "No tool listed for this operation" }], gauges: [{ kind: "gauge", name: "Ø40 H7 plug gauge (GO/NO-GO)", status: "not_in_stock", used_for: ["Bore"], master_id: "g1", note: "" }], to_procure: ["Cutting tool for 30 boring", "Ø40 H7 plug gauge (GO/NO-GO)"], assumptions: ["Instruments follow the 10:1 rule"] }]);
    return api;
  }

  it("generates a plan on the server; blank times are flagged and approval problems are listed", async () => {
    const user = userEvent.setup();
    const draft = doc({ status: "draft", approved_by_name: null, approved_at: null, notes: "", risks: [{ severity: "medium", message: "30 boring: no available machine supports it within the part envelope" }],
      operations: [planOp(10, "turning", "Rough turn", { machine_id: M(1), reason: "Flange template; LT-1: first available capable machine" }), planOp(20, "inspection", "Final inspection")] });
    const plans: unknown[] = [];
    const api = engineeringApi("engineer", plans);
    api.on("POST", /\/process-plans\/generate$/, () => { plans.push(draft); return [201, draft]; });
    api.on("POST", "/process-plans/plan-1/approve", () => [409, { error: { code: "PRECONDITION", message: "The plan isn't ready for approval", details: { problems: ["10: enter the setup time", "10: enter a cycle time above 0"] }, request_id: "x" } }]);
    renderApp(`/rfqs/${DEMO_RFQ(1)}?tab=planning`);
    await user.click(await screen.findByRole("button", { name: "Generate plan" }));
    expect(await screen.findByText("Rough turn")).toBeInTheDocument();
    expect(screen.getAllByText("Enter time")).toHaveLength(2); // setup and cycle never invented
    expect(screen.getByText(/no available machine supports it/)).toBeInTheDocument();
    expect(screen.getByText("Cutting tool for 30 boring")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Approve plan" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Approve" }));
    expect(await screen.findByText("10: enter a cycle time above 0")).toBeInTheDocument();
  });

  it("estimators edit plans but can't approve them", async () => {
    const draft = doc({ status: "draft", approved_by_name: null, approved_at: null, notes: "", operations: [planOp(10, "turning", "Rough turn")] });
    engineeringApi("estimator", [draft]);
    renderApp(`/rfqs/${DEMO_RFQ(1)}?tab=planning`);
    expect(await screen.findByRole("button", { name: "Add operation" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve plan" })).not.toBeInTheDocument();
  });

  it("shows feasibility reasons, risks and assumptions; a not-feasible approval needs a note", async () => {
    const user = userEvent.setup();
    const report = doc({ id: "f1", status: "draft", approved_by_name: null, approved_at: null, plan_id: "plan-1", plan_version: 1, verdict: "not_feasible", is_current: true, engine_version: "engineering/1.0", machines: [{ id: "m", name: "LT-1" }], characteristic_ids: ["a", "b"],
      items: [{ check: "Tightest tolerance", result: "tolerance", machines: [], reason: "Journal (band 0.016 mm) needs capability ≤ 0.008 mm; no planned machine achieves it", recommendation: "outsource" }],
      requirements: { tightest_band_mm: { value: "0.016", source: "Journal", source_id: "a" }, finest_ra_um: null, max_diameter_mm: null, envelope_mm: null, needs: {} },
      risks: [{ severity: "high", message: "1 drawing value(s) still await review and weren't used" }], assumptions: ["A machine holds a tolerance band when its achievable tolerance is ≤ half the band"] });
    const api = engineeringApi("engineer", [FLANGE_PLAN]);
    api.on("GET", /\/feasibility$/, () => [200, [report]]);
    api.on("POST", "/feasibility/f1/approve", () => [200, { ...report, status: "approved" }]);
    renderApp(`/rfqs/${DEMO_RFQ(1)}?tab=feasibility`);
    expect(await screen.findByText(/needs capability ≤ 0.008 mm/)).toBeInTheDocument();
    expect(screen.getByText("0.016 mm (Journal)")).toBeInTheDocument();
    expect(screen.getByText(/still await review/)).toBeInTheDocument();
    expect(screen.getByText(/≤ half the band/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Approve" }));
    const dialog = screen.getByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Approve" }));
    expect(within(dialog).getByText("A note is required here")).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText(/Note/), "Outsource grinding to approved vendor");
    await user.click(within(dialog).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(api.calls.find((c) => c.path === "/feasibility/f1/approve")?.body).toEqual({ note: "Outsource grinding to approved vendor" }));
  });

  it("VA/VE shows engine-calculated savings and records the engineer's decision", async () => {
    const user = userEvent.setup();
    const proposal = { id: "v1", rfq_id: DEMO_RFQ(2), estimate_id: "e1", estimate_version: 1, rule: "relax_for_grinding", title: "Ask the customer to relax the ground features", rationale: "Grinding is needed only because of Journal finish.", change: {}, assumptions: ["Cycle times of other operations stay the same"], risks: ["Fit and bearing life may change: the customer's design authority must approve"],
      savings: [{ quantity: 1000, base_price: "1210.38", new_price: "1016.60", saving: "193.78", saving_pct: "16.0" }], quantified: true, status: "proposed", decided_by_name: null, decided_at: null, decision_note: "", created_at: "2026-11-29T10:00:00Z" };
    const api = engineeringApi("engineer");
    api.on("GET", /\/vave$/, () => [200, [proposal]]);
    api.on("POST", "/vave/v1/decide", () => [200, { ...proposal, status: "rejected" }]);
    renderApp(`/rfqs/${DEMO_RFQ(1)}?tab=vave`);
    expect(await screen.findByText("Ask the customer to relax the ground features")).toBeInTheDocument();
    expect(screen.getByText(/193.78/).textContent).toBe("₹193.78 (16.0%)");
    expect(screen.getByText(/design authority must approve/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Reject" }));
    const dialog = screen.getByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Reject" }));
    expect(within(dialog).getByText("A note is required here")).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText(/Note/), "Customer needs k6");
    await user.click(within(dialog).getByRole("button", { name: "Reject" }));
    await waitFor(() => expect(api.calls.find((c) => c.path === "/vave/v1/decide")?.body).toEqual({ decision: "rejected", note: "Customer needs k6" }));
  });
});
