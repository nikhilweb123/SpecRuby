import { beforeEach, describe, expect, it } from "vitest";

import { resetDemo } from "../test/utils";
import { evaluateFeasibility } from "./rules";
import * as svc from "./service";
import { getDb } from "./store";

beforeEach(resetDemo);

describe("RFQ workflow rules", () => {
  it("rejects transitions that skip steps and enforces preconditions", async () => {
    await expect(svc.changeRfqStatus("r6", "quoted")).rejects.toThrow(/Cannot move from draft to quoted/);
    await svc.changeRfqStatus("r5", "in_review");
    await expect(svc.changeRfqStatus("r5", "costed")).rejects.toThrow(/Save a cost estimate/);
  });

  it("numbers new RFQs sequentially and records an audit entry", async () => {
    const rfq = await svc.createRfq({ customer_id: "cu-1", part_name: "Spacer", part_number: "SP-1", part_revision: "A", part_family: "bush", quantities: [100], due_date: "2026-12-31", notes: "" });
    expect(rfq.rfq_number).toBe("RFQ-1008");
    expect(getDb().audit[0]).toMatchObject({ action: "create", entity_label: "RFQ-1008" });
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

  it("accepting a sent quotation wins the RFQ", async () => {
    await svc.setQuotationStatus("qt1", "accepted");
    expect(getDb().rfqs.find((r) => r.id === "r1")!.status).toBe("won");
  });

  it("refuses quotations from unapproved estimates", async () => {
    const db = getDb();
    db.estimates.find((e) => e.id === "e2")!.status = "draft";
    await expect(svc.createQuotation({ rfq_id: "r2", estimate_id: "e2", lines: [], tax_pct: "18", subtotal: "0", tax_amount: "0", grand_total: "0", terms: "", valid_until: "2027-01-01" })).rejects.toThrow(/approved estimate/);
  });
});

describe("masters and users", () => {
  it("blocks deleting a machine used in a plan", async () => {
    await expect(svc.deleteMachine("m1")).rejects.toThrow(/used in a process plan/);
  });

  it("enforces the plan's user limit", async () => {
    await svc.adminSetPlan("starter"); // 3 seats; demo already has 6 active/invited
    await expect(svc.inviteUser({ email: "new@demo.specruby.test", full_name: "New Person", role: "viewer" })).rejects.toThrow(/allows 3 users/);
  });

  it("keeps at least one active owner", async () => {
    await expect(svc.updateUser("u-owner", { role: "viewer" })).rejects.toThrow(/at least one active owner/);
  });
});

describe("process plan approval", () => {
  it("cannot approve a template plan until cycle times are entered", async () => {
    await svc.generatePlan("r3");
    await expect(svc.approvePlan("r3", "Priya Nair")).rejects.toThrow(/Enter cycle times/);
  });
});

describe("feasibility rules", () => {
  const db = () => getDb();
  const charsOf = (id: string) => db().characteristics.filter((c) => c.rfq_id === id);
  const planOf = (id: string) => db().processPlans.find((p) => p.rfq_id === id)!.operations;

  it("flange: feasible with plating outsourced", () => {
    const report = evaluateFeasibility("r1", planOf("r1"), db().machines, charsOf("r1"), 1);
    expect(report.verdict).toBe("feasible_with_outsourcing");
  });

  it("shaft: k6 journals pass because the grinder is in the plan", () => {
    const report = evaluateFeasibility("r2", planOf("r2"), db().machines, charsOf("r2"), 1);
    expect(report.items.find((i) => i.operation === "Tightest tolerance")).toMatchObject({ result: "ok", machines: ["CG-1 Cylindrical Grinder"] });
  });

  it("bush: r6 (0.016 band) is not achievable on the bar lathe alone", () => {
    const report = evaluateFeasibility("r4", planOf("r4"), db().machines, charsOf("r4"), 1);
    expect(report.verdict).toBe("not_feasible");
    expect(report.items.find((i) => i.result === "tolerance")).toBeDefined();
  });

  it("an unavailable machine is not counted", () => {
    const machines = db().machines.map((m) => (m.id === "m4" ? { ...m, is_available: false } : m));
    const report = evaluateFeasibility("r2", planOf("r2"), machines, charsOf("r2"), 1);
    expect(report.items.find((i) => i.operation.includes("Cylindrical grinding"))?.result).toBe("no_machine");
  });
});
