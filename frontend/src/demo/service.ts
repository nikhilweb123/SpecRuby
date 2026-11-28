/**
 * Browser demo service for the modules that don't have a backend yet: documents, drawing analysis, process &
 * quality planning, feasibility, estimates, quotations, machines and materials. Accounts, organisations,
 * customers and RFQs are live (lib/backend.ts); RFQs are mirrored here with `syncRfq` so these modules can label
 * and plan against them. Nothing here changes an RFQ's status: the UI calls the API for that.
 * Money values are only stored here; they are always computed by the backend engines (lib/calculations.ts).
 */
import { evaluateFeasibility, generateQualityItems, templateOperations } from "./rules";
import { audit, fail, getDb, newId, resetDemoDb, respond, save } from "./store";
import type {
  Characteristic,
  CostInputSources,
  CostInputs,
  DocumentKind,
  Estimate,
  Machine,
  Material,
  Operation,
  PieceCostResult,
  QualityItem,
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

// ── Documents ───────────────────────────────────────────────────────────────
export const listDocuments = (rfqId: string) => respond(getDb().documents.filter((d) => d.rfq_id === rfqId));

export function addDocument(rfqId: string, file: { name: string; size: number; type: string }, kind: DocumentKind, uploadedBy: string) {
  const db = getDb();
  const rfq = rfqOf(rfqId);
  const existing = db.documents.filter((d) => d.rfq_id === rfqId && d.filename === file.name);
  const doc = { id: newId("d"), rfq_id: rfqId, kind, filename: file.name, content_type: file.type || "application/octet-stream", size_bytes: file.size, revision: existing.length + 1, uploaded_by: uploadedBy, uploaded_at: new Date().toISOString() };
  db.documents.push(doc);
  audit("upload", "document", rfq.rfq_number, `Uploaded ${file.name} (rev ${doc.revision})`);
  return respond(doc);
}

export function removeDocument(id: string) {
  const db = getDb();
  const doc = find(db.documents, id, "Document");
  db.documents = db.documents.filter((d) => d.id !== id);
  audit("delete", "document", rfqOf(doc.rfq_id).rfq_number, `Removed ${doc.filename}`);
  return respond(true);
}

// ── Drawing analysis ────────────────────────────────────────────────────────
export function getAnalysis(rfqId: string) {
  const db = getDb();
  return respond({
    run: db.analysisRuns.find((r) => r.rfq_id === rfqId) ?? null,
    characteristics: db.characteristics.filter((c) => c.rfq_id === rfqId),
    findings: db.findings.filter((f) => f.rfq_id === rfqId),
  });
}

export function confirmCharacteristic(id: string, reviewer: string) {
  const c = find(getDb().characteristics, id, "Characteristic");
  c.review_status = "confirmed";
  c.reviewed_by = reviewer;
  if (c.provenance === "extracted" || c.provenance === "inferred") c.provenance = "user_confirmed";
  audit("confirm", "characteristic", rfqOf(c.rfq_id).rfq_number, `Confirmed ${c.label}`);
  return respond(c);
}

export function rejectCharacteristic(id: string, reviewer: string) {
  const c = find(getDb().characteristics, id, "Characteristic");
  c.review_status = "rejected";
  c.reviewed_by = reviewer;
  audit("reject", "characteristic", rfqOf(c.rfq_id).rfq_number, `Rejected ${c.label}`);
  return respond(c);
}

type CharValues = Pick<Characteristic, "label" | "characteristic_type" | "nominal_value" | "unit" | "upper_tol" | "lower_tol" | "fit_code" | "text_value" | "is_critical">;

/** Corrections never overwrite: the original is kept as "corrected" and a new confirmed row supersedes it. */
export function correctCharacteristic(id: string, values: CharValues, reviewer: string) {
  const db = getDb();
  const original = find(db.characteristics, id, "Characteristic");
  original.review_status = "corrected";
  original.reviewed_by = reviewer;
  const corrected: Characteristic = { ...original, ...values, id: newId("ch"), provenance: "user_confirmed", method: "manual", confidence: 1, review_status: "confirmed", reviewed_by: reviewer, supersedes_id: original.id };
  db.characteristics.push(corrected);
  audit("correct", "characteristic", rfqOf(original.rfq_id).rfq_number, `Corrected ${original.label}`);
  return respond(corrected);
}

export function addCharacteristic(rfqId: string, values: CharValues, author: string) {
  const c: Characteristic = { ...values, id: newId("ch"), rfq_id: rfqId, provenance: "user_entered", method: "manual", source_document_id: null, page: null, raw_text: null, confidence: 1, review_status: "confirmed", reviewed_by: author, supersedes_id: null };
  getDb().characteristics.push(c);
  audit("create", "characteristic", rfqOf(rfqId).rfq_number, `Added ${c.label} manually`);
  return respond(c);
}

export function resolveFinding(id: string, status: "resolved" | "waived", note: string) {
  const f = find(getDb().findings, id, "Finding");
  f.status = status;
  f.resolution_note = note;
  audit(status, "finding", rfqOf(f.rfq_id).rfq_number, `${status === "resolved" ? "Resolved" : "Waived"}: ${f.message}`);
  return respond(f);
}

// ── Machines & materials ────────────────────────────────────────────────────
export const listMachines = () => respond(getDb().machines);
export function saveMachine(machine: Omit<Machine, "id"> & { id?: string }) {
  const db = getDb();
  if (machine.id) {
    Object.assign(find(db.machines, machine.id, "Machine"), machine);
    audit("update", "machine", machine.name, "Machine updated");
  } else {
    db.machines.push({ ...machine, id: newId("m") });
    audit("create", "machine", machine.name, "Machine added");
  }
  return respond(true);
}
export function deleteMachine(id: string) {
  const db = getDb();
  const m = find(db.machines, id, "Machine");
  if (db.processPlans.some((p) => p.operations.some((o) => o.machine_id === id))) return fail(`${m.name} is used in a process plan; mark it unavailable instead`, "IN_USE");
  db.machines = db.machines.filter((x) => x.id !== id);
  audit("delete", "machine", m.name, "Machine removed");
  return respond(true);
}

export const listMaterials = () => respond(getDb().materials);
export function saveMaterial(material: Omit<Material, "id"> & { id?: string }) {
  const db = getDb();
  if (material.id) {
    Object.assign(find(db.materials, material.id, "Material"), material);
    audit("update", "material", material.grade, "Material / rate updated");
  } else {
    db.materials.push({ ...material, id: newId("mt") });
    audit("create", "material", material.grade, "Material added");
  }
  return respond(true);
}
export function deleteMaterial(id: string) {
  const db = getDb();
  const m = find(db.materials, id, "Material");
  db.materials = db.materials.filter((x) => x.id !== id);
  audit("delete", "material", m.grade, "Material removed");
  return respond(true);
}

// ── Process planning, quality, feasibility ──────────────────────────────────
export function getPlanning(rfqId: string) {
  const db = getDb();
  return respond({
    plan: db.processPlans.find((p) => p.rfq_id === rfqId) ?? null,
    quality: db.qualityItems.filter((q) => q.rfq_id === rfqId),
    inventory: db.inventory,
  });
}

export function generatePlan(rfqId: string) {
  const db = getDb();
  const rfq = rfqOf(rfqId);
  if (db.processPlans.some((p) => p.rfq_id === rfqId)) return fail("A plan already exists for this RFQ", "CONFLICT");
  const plan = { rfq_id: rfqId, version: 1, status: "draft" as const, approved_by: null, approved_at: null, operations: templateOperations(rfq.part_family, db.machines, newId) };
  db.processPlans.push(plan);
  audit("create", "process_plan", rfq.rfq_number, `Generated ${rfq.part_family} template plan (times to be entered)`);
  return respond(plan);
}

export function savePlanOperations(rfqId: string, operations: Operation[]) {
  const db = getDb();
  const plan = db.processPlans.find((p) => p.rfq_id === rfqId);
  if (!plan) return fail("No plan for this RFQ", "NOT_FOUND");
  if (plan.status === "approved") {
    plan.version += 1;
    plan.status = "draft";
    plan.approved_by = null;
    plan.approved_at = null;
  }
  plan.operations = [...operations].sort((a, b) => a.sequence - b.sequence);
  audit("update", "process_plan", rfqOf(rfqId).rfq_number, `Plan v${plan.version} edited`);
  return respond(plan);
}

export function approvePlan(rfqId: string, approver: string) {
  const plan = getDb().processPlans.find((p) => p.rfq_id === rfqId);
  if (!plan) return fail("No plan for this RFQ", "NOT_FOUND");
  const missingTimes = plan.operations.filter((o) => !o.is_outsourced && !["inspection", "deburring"].includes(o.operation_type) && o.cycle_time_min <= 0);
  if (missingTimes.length) return fail(`Enter cycle times before approval: ${missingTimes.map((o) => o.sequence).join(", ")}`, "PRECONDITION");
  plan.status = "approved";
  plan.approved_by = approver;
  plan.approved_at = new Date().toISOString();
  audit("approve", "process_plan", rfqOf(rfqId).rfq_number, `Approved plan v${plan.version}`);
  return respond(plan);
}

export function generateQualityPlan(rfqId: string) {
  const db = getDb();
  const rows = generateQualityItems(rfqId, db.characteristics.filter((c) => c.rfq_id === rfqId), newId);
  if (rows.length === 0) return fail("No confirmed critical or toleranced characteristics to inspect yet", "PRECONDITION");
  db.qualityItems = [...db.qualityItems.filter((q) => q.rfq_id !== rfqId), ...rows];
  audit("create", "quality_plan", rfqOf(rfqId).rfq_number, `Generated ${rows.length} inspection rows`);
  return respond(rows);
}

export function saveQualityItem(item: Omit<QualityItem, "id"> & { id?: string }) {
  const db = getDb();
  if (item.id) Object.assign(find(db.qualityItems, item.id, "Inspection row"), item);
  else db.qualityItems.push({ ...item, id: newId("q") });
  audit("update", "quality_plan", rfqOf(item.rfq_id).rfq_number, `Inspection row saved: ${item.characteristic}`);
  return respond(true);
}

export function deleteQualityItem(id: string) {
  const db = getDb();
  db.qualityItems = db.qualityItems.filter((q) => q.id !== id);
  return respond(true);
}

export const getFeasibility = (rfqId: string) => {
  const reports = getDb().feasibility.filter((f) => f.rfq_id === rfqId).sort((a, b) => b.version - a.version);
  return respond(reports[0] ?? null);
};

export function runFeasibility(rfqId: string) {
  const db = getDb();
  const plan = db.processPlans.find((p) => p.rfq_id === rfqId);
  if (!plan) return fail("Create a process plan first: feasibility checks each planned operation", "PRECONDITION");
  const previous = db.feasibility.filter((f) => f.rfq_id === rfqId).length;
  const report = evaluateFeasibility(rfqId, plan.operations, db.machines, db.characteristics.filter((c) => c.rfq_id === rfqId), previous + 1);
  db.feasibility.push(report);
  audit("run", "feasibility", rfqOf(rfqId).rfq_number, `Feasibility v${report.version}: ${report.verdict}`);
  return respond(report);
}

export function approveFeasibility(rfqId: string, approver: string) {
  const report = getDb().feasibility.filter((f) => f.rfq_id === rfqId).sort((a, b) => b.version - a.version)[0];
  if (!report) return fail("No feasibility report to approve", "NOT_FOUND");
  report.status = "approved";
  report.approved_by = approver;
  audit("approve", "feasibility", rfqOf(rfqId).rfq_number, `Approved feasibility v${report.version}`);
  return respond(report);
}

// ── Estimates ───────────────────────────────────────────────────────────────
export const listEstimates = (rfqId: string) => respond(getDb().estimates.filter((e) => e.rfq_id === rfqId).sort((a, b) => b.version - a.version));

export function saveEstimate(rfqId: string, inputs: CostInputs, sources: CostInputSources, result: PieceCostResult, author: string) {
  const db = getDb();
  const version = db.estimates.filter((e) => e.rfq_id === rfqId).length + 1;
  const estimate: Estimate = { id: newId("e"), rfq_id: rfqId, version, status: "draft", inputs, input_sources: sources, result, created_by: author, created_at: new Date().toISOString(), approved_by: null };
  db.estimates.push(estimate);
  const rfq = rfqOf(rfqId);
  audit("create", "estimate", `${rfq.rfq_number} v${version}`, `Estimate saved: ₹${result.price_per_piece} per piece`);
  return respond(estimate);
}

export function approveEstimate(id: string, approver: string) {
  const db = getDb();
  const estimate = find(db.estimates, id, "Estimate");
  for (const e of db.estimates) if (e.rfq_id === estimate.rfq_id && e.status === "approved") e.status = "superseded";
  estimate.status = "approved";
  estimate.approved_by = approver;
  const rfq = rfqOf(estimate.rfq_id);
  audit("approve", "estimate", `${rfq.rfq_number} v${estimate.version}`, `Approved estimate: ₹${estimate.result.price_per_piece} per piece`);
  return respond(estimate);
}

// ── Quotations ──────────────────────────────────────────────────────────────
export const listQuotations = () => respond([...getDb().quotations].sort((a, b) => b.created_at.localeCompare(a.created_at)));
export const getQuotation = (id: string) => respond(find(getDb().quotations, id, "Quotation"));

export function createQuotation(input: { rfq_id: string; estimate_id: string; lines: QuoteLine[]; tax_pct: string; subtotal: string; tax_amount: string; grand_total: string; terms: string; valid_until: string }) {
  const db = getDb();
  const rfq = rfqOf(input.rfq_id);
  const estimate = find(db.estimates, input.estimate_id, "Estimate");
  if (estimate.status !== "approved") return fail("Quotations can only be created from an approved estimate", "PRECONDITION");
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
    pendingReview: db.characteristics.filter((c) => c.review_status === "pending").length,
    pendingApprovals:
      db.estimates.filter((e) => e.status === "draft").length +
      db.processPlans.filter((p) => p.status === "draft").length +
      db.feasibility.filter((f) => f.status === "draft").length,
    winRate: decided.length ? Math.round((won / decided.length) * 100) : null,
    decidedQuotes: decided.length,
    openFindings: db.findings.filter((f) => f.status === "open").length,
  });
}

/** Whether demo-module data satisfies the precondition for moving an RFQ to `to` (the API enforces the graph). */
export function statusPrecondition(rfqId: string, to: RfqStatus): string | null {
  const db = getDb();
  if (to === "costed" && !db.estimates.some((e) => e.rfq_id === rfqId)) return "Save a cost estimate before marking the RFQ as costed";
  if (to === "approved" && !db.estimates.some((e) => e.rfq_id === rfqId && e.status === "approved")) return "An engineer must approve an estimate first";
  if (to === "quoted" && !db.quotations.some((q) => q.rfq_id === rfqId && q.status !== "draft")) return "Send a quotation before marking the RFQ as quoted";
  return null;
}

export function getMasters() {
  const db = getDb();
  return respond({ machines: db.machines, materials: db.materials });
}
