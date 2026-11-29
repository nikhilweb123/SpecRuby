import { beforeEach, describe, expect, it } from "vitest";

import { resetDemo } from "../test/utils";
import { DEMO_RFQ } from "./ids";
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
