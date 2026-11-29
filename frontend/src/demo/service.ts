/**
 * Browser demo service for the module that doesn't have a backend yet: quotations. Accounts, organisations,
 * customers, RFQs, analysis, masters, costing and engineering are live (lib/backend.ts); RFQs are mirrored here with `syncRfq` so these modules can label
 * and plan against them. Nothing here changes an RFQ's status: the UI calls the API for that.
 * Money values are only stored here; they are always computed by the backend engines (lib/calculations.ts).
 */
import { audit, fail, getDb, newId, resetDemoDb, respond, save } from "./store";
import type {
  Quotation,
  QuoteLine,
  Rfq,
  RfqStatus,
} from "./types";

const find = <T extends { id: string }>(list: T[], id: string, what: string): T => {
  const item = list.find((x) => x.id === id);
  if (!item) throw new Error(`${what} not found`);
  return item;
};
const rfqOf = (id: string) => find(getDb().rfqs, id, "RFQ (open it once so demo modules can see it)");

// ── RFQ mirror ──────────────────────────────────────────────────────────────
/** Keep a copy of a live RFQ (from the API) so demo modules can reference it. */
export function syncRfq(rfq: Rfq): void {
  const db = getDb();
  const index = db.rfqs.findIndex((r) => r.id === rfq.id);
  if (index >= 0) db.rfqs[index] = { ...rfq };
  else db.rfqs.push({ ...rfq });
  save();
}

export function resetDemo() {
  resetDemoDb();
  return respond(true);
}

// ── Quotations ──────────────────────────────────────────────────────────────
export const listQuotations = () => respond([...getDb().quotations].sort((a, b) => b.created_at.localeCompare(a.created_at)));
export const getQuotation = (id: string) => respond(find(getDb().quotations, id, "Quotation"));

/** The estimate is live (approved server-side); the caller passes its id and the priced lines. */
export function createQuotation(input: { rfq_id: string; estimate_id: string; lines: QuoteLine[]; tax_pct: string; subtotal: string; tax_amount: string; grand_total: string; terms: string; valid_until: string }) {
  const db = getDb();
  const rfq = rfqOf(input.rfq_id);
  db.sequences.quote += 1;
  const quote: Quotation = { ...input, id: newId("qt"), quote_number: `Q-${new Date().getFullYear()}-${String(db.sequences.quote).padStart(4, "0")}`, revision: 0, customer_id: rfq.customer_id, status: "draft", created_at: new Date().toISOString(), sent_at: null };
  db.quotations.push(quote);
  audit("create", "quotation", quote.quote_number, `Draft quotation for ${rfq.rfq_number}`);
  return respond(quote);
}

export function setQuotationStatus(id: string, status: Quotation["status"]) {
  const db = getDb();
  const quote = find(db.quotations, id, "Quotation");
  const allowed: Record<Quotation["status"], Quotation["status"][]> = { draft: ["sent"], sent: ["accepted", "rejected", "expired"], accepted: [], rejected: [], expired: [] };
  if (!allowed[quote.status].includes(status)) return fail(`Cannot change a ${quote.status} quotation to ${status}`, "INVALID_TRANSITION");
  quote.status = status;
  if (status === "sent") quote.sent_at = new Date().toISOString();
  audit("status", "quotation", `${quote.quote_number} R${quote.revision}`, `Quotation ${status}`);
  return respond(quote);
}

/** Sent quotations are immutable; a revision copies it into a new draft. */
export function reviseQuotation(id: string) {
  const db = getDb();
  const source = find(db.quotations, id, "Quotation");
  const revision = Math.max(...db.quotations.filter((q) => q.quote_number === source.quote_number).map((q) => q.revision)) + 1;
  const copy: Quotation = { ...structuredClone(source), id: newId("qt"), revision, status: "draft", created_at: new Date().toISOString(), sent_at: null };
  db.quotations.push(copy);
  audit("create", "quotation", `${copy.quote_number} R${revision}`, "Revision created");
  return respond(copy);
}

export function updateDraftQuotation(id: string, patch: Pick<Quotation, "terms" | "valid_until">) {
  const quote = find(getDb().quotations, id, "Quotation");
  if (quote.status !== "draft") return fail("Only draft quotations can be edited", "LOCKED");
  Object.assign(quote, patch);
  return respond(quote);
}

// ── Demo-module statistics (RFQ counts come from the API dashboard) ────────
export function getDemoStats() {
  const db = getDb();
  const decided = db.quotations.filter((q) => q.status === "accepted" || q.status === "rejected");
  const won = decided.filter((q) => q.status === "accepted").length;
  return respond({
    winRate: decided.length ? Math.round((won / decided.length) * 100) : null,
    decidedQuotes: decided.length,
  });
}

/** Demo-module precondition for `quoted` (costed/approved rules are enforced by the API). */
export function statusPrecondition(rfqId: string, to: RfqStatus): string | null {
  const db = getDb();
  if (to === "quoted" && !db.quotations.some((q) => q.rfq_id === rfqId && q.status !== "draft")) return "Send a quotation before marking the RFQ as quoted";
  return null;
}
