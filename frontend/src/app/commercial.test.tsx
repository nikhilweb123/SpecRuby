import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { DEMO_RFQ } from "../demo/ids";
import { installFakeApi, meFor, rfq } from "../test/fakeApi";
import { renderApp, resetDemo } from "../test/utils";

beforeEach(resetDemo);

const option = (quantity: number, unit_price: string, total: string) => ({ quantity, unit_price, goods: "1.00", discount: "0.00", charges: "0.00", freight: "0.00", taxable: "1.00", tax: "0.00", total });
const TOTALS = { engine_version: "quotation/1.0", options: [option(500, "312.18", "184186.20"), option(1000, "310.68", "366602.40")], charges: [] };
const PRICING = { options: [500, 1000].map((q, i) => ({ quantity: q, unit_price: TOTALS.options[i]!.unit_price, estimate_price: TOTALS.options[i]!.unit_price, override_reason: null })), charges: [], discount_pct: "0", freight: "0", tax_pct: "18" };

function quotation(over: Record<string, unknown> = {}) {
  return {
    id: "q1", rfq_id: DEMO_RFQ(1), rfq_number: "RFQ-1001", customer_id: "c", customer_name: "Kaveri Drivetrain Systems (Demo)", quote_number: "Q-2026-0001", revision: 0, status: "draft",
    estimate_id: "e1", estimate_version: 1, estimate_is_current: true, template_id: null, template_name: "Standard (built-in)", pricing: PRICING, totals: TOTALS, headline_total: "184186.20", valid_until: "2099-12-31", terms: "Net 30",
    document: { is_draft: true, quote_number: "Q-2026-0001", revision: 0, quote_date: "2026-11-29", valid_until: "2099-12-31", rfq_number: "RFQ-1001", company: { name: "Demo", legal_name: "Demo Pvt Ltd", gstin: "", address: "", city: "Pune" }, customer: { name: "Kaveri", contact_name: "", city: "" }, part: { name: "Coupling flange", number: "FL-2290", revision: "A" }, heading: "QUOTATION", intro: "", terms: "Net 30", footer: "", signature_label: "", tax_label: "GST", accent_color: "#1f3a66", show_rfq_reference: true, discount_pct: "0", tax_pct: "18", totals: TOTALS },
    sent_at: null, sent_by_name: null, decided_at: null, accepted_quantity: null, outcome_note: "", created_by_name: "Vikram", created_at: "2026-11-29T10:00:00Z", ...over,
  };
}

function quoteApi(role: Parameters<typeof meFor>[0], quote = quotation()) {
  const api = installFakeApi(meFor(role));
  api.on("GET", "/quotations", () => [200, [quote]]);
  api.on("GET", "/quotations/q1", () => [200, quote]);
  return api;
}

