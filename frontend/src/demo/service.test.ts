import { beforeEach, describe, expect, it } from "vitest";

import { resetDemo } from "../test/utils";
import { DEMO_RFQ } from "./ids";
import { evaluateFeasibility } from "./rules";
import * as svc from "./service";
import { getDb } from "./store";
import type { Characteristic, Machine } from "./types";

beforeEach(resetDemo);

describe("live RFQ mirror and status preconditions", () => {
  it("syncRfq mirrors a live RFQ so demo modules can use it", async () => {
    const live = { ...getDb().rfqs[0]!, id: "99999999-0000-4000-8000-000000000001", rfq_number: "RFQ-2001" };
    svc.syncRfq(live);
    expect(getDb().rfqs.find((r) => r.id === live.id)?.rfq_number).toBe("RFQ-2001");
    svc.syncRfq({ ...live, part_name: "Renamed" });
    expect(getDb().rfqs.filter((r) => r.id === live.id)).toHaveLength(1);
  });

  it("checks the demo-module precondition for quoting (costed/approved rules are enforced by the API)", () => {
    expect(svc.statusPrecondition(DEMO_RFQ(2), "quoted")).toMatch(/Send a quotation/);
    expect(svc.statusPrecondition(DEMO_RFQ(1), "quoted")).toBeNull(); // Q-2026-0041 was sent
    expect(svc.statusPrecondition(DEMO_RFQ(3), "costed")).toBeNull();
  });
});

describe("quotations", () => {
  it("locks sent quotations and creates revisions", async () => {
    await expect(svc.updateDraftQuotation("qt1", { terms: "x", valid_until: "2027-01-01" })).rejects.toThrow(/Only draft/);
    const rev = await svc.reviseQuotation("qt1");
    expect(rev).toMatchObject({ quote_number: "Q-2026-0041", revision: 1, status: "draft" });
  });

  it("accepting a sent quotation records the decision (the RFQ status changes through the API)", async () => {
    expect((await svc.setQuotationStatus("qt1", "accepted")).status).toBe("accepted");
    await expect(svc.setQuotationStatus("qt1", "rejected")).rejects.toThrow(/Cannot change/);
  });
});

describe("process plan approval", () => {
  it("cannot approve a template plan until cycle times are entered", async () => {
    await svc.generatePlan(DEMO_RFQ(3), []);
    await expect(svc.approvePlan(DEMO_RFQ(3), "Priya Nair")).rejects.toThrow(/Enter cycle times/);
  });
});

