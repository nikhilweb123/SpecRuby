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

  it("checks demo-module preconditions before asking the API to change status", async () => {
    const user = userEvent.setup();
    const api = installFakeApi(meFor("estimator"));
    renderApp(`/rfqs/${DEMO_RFQ(3)}`);
    await user.selectOptions(await screen.findByLabelText("Change status"), "costed");
    await user.click(screen.getByRole("button", { name: "Update" }));
    expect(await screen.findByText("Save a cost estimate before marking the RFQ as costed")).toBeInTheDocument();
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

describe("costing", () => {
  it("pre-fills from org settings and demo data, blocks blank outsourced cost, calculates on the backend", async () => {
    const user = userEvent.setup();
    const api = installFakeApi(meFor("estimator"));
    api.on("POST", "/calculations/piece-cost", () => [200, {
      lines: [{ category: "material", description: "Raw material (rate × gross weight)", amount: "222.30" }],
      cost_per_piece: "483.00", price_per_piece: "555.45", batch_quantity: 500, batch_price: "277725.00", engine_version: "piece-cost/0.1",
    }]);
    api.on("GET", /\/analysis$/, () => [200, { run: null, findings: [], characteristics: [
      characteristic({ id: "m", characteristic_type: "material", label: "Material", nominal_value: null, unit: null, fit_code: null, text_value: "EN8 (080M40)", provenance: "user_confirmed", review_status: "confirmed" }),
      characteristic({ id: "w", characteristic_type: "mass", label: "Gross weight", nominal_value: "2.85", unit: "kg", fit_code: null, provenance: "user_entered", review_status: "confirmed", source_document_id: null }),
      characteristic({ id: "p", characteristic_type: "mass", label: "Unreviewed weight", nominal_value: "9.99", unit: "kg", fit_code: null }),
    ] }]);
    renderApp(`/rfqs/${DEMO_RFQ(1)}?tab=costing`);
    await user.click(await screen.findByRole("button", { name: "Pre-fill from RFQ data" }));
    expect(screen.getByLabelText(/Material rate/)).toHaveValue("78.00");
    expect(screen.getByLabelText(/Gross weight/)).toHaveValue("2.85"); // the pending 9.99 reading is ignored
    expect(screen.getByLabelText(/Overhead/)).toHaveValue("12"); // from live organisation settings
    await user.click(screen.getByRole("button", { name: "Calculate" }));
    expect(await screen.findByText(/Required: cost per piece of plating \(op 60\)/)).toBeInTheDocument();
    expect(api.calls.some((c) => c.path === "/calculations/piece-cost")).toBe(false);
    await user.type(screen.getByLabelText(/Secondary operations/), "12");
    await user.click(screen.getByRole("button", { name: "Calculate" }));
    expect(await screen.findByText("₹555.45")).toBeInTheDocument();
    const call = api.calls.find((c) => c.path === "/calculations/piece-cost")!;
    expect(call.auth).toBe("Bearer token-1");
    expect(call.body).toMatchObject({ material_rate_per_kg: "78.00", batch_quantity: 500, secondary_cost_per_piece: "12", overhead_pct: "12" });
    await user.click(screen.getByRole("button", { name: "Save as estimate v2" }));
    await waitFor(() => expect(getDb().estimates.filter((e) => e.rfq_id === DEMO_RFQ(1))).toHaveLength(2));
  });

  it("leaves overhead blank when the organisation has no default", async () => {
    const user = userEvent.setup();
    const me = meFor("estimator");
    me.organization!.settings = { ...me.organization!.settings, default_overhead_pct: null };
    installFakeApi(me);
    renderApp(`/rfqs/${DEMO_RFQ(1)}?tab=costing`);
    await user.click(await screen.findByRole("button", { name: "Pre-fill from RFQ data" }));
    expect(screen.getByLabelText(/Overhead/)).toHaveValue("");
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