describe("quotations (live API)", () => {
  it("shows price breaks as separate totals and issues only after confirmation", async () => {
    const user = userEvent.setup();
    const api = quoteApi("org_owner");
    api.on("POST", "/quotations/q1/send", () => [200, quotation({ status: "sent" })]);
    renderApp("/quotations/q1");
    expect(await screen.findByText(/not added together/)).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Price summary by quantity" });
    expect(within(table).getByText("₹1,84,186.20")).toBeInTheDocument();
    expect(within(table).getByText("₹3,66,602.40")).toBeInTheDocument();
    expect(screen.queryByText("₹5,50,788.60")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Issue to customer" }));
    expect(api.calls.some((c) => c.path === "/quotations/q1/send")).toBe(false);
    await user.click(screen.getByRole("button", { name: "Issue and lock" }));
    await waitFor(() => expect(api.calls.some((c) => c.path === "/quotations/q1/send")).toBe(true));
  });

  it("estimators can edit a draft but not issue it; viewers can only download", async () => {
    quoteApi("estimator");
    const first = renderApp("/quotations/q1");
    expect(await screen.findByRole("button", { name: "Edit draft" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Issue to customer" })).not.toBeInTheDocument();
    first.unmount();
    resetDemo();
    quoteApi("viewer");
    renderApp("/quotations/q1");
    expect(await screen.findByRole("button", { name: "PDF" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit draft" })).not.toBeInTheDocument();
  });

  it("requires the accepted quantity when there are price breaks", async () => {
    const user = userEvent.setup();
    const api = quoteApi("estimator", quotation({ status: "sent" }));
    api.on("POST", "/quotations/q1/outcome", () => [200, quotation({ status: "accepted" })]);
    renderApp("/quotations/q1");
    await user.click(await screen.findByRole("button", { name: "Accepted" }));
    const dialog = screen.getByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Confirm" }));
    expect(within(dialog).getByText("Choose the quantity the customer ordered")).toBeInTheDocument();
    await user.selectOptions(within(dialog).getByLabelText(/Accepted quantity/), "1000");
    await user.click(within(dialog).getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(api.calls.find((c) => c.path === "/quotations/q1/outcome")?.body).toEqual({ outcome: "accepted", accepted_quantity: 1000, note: "" }));
  });

  it("creates a draft from server-calculated totals, never sending its own prices", async () => {
    const user = userEvent.setup();
    const api = installFakeApi(meFor("estimator"));
    api.on("GET", `/rfqs/${DEMO_RFQ(1)}`, () => [200, rfq(1, { status: "approved" })]);
    api.on("GET", "/quotations", () => [200, []]);
    api.on("GET", "/quotation-templates", () => [200, []]);
    api.on("GET", /\/estimates$/, () => [200, [{ id: "e1", version: 1, status: "approved", approved_by_name: "Priya", result: { results: [{ quantity: 500, price_per_piece: "312.18" }] } }]]);
    api.on("POST", /\/quotations\/preview$/, () => [200, { pricing: PRICING, totals: TOTALS, valid_until: "2099-12-31", terms: "", template_id: null, template_name: "Standard (built-in)" }]);
    api.on("POST", /\/quotations$/, () => [201, quotation()]);
    renderApp(`/rfqs/${DEMO_RFQ(1)}?tab=quotation`);
    const create = await screen.findByRole("button", { name: "Create draft quotation" });
    expect(create).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Calculate totals" }));
    await waitFor(() => expect(create).toBeEnabled());
    // any change invalidates the calculated totals
    await user.type(screen.getByLabelText("Override price at 500"), "300");
    expect(create).toBeDisabled();
    expect(screen.getByText(/needs an amount .* and a reason/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Override reason at 500"), "Annual contract");
    await user.click(screen.getByRole("button", { name: "Calculate totals" }));
    await waitFor(() => expect(create).toBeEnabled());
    await user.click(create);
    await waitFor(() => expect(api.calls.some((c) => c.method === "POST" && c.path.endsWith("/quotations"))).toBe(true));
    const body = api.calls.find((c) => c.method === "POST" && c.path.endsWith("/quotations"))!.body as Record<string, unknown>;
    expect(body).toMatchObject({ estimate_id: "e1", quantities: [500], price_overrides: [{ quantity: 500, unit_price: "300", reason: "Annual contract" }], tax_pct: null, terms: null });
    expect(body).not.toHaveProperty("totals");
  });
});

const ASSEMBLY = {
  id: "a1", assembly_number: "ASM-1", revision: "A", name: "Pump unit", rfq_id: null, notes: "", operations: [], other_costs: [], overhead_pct: "10", profit_pct: "20", edit_version: 3, updated_at: "2026-11-29T10:00:00Z", latest_estimate: null,
  items: [{ key: "1", parent_key: null, part_name: "Cover", part_number: "", quantity: 2, cost_source: "known_cost", known_unit_cost: null, cost_note: "", estimate_id: null, estimate_quantity: null }],
};

describe("assemblies", () => {
  function assemblyApi(items = ASSEMBLY.items) {
    const api = installFakeApi(meFor("estimator"));
    api.on("GET", "/assemblies/a1", () => [200, { ...ASSEMBLY, items }]);
    api.on("GET", "/assemblies/linkable-estimates", () => [200, []]);
    api.on("GET", "/assemblies/a1/estimates", () => [200, []]);
    return api;
  }

  it("shows which child costs are missing instead of a total", async () => {
    const user = userEvent.setup();
    const api = assemblyApi();
    api.on("POST", "/assemblies/a1/estimates/preview", () => [422, { error: { code: "MISSING_CHILD_COSTS", message: "Cost missing for: Cover", details: { parts: ["Cover"] }, request_id: "r" } }]);
    renderApp("/assemblies/a1");
    await user.click(await screen.findByRole("button", { name: "Calculate" }));
    expect(await screen.findByText("Cost missing for: Cover")).toBeInTheDocument();
    expect(screen.queryByText("Price per assembly")).not.toBeInTheDocument();
  });

  it("saves with the edit version, keeps blank costs blank and blocks costing while unsaved", async () => {
    const user = userEvent.setup();
    const api = assemblyApi();
    api.on("PUT", "/assemblies/a1", () => [200, { ...ASSEMBLY, edit_version: 4 }]);
    renderApp("/assemblies/a1");
    const quantity = await screen.findByLabelText("Quantity, row 1");
    await user.clear(quantity);
    await user.type(quantity, "3");
    expect(screen.getByRole("button", { name: "Calculate" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Save BOM" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "PUT")).toBe(true));
    const body = api.calls.find((c) => c.method === "PUT")!.body as { edit_version: number; items: { quantity: number; known_unit_cost: unknown }[] };
    expect(body.edit_version).toBe(3);
    expect(body.items[0]).toMatchObject({ quantity: 3, known_unit_cost: null });
  });

  it("stops adding rows at 50", async () => {
    assemblyApi(Array.from({ length: 50 }, (_, i) => ({ ...ASSEMBLY.items[0]!, key: String(i + 1), part_name: `P${i + 1}` })));
    renderApp("/assemblies/a1");
    expect(await screen.findByRole("button", { name: "Add BOM row" })).toBeDisabled();
  }, 120_000);
});

describe("reports and benchmarks", () => {
  it("shows server report figures and flags demo benchmark data", async () => {
    const api = installFakeApi(meFor("viewer"));
    api.on("GET", "/reports/win-loss", () => [200, { summary: { quoted: 3, win_rate_pct: "50.00", quoted_value: "552558.60", won_value: "184186.20" }, rows: [] }]);
    const view = renderApp("/reports");
    expect(await screen.findByText("50.00%")).toBeInTheDocument();
    expect(screen.getByText("₹5,52,558.60")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Export CSV" })).not.toBeInTheDocument(); // nothing to export
    view.unmount();

    api.on("GET", "/benchmarks/datasets", () => [200, [{ id: "d1", name: "Demo 2026", source: "Synthetic", collected_on: "2026-10-01", is_demo: true, status: "published", row_count: 0 }]]);
    api.on("GET", "/benchmarks/datasets/d1/cities", () => [200, []]);
    api.on("GET", "/benchmarks/datasets/d1/rates", () => [200, []]);
    renderApp("/benchmarks");
    expect(await screen.findByText("Demo data")).toBeInTheDocument();
  });
});
