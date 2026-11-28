import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { getDb } from "../demo/store";
import { renderApp, resetDemo, signInAs } from "../test/utils";

beforeEach(resetDemo);

function jsonResponse(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

describe("authentication", () => {
  it("redirects to sign-in, rejects a wrong password, then signs in", async () => {
    const user = userEvent.setup();
    renderApp("/rfqs");
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Email/), "estimator@demo.specruby.test");
    await user.type(screen.getByLabelText(/Password/), "wrong");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password");
    await user.clear(screen.getByLabelText(/Password/));
    await user.type(screen.getByLabelText(/Password/), "demo123");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "RFQs" })).toBeInTheDocument(); // returns to the page asked for
  });

  it("registers a new empty workspace", async () => {
    const user = userEvent.setup();
    renderApp("/register");
    await user.click(await screen.findByRole("button", { name: "Create workspace" }));
    expect(screen.getByText("Enter your company name")).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Company name/), "Test Turning Works");
    await user.type(screen.getByLabelText(/City/), "Nashik");
    await user.type(screen.getByLabelText(/Your full name/), "Test Owner");
    await user.type(screen.getByLabelText(/Work email/), "owner@test.example");
    await user.type(screen.getByLabelText(/^Password/), "longpassword");
    await user.type(screen.getByLabelText(/Confirm password/), "longpassword");
    await user.click(screen.getByRole("button", { name: "Create workspace" }));
    expect(await screen.findByText(/Good (morning|afternoon|evening), Test/)).toBeInTheDocument();
    expect(getDb().rfqs).toHaveLength(0);
    expect(getDb().organization.name).toBe("Test Turning Works");
  });
});

describe("role-based access", () => {
  it("hides admin navigation from a viewer and blocks direct URLs", async () => {
    await signInAs("viewer@demo.specruby.test");
    renderApp("/admin/users");
    expect(await screen.findByText("You don't have access to this page")).toBeInTheDocument();
    const nav = screen.getByRole("navigation", { name: "Main" });
    expect(within(nav).queryByText("Users & roles")).not.toBeInTheDocument();
    expect(within(nav).getByText("RFQs")).toBeInTheDocument();
  });

  it("viewer sees RFQs without create actions", async () => {
    await signInAs("viewer@demo.specruby.test");
    renderApp("/rfqs");
    expect(await screen.findByText("Coupling flange")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New RFQ" })).not.toBeInTheDocument();
  });
});

describe("RFQs", () => {
  it("validates and creates an RFQ, then opens it", async () => {
    const user = userEvent.setup();
    await signInAs("estimator@demo.specruby.test");
    renderApp("/rfqs");
    await user.click(await screen.findByRole("button", { name: "New RFQ" }));
    await user.click(screen.getByRole("button", { name: "Create RFQ" }));
    expect(screen.getByText("Choose a customer")).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText(/^Customer\*?$/), "cu-2");
    await user.type(screen.getByLabelText(/Part name/), "Valve body");
    await user.type(screen.getByLabelText(/Customer part number/), "VB-9");
    await user.type(screen.getByLabelText(/Quantities/), "100, abc");
    await user.click(screen.getByRole("button", { name: "Create RFQ" }));
    expect(screen.getByText(/Whole numbers separated by commas/)).toBeInTheDocument();
    await user.clear(screen.getByLabelText(/Quantities/));
    await user.type(screen.getByLabelText(/Quantities/), "250, 100");
    await user.type(screen.getByLabelText(/Quotation due date/), "2026-12-20");
    await user.click(screen.getByRole("button", { name: "Create RFQ" }));
    expect(await screen.findByRole("heading", { name: "RFQ-1008 · Valve body" })).toBeInTheDocument();
    expect(getDb().rfqs.find((r) => r.rfq_number === "RFQ-1008")?.quantities).toEqual([100, 250]);
  });

  it("filters the list by status via the URL", async () => {
    await signInAs("estimator@demo.specruby.test");
    renderApp("/rfqs?status=won");
    expect(await screen.findByText("Pivot bush")).toBeInTheDocument();
    expect(screen.queryByText("Coupling flange")).not.toBeInTheDocument();
  });
});

describe("drawing review", () => {
  it("engineer confirms an extracted value", async () => {
    const user = userEvent.setup();
    await signInAs("engineer@demo.specruby.test");
    renderApp("/rfqs/r3?tab=analysis");
    await user.click(await screen.findByRole("button", { name: "Confirm Spool bore" }));
    await waitFor(() => expect(getDb().characteristics.find((c) => c.id === "ch33")?.review_status).toBe("confirmed"));
    expect(await screen.findByText("5 awaiting review")).toBeInTheDocument();
  });
});

describe("costing", () => {
  it("pre-fills from RFQ data, calculates on the backend and saves a draft estimate", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse(200, {
        lines: [{ category: "material", description: "Raw material (rate × gross weight)", amount: "222.30" }],
        cost_per_piece: "483.00",
        price_per_piece: "555.45",
        batch_quantity: 500,
        batch_price: "277725.00",
        engine_version: "piece-cost/0.1",
      }),
    );
    await signInAs("estimator@demo.specruby.test");
    renderApp("/rfqs/r1?tab=costing");
    await user.click(await screen.findByRole("button", { name: "Pre-fill from RFQ data" }));
    expect(screen.getByLabelText(/Material rate/)).toHaveValue("78.00");
    expect(screen.getByLabelText(/Gross weight/)).toHaveValue("2.85");
    expect(screen.getByLabelText(/Cycle time/)).toHaveValue("0.3");
    expect(screen.getByText("Material master · EN8 (080M40) bar")).toBeInTheDocument();
    // The plan outsources plating, so a blank secondary cost blocks instead of becoming 0
    await user.click(screen.getByRole("button", { name: "Calculate" }));
    expect(await screen.findByText(/Required: cost per piece of plating \(op 60\)/)).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
    await user.type(screen.getByLabelText(/Secondary operations/), "12");
    await user.click(screen.getByRole("button", { name: "Calculate" }));
    expect(await screen.findByText("₹555.45")).toBeInTheDocument();
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(url).toBe("/api/v1/calculations/piece-cost");
    expect(JSON.parse(String((init as RequestInit).body))).toMatchObject({ material_rate_per_kg: "78.00", batch_quantity: 500, secondary_cost_per_piece: "12" });
    await user.click(screen.getByRole("button", { name: "Save as estimate v2" }));
    await waitFor(() => expect(getDb().estimates.filter((e) => e.rfq_id === "r1")).toHaveLength(2));
    expect(getDb().estimates.find((e) => e.rfq_id === "r1" && e.version === 2)?.status).toBe("draft");
  });

  it("shows the engine's missing-input list instead of assuming values", async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse(422, { error: { code: "MISSING_INPUTS", message: "Missing cost inputs", details: { missing: ["material_rate_per_kg", "gross_weight_kg"] }, request_id: "r1" } }),
    );
    await signInAs("estimator@demo.specruby.test");
    renderApp("/rfqs/r6?tab=costing");
    await user.click(await screen.findByRole("button", { name: "Calculate" }));
    expect(await screen.findByText(/The engine needs: Material rate per kg, Gross weight kg/)).toBeInTheDocument();
  });
});
