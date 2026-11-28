import { beforeEach, describe, expect, it } from "vitest";

import { resetDemo } from "../test/utils";
import { DEMO_RFQ } from "./ids";
import { evaluateFeasibility } from "./rules";
import * as svc from "./service";
import { getDb } from "./store";

beforeEach(resetDemo);

describe("live RFQ mirror and status preconditions", () => {
  it("syncRfq mirrors a live RFQ so demo modules can use it", async () => {
    const live = { ...getDb().rfqs[0]!, id: "99999999-0000-4000-8000-000000000001", rfq_number: "RFQ-2001" };
    svc.syncRfq(live);
    expect(getDb().rfqs.find((r) => r.id === live.id)?.rfq_number).toBe("RFQ-2001");
    svc.syncRfq({ ...live, part_name: "Renamed" });
    expect(getDb().rfqs.filter((r) => r.id === live.id)).toHaveLength(1);
  });

  it("reports missing estimate / approval / sent quotation", () => {
    expect(svc.statusPrecondition(DEMO_RFQ(3), "costed")).toMatch(/Save a cost estimate/);
    expect(svc.statusPrecondition(DEMO_RFQ(1), "costed")).toBeNull();
    expect(svc.statusPrecondition(DEMO_RFQ(2), "quoted")).toMatch(/Send a quotation/);
    expect(svc.statusPrecondition(DEMO_RFQ(3), "in_analysis")).toBeNull();
  });
});

describe("drawing review provenance", () => {
  it("keeps the original when a value is corrected", async () => {
    const corrected = await svc.correctCharacteristic("ch34", { label: "Pressure ports (×4)", characteristic_type: "thread", nominal_value: null, unit: null, upper_tol: null, lower_tol: null, fit_code: null, text_value: "M18 × 1.5, full thread 14 deep", is_critical: false }, "Priya Nair");
    const original = getDb().characteristics.find((c) => c.id === "ch34")!;
    expect(original.review_status).toBe("corrected");
    expect(original.text_value).toBe("M18 × 1.5"); // never overwritten
    expect(corrected).toMatchObject({ provenance: "user_confirmed", review_status: "confirmed", supersedes_id: "ch34" });
  });

  it("confirming an extracted value marks it user-confirmed", async () => {
    const c = await svc.confirmCharacteristic("ch33", "Priya Nair");
    expect(c.provenance).toBe("user_confirmed");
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

  it("refuses quotations from unapproved estimates", async () => {
    const db = getDb();
    db.estimates.find((e) => e.id === "e2")!.status = "draft";
    await expect(svc.createQuotation({ rfq_id: DEMO_RFQ(2), estimate_id: "e2", lines: [], tax_pct: "18", subtotal: "0", tax_amount: "0", grand_total: "0", terms: "", valid_until: "2027-01-01" })).rejects.toThrow(/approved estimate/);
  });
});

describe("masters", () => {
  it("blocks deleting a machine used in a plan", async () => {
    await expect(svc.deleteMachine("m1")).rejects.toThrow(/used in a process plan/);
  });
});

describe("process plan approval", () => {
  it("cannot approve a template plan until cycle times are entered", async () => {
    await svc.generatePlan(DEMO_RFQ(3));
    await expect(svc.approvePlan(DEMO_RFQ(3), "Priya Nair")).rejects.toThrow(/Enter cycle times/);
  });
});

describe("feasibility rules", () => {
  const db = () => getDb();
  const charsOf = (id: string) => db().characteristics.filter((c) => c.rfq_id === id);
  const planOf = (id: string) => db().processPlans.find((p) => p.rfq_id === id)!.operations;

  it("flange: feasible with plating outsourced", () => {
    const report = evaluateFeasibility(DEMO_RFQ(1), planOf(DEMO_RFQ(1)), db().machines, charsOf(DEMO_RFQ(1)), 1);
    expect(report.verdict).toBe("feasible_with_outsourcing");
  });

  it("shaft: k6 journals pass because the grinder is in the plan", () => {
    const report = evaluateFeasibility(DEMO_RFQ(2), planOf(DEMO_RFQ(2)), db().machines, charsOf(DEMO_RFQ(2)), 1);
    expect(report.items.find((i) => i.operation === "Tightest tolerance")).toMatchObject({ result: "ok", machines: ["CG-1 Cylindrical Grinder"] });
  });

  it("bush: r6 (0.016 band) is not achievable on the bar lathe alone", () => {
    const report = evaluateFeasibility(DEMO_RFQ(4), planOf(DEMO_RFQ(4)), db().machines, charsOf(DEMO_RFQ(4)), 1);
    expect(report.verdict).toBe("not_feasible");
    expect(report.items.find((i) => i.result === "tolerance")).toBeDefined();
  });

  it("an unavailable machine is not counted", () => {
    const machines = db().machines.map((m) => (m.id === "m4" ? { ...m, is_available: false } : m));
    const report = evaluateFeasibility(DEMO_RFQ(2), planOf(DEMO_RFQ(2)), machines, charsOf(DEMO_RFQ(2)), 1);
    expect(report.items.find((i) => i.operation.includes("Cylindrical grinding"))?.result).toBe("no_machine");
  });
});