describe("feasibility and quality rules (with live characteristics)", () => {
  /** Live demo machines (ids match backend seed-demo and the demo process plans). */
  const M = (n: number) => `70000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
  const machine = (n: number, name: string, over: Partial<Machine>): Machine => ({
    id: M(n), name, machine_type: "", make: "", model: "", max_diameter_mm: null, max_length_mm: null, travel_x_mm: null,
    travel_y_mm: null, travel_z_mm: null, achievable_tolerance_mm: "0.01", achievable_ra_um: "1.6", operations: [],
    hourly_rate: "0", is_available: true, ...over,
  });
  const MACHINES: Machine[] = [
    machine(1, "LT-1 CNC Lathe", { max_diameter_mm: 300, max_length_mm: 500, achievable_ra_um: "0.8", operations: ["turning", "facing", "boring", "drilling", "grooving", "threading"] }),
    machine(2, "LT-2 CNC Bar Lathe", { max_diameter_mm: 65, max_length_mm: 300, operations: ["turning", "facing", "boring", "drilling", "grooving", "threading"] }),
    machine(3, "VMC-1 Vertical Machining Centre", { travel_x_mm: 850, travel_y_mm: 500, travel_z_mm: 500, operations: ["milling", "drilling", "tapping", "boring"] }),
    machine(4, "CG-1 Cylindrical Grinder", { max_diameter_mm: 200, max_length_mm: 600, achievable_tolerance_mm: "0.003", achievable_ra_um: "0.2", operations: ["cylindrical_grinding"] }),
    machine(5, "BS-1 Bandsaw", { max_diameter_mm: 330, achievable_tolerance_mm: "0.5", achievable_ra_um: "25", operations: ["sawing"] }),
    machine(6, "HMC-1 Horizontal Machining Centre", { achievable_tolerance_mm: "0.008", operations: ["milling", "drilling", "tapping", "boring"], is_available: false }),
  ];
  const db = () => getDb();
  const planOf = (id: string) => db().processPlans.find((p) => p.rfq_id === id)!.operations;
  /** Engineer-confirmed values, as the live analysis API returns them after review. */
  const char = (rfqId: string, label: string, over: Partial<Characteristic>): Characteristic => ({
    id: `${rfqId}-${label}`, rfq_id: rfqId, characteristic_type: "diameter", label, nominal_value: null, unit: "mm",
    upper_tol: null, lower_tol: null, fit_code: null, text_value: null, is_critical: true, provenance: "user_confirmed",
    method: "pdf_text", source_document_id: null, page: 1, raw_text: label, confidence: 1, review_status: "confirmed",
    reviewed_by: "Priya Nair", supersedes_id: null, ...over,
  });
  const FLANGE = [
    char(DEMO_RFQ(1), "Bore", { nominal_value: "40", fit_code: "H7", upper_tol: "0.025", lower_tol: "0" }),
    char(DEMO_RFQ(1), "Bore finish", { characteristic_type: "surface_finish", nominal_value: "1.6", unit: "µm Ra" }),
  ];
  const SHAFT = [
    char(DEMO_RFQ(2), "Journal", { nominal_value: "35", fit_code: "k6", upper_tol: "0.018", lower_tol: "0.002" }),
    char(DEMO_RFQ(2), "Journal finish", { characteristic_type: "surface_finish", nominal_value: "0.4", unit: "µm Ra" }),
  ];
  const BUSH = [char(DEMO_RFQ(4), "OD", { nominal_value: "45", fit_code: "r6", upper_tol: "0.050", lower_tol: "0.034" })];

  it("flange: feasible with plating outsourced", () => {
    expect(evaluateFeasibility(DEMO_RFQ(1), planOf(DEMO_RFQ(1)), MACHINES, FLANGE, 1).verdict).toBe("feasible_with_outsourcing");
  });

  it("shaft: k6 journals pass because the grinder is in the plan", () => {
    const report = evaluateFeasibility(DEMO_RFQ(2), planOf(DEMO_RFQ(2)), MACHINES, SHAFT, 1);
    expect(report.items.find((i) => i.operation === "Tightest tolerance")).toMatchObject({ result: "ok", machines: ["CG-1 Cylindrical Grinder"] });
  });

  it("bush: r6 (0.016 band) is not achievable on the bar lathe alone", () => {
    const report = evaluateFeasibility(DEMO_RFQ(4), planOf(DEMO_RFQ(4)), MACHINES, BUSH, 1);
    expect(report.verdict).toBe("not_feasible");
    expect(report.items.find((i) => i.result === "tolerance")).toBeDefined();
  });

  it("an unavailable machine is not counted", () => {
    const machines = MACHINES.map((m) => (m.id === M(4) ? { ...m, is_available: false } : m));
    const report = evaluateFeasibility(DEMO_RFQ(2), planOf(DEMO_RFQ(2)), machines, SHAFT, 1);
    expect(report.items.find((i) => i.operation.includes("Cylindrical grinding"))?.result).toBe("no_machine");
  });

  it("quality plan ignores values an engineer hasn't reviewed", async () => {
    const pending = char(DEMO_RFQ(1), "Unreviewed", { review_status: "pending", provenance: "extracted", fit_code: "H8", nominal_value: "20" });
    const rows = await svc.generateQualityPlan(DEMO_RFQ(1), [...FLANGE, pending]);
    expect(rows.map((r) => r.characteristic)).toEqual(["Bore", "Bore finish"]);
  });
});
