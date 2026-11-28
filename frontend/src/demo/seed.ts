/**
 * DEMO DATA. Ids match the backend demo seed (backend/app/cli.py `seed-demo`) so browser-only modules attach to the
 * real RFQs and customers.
 * Every organisation, customer, person, rate and drawing below is fictional and exists only to
 * demonstrate the UI. Rates are illustrative, not market data. Cost breakdowns and quotation totals were
 * produced by the backend Decimal engines (engines/costing, engines/quotation), not typed by hand.
 */
import type { DemoDb, PieceCostResult } from "./types";

export const DEMO_DB_VERSION = 5;
export const DEMO_PASSWORD = "demo123";

function daysAgo(now: Date, days: number, hour = 10): string {
  const d = new Date(now);
  d.setDate(d.getDate() - days);
  d.setHours(hour, 15, 0, 0);
  return d.toISOString();
}
function daysAhead(now: Date, days: number): string {
  return daysAgo(now, -days).slice(0, 10);
}

const FLANGE_RESULT: PieceCostResult = {
  lines: [
    { category: "material", description: "Raw material (rate × gross weight)", amount: "222.30" },
    { category: "machining", description: "Machining (machine rate × cycle time)", amount: "195.00" },
    { category: "setup", description: "Setup amortised over batch", amount: "1.95" },
    { category: "secondary", description: "Secondary operations", amount: "12.00" },
    { category: "overhead", description: "Overhead 12%", amount: "51.75" },
    { category: "margin", description: "Margin 15%", amount: "72.45" },
  ],
  cost_per_piece: "483.00",
  price_per_piece: "555.45",
  batch_quantity: 500,
  batch_price: "277725.00",
  engine_version: "piece-cost/0.1",
};

const SHAFT_RESULT: PieceCostResult = {
  lines: [
    { category: "material", description: "Raw material (rate × gross weight)", amount: "403.20" },
    { category: "machining", description: "Machining (machine rate × cycle time)", amount: "324.00" },
    { category: "setup", description: "Setup amortised over batch", amount: "1.44" },
    { category: "secondary", description: "Secondary operations", amount: "85.00" },
    { category: "overhead", description: "Overhead 12%", amount: "97.64" },
    { category: "margin", description: "Margin 14%", amount: "127.58" },
  ],
  cost_per_piece: "911.28",
  price_per_piece: "1038.86",
  batch_quantity: 1000,
  batch_price: "1038860.00",
  engine_version: "piece-cost/0.1",
};

const BUSH_RESULT: PieceCostResult = {
  lines: [
    { category: "material", description: "Raw material (rate × gross weight)", amount: "319.20" },
    { category: "machining", description: "Machining (machine rate × cycle time)", amount: "78.00" },
    { category: "setup", description: "Setup amortised over batch", amount: "0.33" },
    { category: "secondary", description: "Secondary operations", amount: "0.00" },
    { category: "overhead", description: "Overhead 10%", amount: "39.75" },
    { category: "margin", description: "Margin 15%", amount: "65.59" },
  ],
  cost_per_piece: "437.28",
  price_per_piece: "502.87",
  batch_quantity: 2000,
  batch_price: "1005740.00",
  engine_version: "piece-cost/0.1",
};

const TERMS =
  "Prices ex-works, packing included. Payment 45 days from invoice. Delivery 4–5 weeks from PO and drawing sign-off. " +
  "Raw material prices valid for the quotation period only.";

export function buildSeed(now = new Date()): DemoDb {
  const ago = (d: number, h?: number) => daysAgo(now, d, h);
  return {
    version: DEMO_DB_VERSION,
    organization: {
      id: "40000000-0000-4000-8000-000000000001",
      name: "Demo Precision Components (Demo)",
      legal_name: "Demo Precision Components Pvt Ltd",
      gstin: "27AAACD0000D1Z0",
      address: "Plot 00, Demo Industrial Area",
      city: "Pune",
      currency: "INR",
      gst_pct: "18",
      plan_code: "growth",
      quote_terms: TERMS,
      quote_validity_days: 30,
      default_overhead_pct: "12",
      default_margin_pct: "15",
    },
    plans: [
      { code: "starter", name: "Starter", monthly_credits: 200, max_users: 3, price_per_month: "4999.00" },
      { code: "growth", name: "Growth", monthly_credits: 500, max_users: 10, price_per_month: "12999.00" },
      { code: "enterprise", name: "Enterprise", monthly_credits: 2000, max_users: 50, price_per_month: "39999.00" },
    ],
    users: [
      { id: "30000000-0000-4000-8000-000000000001", email: "owner@demo.example.com", full_name: "Asha Menon", role: "org_owner", status: "active", password: DEMO_PASSWORD, last_login_at: ago(0, 9) },
      { id: "30000000-0000-4000-8000-000000000002", email: "admin@demo.example.com", full_name: "Rahul Iyer", role: "org_admin", status: "active", password: DEMO_PASSWORD, last_login_at: ago(1) },
      { id: "30000000-0000-4000-8000-000000000003", email: "engineer@demo.example.com", full_name: "Priya Nair", role: "engineer", status: "active", password: DEMO_PASSWORD, last_login_at: ago(0, 11) },
      { id: "30000000-0000-4000-8000-000000000004", email: "estimator@demo.example.com", full_name: "Vikram Desai", role: "estimator", status: "active", password: DEMO_PASSWORD, last_login_at: ago(0, 8) },
      { id: "30000000-0000-4000-8000-000000000005", email: "viewer@demo.example.com", full_name: "Neha Joshi", role: "viewer", status: "active", password: DEMO_PASSWORD, last_login_at: ago(6) },
      { id: "30000000-0000-4000-8000-000000000006", email: "platform@demo.example.com", full_name: "SpecRuby Support", role: "platform_admin", status: "active", password: DEMO_PASSWORD, last_login_at: ago(3) },
      { id: "30000000-0000-4000-8000-000000000007", email: "suresh@demo.example.com", full_name: "Suresh Pillai", role: "estimator", status: "invited", password: DEMO_PASSWORD, last_login_at: null },
    ],
    credits: [
      { id: "c1", delta: 500, reason: "plan_grant", note: "Growth plan – monthly credits", created_at: ago(27) },
      { id: "c2", delta: 50, reason: "referral", note: "Referral: Demo Forge Works activated", created_at: ago(20) },
      { id: "c3", delta: -10, reason: "analysis", note: "Drawing analysis – RFQ-1001", created_at: ago(18) },
      { id: "c4", delta: -10, reason: "analysis", note: "Drawing analysis – RFQ-1004", created_at: ago(16) },
      { id: "c5", delta: -10, reason: "analysis", note: "Drawing analysis – RFQ-1002", created_at: ago(9) },
      { id: "c6", delta: 200, reason: "purchase", note: "Credit pack (200)", created_at: ago(7) },
      { id: "c7", delta: -10, reason: "analysis", note: "Drawing analysis – RFQ-1003", created_at: ago(2) },
    ],
    customers: [
      { id: "10000000-0000-4000-8000-000000000001", name: "Kaveri Drivetrain Systems (Demo)", code: "KDS", city: "Chennai", is_premium: true, contact_name: "R. Subramanian", contact_email: "purchase@kaveri-demo.example.com" },
      { id: "10000000-0000-4000-8000-000000000002", name: "Sahyadri Hydraulics (Demo)", code: "SHY", city: "Pune", is_premium: false, contact_name: "M. Kulkarni", contact_email: "rfq@sahyadri-demo.example.com" },
      { id: "10000000-0000-4000-8000-000000000003", name: "Narmada Agro Equipment (Demo)", code: "NAE", city: "Indore", is_premium: false, contact_name: "A. Verma", contact_email: "sourcing@narmada-demo.example.com" },
      { id: "10000000-0000-4000-8000-000000000004", name: "Vindhya Pumps & Valves (Demo)", code: "VPV", city: "Coimbatore", is_premium: true, contact_name: "K. Raman", contact_email: "buyers@vindhya-demo.example.com" },
    ],
    rfqs: [
      { id: "20000000-0000-4000-8000-000000000001", rfq_number: "RFQ-1001", customer_id: "10000000-0000-4000-8000-000000000001", part_name: "Coupling flange", part_number: "FL-2290", part_revision: "C", part_family: "flange", quantities: [500], due_date: daysAhead(now, -10), status: "quoted", notes: "Annual volume ~6,000. Zinc plating per customer standard QS-114.", assigned_to: "30000000-0000-4000-8000-000000000004", created_at: ago(19), updated_at: ago(12) },
      { id: "20000000-0000-4000-8000-000000000002", rfq_number: "RFQ-1002", customer_id: "10000000-0000-4000-8000-000000000001", part_name: "Output drive shaft", part_number: "DS-4410", part_revision: "B", part_family: "shaft", quantities: [1000, 2500], due_date: daysAhead(now, 4), status: "approved", notes: "Case carburised journals. Customer asked for PPAP level 3.", assigned_to: "30000000-0000-4000-8000-000000000004", created_at: ago(10), updated_at: ago(3) },
      { id: "20000000-0000-4000-8000-000000000003", rfq_number: "RFQ-1003", customer_id: "10000000-0000-4000-8000-000000000002", part_name: "Hydraulic manifold block", part_number: "HM-118", part_revision: "A", part_family: "housing", quantities: [200], due_date: daysAhead(now, 9), status: "in_review", notes: "Drawing received as a scan. Several callouts are hard to read.", assigned_to: "30000000-0000-4000-8000-000000000003", created_at: ago(3), updated_at: ago(2) },
      { id: "20000000-0000-4000-8000-000000000004", rfq_number: "RFQ-1004", customer_id: "10000000-0000-4000-8000-000000000003", part_name: "Pivot bush", part_number: "BU-77", part_revision: "D", part_family: "bush", quantities: [2000], due_date: daysAhead(now, -14), status: "won", notes: "Repeat part, previous supplier closed.", assigned_to: "30000000-0000-4000-8000-000000000004", created_at: ago(17), updated_at: ago(8) },
      { id: "20000000-0000-4000-8000-000000000005", rfq_number: "RFQ-1005", customer_id: "10000000-0000-4000-8000-000000000004", part_name: "Motor mounting bracket", part_number: "BR-305", part_revision: "A", part_family: "bracket", quantities: [300, 1000], due_date: daysAhead(now, 12), status: "in_analysis", notes: "", assigned_to: "30000000-0000-4000-8000-000000000003", created_at: ago(1), updated_at: ago(1) },
      { id: "20000000-0000-4000-8000-000000000006", rfq_number: "RFQ-1006", customer_id: "10000000-0000-4000-8000-000000000004", part_name: "Impeller housing cover", part_number: "IH-020", part_revision: "B", part_family: "housing", quantities: [150], due_date: daysAhead(now, 20), status: "draft", notes: "Waiting for drawings from customer.", assigned_to: null, created_at: ago(0, 9), updated_at: ago(0, 9) },
      { id: "20000000-0000-4000-8000-000000000007", rfq_number: "RFQ-1007", customer_id: "10000000-0000-4000-8000-000000000003", part_name: "Gearbox spacer", part_number: "SP-12", part_revision: "A", part_family: "other", quantities: [5000], due_date: daysAhead(now, -25), status: "cancelled", notes: "Customer withdrew the enquiry.", assigned_to: null, created_at: ago(26), updated_at: ago(24) },
    ],
    documents: [
      { id: "d1", rfq_id: "20000000-0000-4000-8000-000000000001", kind: "drawing_pdf", filename: "FL-2290_RevC.pdf", content_type: "application/pdf", size_bytes: 421_888, revision: 1, uploaded_by: "Vikram Desai", uploaded_at: ago(19) },
      { id: "d2", rfq_id: "20000000-0000-4000-8000-000000000001", kind: "customer_standard", filename: "KDS_QS-114_Zinc_Plating.pdf", content_type: "application/pdf", size_bytes: 188_416, revision: 1, uploaded_by: "Vikram Desai", uploaded_at: ago(19) },
      { id: "d3", rfq_id: "20000000-0000-4000-8000-000000000002", kind: "drawing_pdf", filename: "DS-4410_RevB.pdf", content_type: "application/pdf", size_bytes: 512_000, revision: 1, uploaded_by: "Vikram Desai", uploaded_at: ago(10) },
      { id: "d4", rfq_id: "20000000-0000-4000-8000-000000000002", kind: "step_model", filename: "DS-4410_RevB.step", content_type: "model/step", size_bytes: 2_310_144, revision: 1, uploaded_by: "Vikram Desai", uploaded_at: ago(10) },
      { id: "d5", rfq_id: "20000000-0000-4000-8000-000000000003", kind: "drawing_pdf", filename: "HM-118_scan.pdf", content_type: "application/pdf", size_bytes: 3_145_728, revision: 1, uploaded_by: "Priya Nair", uploaded_at: ago(3) },
      { id: "d6", rfq_id: "20000000-0000-4000-8000-000000000003", kind: "customer_standard", filename: "SHY_Port_Standard_HS-07.pdf", content_type: "application/pdf", size_bytes: 266_240, revision: 1, uploaded_by: "Priya Nair", uploaded_at: ago(3) },
      { id: "d7", rfq_id: "20000000-0000-4000-8000-000000000004", kind: "drawing_pdf", filename: "BU-77_RevD.pdf", content_type: "application/pdf", size_bytes: 198_656, revision: 1, uploaded_by: "Vikram Desai", uploaded_at: ago(17) },
      { id: "d8", rfq_id: "20000000-0000-4000-8000-000000000005", kind: "drawing_pdf", filename: "BR-305_RevA.pdf", content_type: "application/pdf", size_bytes: 356_352, revision: 1, uploaded_by: "Priya Nair", uploaded_at: ago(1) },
      { id: "d9", rfq_id: "20000000-0000-4000-8000-000000000005", kind: "dxf", filename: "BR-305_RevA.dxf", content_type: "application/dxf", size_bytes: 94_208, revision: 1, uploaded_by: "Priya Nair", uploaded_at: ago(1) },
    ],
    characteristics: [
      // RFQ-1001 flange – reviewed and confirmed
      { id: "ch1", rfq_id: "20000000-0000-4000-8000-000000000001", characteristic_type: "material", label: "Material", nominal_value: null, unit: null, upper_tol: null, lower_tol: null, fit_code: null, text_value: "EN8 (080M40)", is_critical: true, provenance: "user_confirmed", method: "pdf_text", source_document_id: "d1", page: 1, raw_text: "MATL: EN8 (080M40)", confidence: 0.97, review_status: "confirmed", reviewed_by: "Priya Nair", supersedes_id: null },
      { id: "ch2", rfq_id: "20000000-0000-4000-8000-000000000001", characteristic_type: "diameter", label: "Outside diameter", nominal_value: "114", unit: "mm", upper_tol: "0.1", lower_tol: "-0.1", fit_code: null, text_value: null, is_critical: false, provenance: "user_confirmed", method: "pdf_text", source_document_id: "d1", page: 1, raw_text: "Ø114 ±0.1", confidence: 0.98, review_status: "confirmed", reviewed_by: "Priya Nair", supersedes_id: null },
      { id: "ch3", rfq_id: "20000000-0000-4000-8000-000000000001", characteristic_type: "diameter", label: "Bore", nominal_value: "40", unit: "mm", upper_tol: "0.025", lower_tol: "0", fit_code: "H7", text_value: null, is_critical: true, provenance: "user_confirmed", method: "pdf_text", source_document_id: "d1", page: 1, raw_text: "Ø40 H7", confidence: 0.96, review_status: "confirmed", reviewed_by: "Priya Nair", supersedes_id: null },
      { id: "ch4", rfq_id: "20000000-0000-4000-8000-000000000001", characteristic_type: "linear_dim", label: "Flange thickness", nominal_value: "28", unit: "mm", upper_tol: "0.05", lower_tol: "-0.05", fit_code: null, text_value: null, is_critical: false, provenance: "user_confirmed", method: "pdf_text", source_document_id: "d1", page: 1, raw_text: "28 ±0.05", confidence: 0.95, review_status: "confirmed", reviewed_by: "Priya Nair", supersedes_id: null },
      { id: "ch5", rfq_id: "20000000-0000-4000-8000-000000000001", characteristic_type: "note", label: "Bolt holes", nominal_value: null, unit: null, upper_tol: null, lower_tol: null, fit_code: null, text_value: "4 × Ø11 thru, equi-spaced on PCD Ø90", is_critical: false, provenance: "user_confirmed", method: "pdf_text", source_document_id: "d1", page: 1, raw_text: "4X Ø11 THRU EQ SP ON PCD Ø90", confidence: 0.93, review_status: "confirmed", reviewed_by: "Priya Nair", supersedes_id: null },
      { id: "ch6", rfq_id: "20000000-0000-4000-8000-000000000001", characteristic_type: "surface_finish", label: "Bore surface finish", nominal_value: "1.6", unit: "µm Ra", upper_tol: null, lower_tol: null, fit_code: null, text_value: null, is_critical: false, provenance: "user_confirmed", method: "pdf_text", source_document_id: "d1", page: 1, raw_text: "Ra 1.6", confidence: 0.94, review_status: "confirmed", reviewed_by: "Priya Nair", supersedes_id: null },
      { id: "ch7", rfq_id: "20000000-0000-4000-8000-000000000001", characteristic_type: "coating", label: "Coating", nominal_value: null, unit: null, upper_tol: null, lower_tol: null, fit_code: null, text_value: "Zinc plating 8–12 µm, yellow passivation (KDS QS-114)", is_critical: false, provenance: "user_confirmed", method: "pdf_text", source_document_id: "d2", page: 2, raw_text: "Zn 8-12µm + yellow passivation", confidence: 0.9, review_status: "confirmed", reviewed_by: "Priya Nair", supersedes_id: null },
      { id: "ch8", rfq_id: "20000000-0000-4000-8000-000000000001", characteristic_type: "mass", label: "Gross weight (bar stock Ø118 × 33.2)", nominal_value: "2.85", unit: "kg", upper_tol: null, lower_tol: null, fit_code: null, text_value: null, is_critical: false, provenance: "calculated", method: "rule", source_document_id: null, page: null, raw_text: "π × 59² × 33.2 mm³ × 7850 kg/m³", confidence: 1, review_status: "confirmed", reviewed_by: "Priya Nair", supersedes_id: null },
      // RFQ-1002 shaft
      { id: "ch20", rfq_id: "20000000-0000-4000-8000-000000000002", characteristic_type: "material", label: "Material", nominal_value: null, unit: null, upper_tol: null, lower_tol: null, fit_code: null, text_value: "20MnCr5, case carburised", is_critical: true, provenance: "user_confirmed", method: "pdf_text", source_document_id: "d3", page: 1, raw_text: "20MnCr5 CASE CARB.", confidence: 0.96, review_status: "confirmed", reviewed_by: "Priya Nair", supersedes_id: null },
      { id: "ch21", rfq_id: "20000000-0000-4000-8000-000000000002", characteristic_type: "diameter", label: "Bearing journal", nominal_value: "35", unit: "mm", upper_tol: "0.018", lower_tol: "0.002", fit_code: "k6", text_value: null, is_critical: true, provenance: "user_confirmed", method: "pdf_text", source_document_id: "d3", page: 1, raw_text: "Ø35 k6", confidence: 0.95, review_status: "confirmed", reviewed_by: "Priya Nair", supersedes_id: null },
      { id: "ch22", rfq_id: "20000000-0000-4000-8000-000000000002", characteristic_type: "envelope", label: "Overall length", nominal_value: "420", unit: "mm", upper_tol: "0.2", lower_tol: "-0.2", fit_code: null, text_value: null, is_critical: false, provenance: "user_confirmed", method: "step", source_document_id: "d4", page: null, raw_text: "Bounding box 420.0 × Ø48.0", confidence: 0.99, review_status: "confirmed", reviewed_by: "Priya Nair", supersedes_id: null },
      { id: "ch23", rfq_id: "20000000-0000-4000-8000-000000000002", characteristic_type: "hardness", label: "Surface hardness", nominal_value: null, unit: null, upper_tol: null, lower_tol: null, fit_code: null, text_value: "58–62 HRC, case depth 0.8–1.2 mm", is_critical: true, provenance: "user_confirmed", method: "pdf_text", source_document_id: "d3", page: 1, raw_text: "58-62 HRC ECD 0.8-1.2", confidence: 0.91, review_status: "confirmed", reviewed_by: "Priya Nair", supersedes_id: null },
      { id: "ch24", rfq_id: "20000000-0000-4000-8000-000000000002", characteristic_type: "surface_finish", label: "Journal finish", nominal_value: "0.4", unit: "µm Ra", upper_tol: null, lower_tol: null, fit_code: null, text_value: null, is_critical: true, provenance: "user_confirmed", method: "pdf_text", source_document_id: "d3", page: 1, raw_text: "Ra 0.4", confidence: 0.92, review_status: "confirmed", reviewed_by: "Priya Nair", supersedes_id: null },
      { id: "ch25", rfq_id: "20000000-0000-4000-8000-000000000002", characteristic_type: "mass", label: "Gross weight (forged preform)", nominal_value: "4.2", unit: "kg", upper_tol: null, lower_tol: null, fit_code: null, text_value: null, is_critical: false, provenance: "user_confirmed", method: "pdf_text", source_document_id: "d3", page: 1, raw_text: "NOTE 5: FORGED PREFORM WT 4.2 KG", confidence: 0.93, review_status: "confirmed", reviewed_by: "Priya Nair", supersedes_id: null },
      // RFQ-1003 manifold – awaiting review (scanned drawing, OCR)
      { id: "ch30", rfq_id: "20000000-0000-4000-8000-000000000003", characteristic_type: "material", label: "Material (title block)", nominal_value: null, unit: null, upper_tol: null, lower_tol: null, fit_code: null, text_value: "AL 6061-T6", is_critical: true, provenance: "extracted", method: "ocr", source_document_id: "d5", page: 1, raw_text: "AL 6061-T6", confidence: 0.88, review_status: "pending", reviewed_by: null, supersedes_id: null },
      { id: "ch31", rfq_id: "20000000-0000-4000-8000-000000000003", characteristic_type: "material", label: "Material (notes)", nominal_value: null, unit: null, upper_tol: null, lower_tol: null, fit_code: null, text_value: "EN AW-6082", is_critical: true, provenance: "extracted", method: "ocr", source_document_id: "d5", page: 1, raw_text: "NOTE 3: MATERIAL EN AW-6082", confidence: 0.79, review_status: "pending", reviewed_by: null, supersedes_id: null },
      { id: "ch32", rfq_id: "20000000-0000-4000-8000-000000000003", characteristic_type: "envelope", label: "Block size", nominal_value: "120 × 80 × 60", unit: "mm", upper_tol: null, lower_tol: null, fit_code: null, text_value: null, is_critical: false, provenance: "extracted", method: "ocr", source_document_id: "d5", page: 1, raw_text: "120 x 80 x 60", confidence: 0.82, review_status: "pending", reviewed_by: null, supersedes_id: null },
      { id: "ch33", rfq_id: "20000000-0000-4000-8000-000000000003", characteristic_type: "diameter", label: "Spool bore", nominal_value: "20", unit: "mm", upper_tol: "0.033", lower_tol: "0", fit_code: "H8", text_value: null, is_critical: true, provenance: "extracted", method: "ocr", source_document_id: "d5", page: 1, raw_text: "Ø20 H8", confidence: 0.71, review_status: "pending", reviewed_by: null, supersedes_id: null },
      { id: "ch34", rfq_id: "20000000-0000-4000-8000-000000000003", characteristic_type: "thread", label: "Pressure ports (×4)", nominal_value: null, unit: null, upper_tol: null, lower_tol: null, fit_code: null, text_value: "M18 × 1.5", is_critical: false, provenance: "extracted", method: "ocr", source_document_id: "d5", page: 1, raw_text: "4X M18x1.S", confidence: 0.64, review_status: "pending", reviewed_by: null, supersedes_id: null },
      { id: "ch35", rfq_id: "20000000-0000-4000-8000-000000000003", characteristic_type: "gdt", label: "Bore perpendicularity", nominal_value: "0.02", unit: "mm", upper_tol: null, lower_tol: null, fit_code: null, text_value: "⊥ 0.02 to datum A", is_critical: true, provenance: "inferred", method: "llm", source_document_id: "d5", page: 1, raw_text: "[⊥|0.02|A] (frame partly illegible)", confidence: 0.55, review_status: "pending", reviewed_by: null, supersedes_id: null },
      // RFQ-1004 bush
      { id: "ch40", rfq_id: "20000000-0000-4000-8000-000000000004", characteristic_type: "material", label: "Material", nominal_value: null, unit: null, upper_tol: null, lower_tol: null, fit_code: null, text_value: "CuSn12 (cast bronze tube)", is_critical: true, provenance: "user_confirmed", method: "pdf_text", source_document_id: "d7", page: 1, raw_text: "CuSn12", confidence: 0.97, review_status: "confirmed", reviewed_by: "Priya Nair", supersedes_id: null },
      { id: "ch41", rfq_id: "20000000-0000-4000-8000-000000000004", characteristic_type: "diameter", label: "Outside diameter", nominal_value: "45", unit: "mm", upper_tol: "0.050", lower_tol: "0.034", fit_code: "20000000-0000-4000-8000-000000000006", text_value: null, is_critical: true, provenance: "user_confirmed", method: "pdf_text", source_document_id: "d7", page: 1, raw_text: "Ø45 r6", confidence: 0.95, review_status: "confirmed", reviewed_by: "Priya Nair", supersedes_id: null },
      { id: "ch42", rfq_id: "20000000-0000-4000-8000-000000000004", characteristic_type: "diameter", label: "Inside diameter", nominal_value: "35", unit: "mm", upper_tol: "0.025", lower_tol: "0", fit_code: "H7", text_value: null, is_critical: true, provenance: "user_confirmed", method: "pdf_text", source_document_id: "d7", page: 1, raw_text: "Ø35 H7", confidence: 0.96, review_status: "confirmed", reviewed_by: "Priya Nair", supersedes_id: null },
      { id: "ch43", rfq_id: "20000000-0000-4000-8000-000000000004", characteristic_type: "mass", label: "Gross weight (tube Ø48/Ø31 × 43)", nominal_value: "0.42", unit: "kg", upper_tol: null, lower_tol: null, fit_code: null, text_value: null, is_critical: false, provenance: "calculated", method: "rule", source_document_id: null, page: null, raw_text: "π/4 × (48² − 31²) × 43 mm³ × 8800 kg/m³", confidence: 1, review_status: "confirmed", reviewed_by: "Priya Nair", supersedes_id: null },
    ],
    findings: [
      { id: "f1", rfq_id: "20000000-0000-4000-8000-000000000003", finding_type: "conflict", severity: "critical", field: "material", message: "Title block says AL 6061-T6 but note 3 says EN AW-6082.", suggested_clarification: "Please confirm the material grade: AL 6061-T6 (title block) or EN AW-6082 (note 3)?", status: "open", resolution_note: null },
      { id: "f2", rfq_id: "20000000-0000-4000-8000-000000000003", finding_type: "missing", severity: "major", field: "surface_finish", message: "No surface finish specified for the port sealing faces.", suggested_clarification: "What surface finish is required on the M18 port sealing faces (e.g. Ra 3.2)?", status: "open", resolution_note: null },
      { id: "f3", rfq_id: "20000000-0000-4000-8000-000000000003", finding_type: "missing", severity: "major", field: "general_tolerance", message: "No general tolerance standard stated in the title block.", suggested_clarification: "Which general tolerance applies to untoleranced dimensions (e.g. ISO 2768-m)?", status: "open", resolution_note: null },
      { id: "f4", rfq_id: "20000000-0000-4000-8000-000000000003", finding_type: "unclear", severity: "minor", field: "thread", message: "Port thread callout is partly illegible (OCR read 'M18x1.S'); thread depth not readable.", suggested_clarification: "Please confirm port thread size and full-thread depth for the 4 pressure ports.", status: "open", resolution_note: null },
      { id: "f5", rfq_id: "20000000-0000-4000-8000-000000000001", finding_type: "missing", severity: "minor", field: "edge_break", message: "Edge-break requirement not stated.", suggested_clarification: "Confirm edge break (e.g. 0.3 × 45° unless otherwise stated).", status: "resolved", resolution_note: "Customer confirmed 0.5 × 45° by email." },
    ],
    analysisRuns: [
      { rfq_id: "20000000-0000-4000-8000-000000000001", status: "succeeded", finished_at: ago(18), methods: ["PDF text layer", "Dimension parser"], credits_used: 10 },
      { rfq_id: "20000000-0000-4000-8000-000000000002", status: "succeeded", finished_at: ago(9), methods: ["PDF text layer", "STEP geometry", "Dimension parser"], credits_used: 10 },
      { rfq_id: "20000000-0000-4000-8000-000000000003", status: "succeeded", finished_at: ago(2), methods: ["OCR (scanned PDF)", "Dimension parser", "LLM structuring (opt-in)"], credits_used: 10 },
      { rfq_id: "20000000-0000-4000-8000-000000000004", status: "succeeded", finished_at: ago(16), methods: ["PDF text layer", "Dimension parser"], credits_used: 10 },
    ],
    machines: [
      { id: "m1", name: "LT-1 CNC Lathe", machine_type: "CNC turning centre", make: "Demo Machine Tools", model: "TC-300", max_diameter_mm: 300, max_length_mm: 500, travel_x_mm: null, travel_y_mm: null, travel_z_mm: null, achievable_tolerance_mm: "0.01", achievable_ra_um: "0.8", operations: ["turning", "facing", "boring", "drilling", "grooving", "threading"], hourly_rate: "650.00", is_available: true },
      { id: "m2", name: "LT-2 CNC Bar Lathe", machine_type: "CNC turning centre", make: "Demo Machine Tools", model: "TC-65B", max_diameter_mm: 65, max_length_mm: 300, travel_x_mm: null, travel_y_mm: null, travel_z_mm: null, achievable_tolerance_mm: "0.01", achievable_ra_um: "1.6", operations: ["turning", "facing", "boring", "drilling", "grooving", "threading"], hourly_rate: "550.00", is_available: true },
      { id: "m3", name: "VMC-1 Vertical Machining Centre", machine_type: "Vertical machining centre", make: "Demo Machine Tools", model: "VM-850", max_diameter_mm: null, max_length_mm: null, travel_x_mm: 850, travel_y_mm: 500, travel_z_mm: 500, achievable_tolerance_mm: "0.01", achievable_ra_um: "1.6", operations: ["milling", "drilling", "tapping", "boring"], hourly_rate: "900.00", is_available: true },
      { id: "m4", name: "CG-1 Cylindrical Grinder", machine_type: "Cylindrical grinder", make: "Demo Grinding Co", model: "CG-600", max_diameter_mm: 200, max_length_mm: 600, travel_x_mm: null, travel_y_mm: null, travel_z_mm: null, achievable_tolerance_mm: "0.003", achievable_ra_um: "0.2", operations: ["cylindrical_grinding"], hourly_rate: "800.00", is_available: true },
      { id: "m5", name: "BS-1 Bandsaw", machine_type: "Bandsaw", make: "Demo Saws", model: "BS-330", max_diameter_mm: 330, max_length_mm: null, travel_x_mm: null, travel_y_mm: null, travel_z_mm: null, achievable_tolerance_mm: "0.5", achievable_ra_um: "25", operations: ["sawing"], hourly_rate: "250.00", is_available: true },
      { id: "m6", name: "HMC-1 Horizontal Machining Centre", machine_type: "Horizontal machining centre", make: "Demo Machine Tools", model: "HM-630", max_diameter_mm: null, max_length_mm: null, travel_x_mm: 630, travel_y_mm: 630, travel_z_mm: 600, achievable_tolerance_mm: "0.008", achievable_ra_um: "1.6", operations: ["milling", "drilling", "tapping", "boring"], hourly_rate: "1200.00", is_available: false },
    ],
    materials: [
      { id: "mt1", grade: "EN8 (080M40)", standard: "BS 970", category: "Carbon steel", density_kg_m3: 7850, form: "bar", rate_per_kg: "78.00", scrap_rate_per_kg: "28.00", effective_from: ago(40).slice(0, 10) },
      { id: "mt2", grade: "20MnCr5", standard: "EN 10084", category: "Case-hardening steel", density_kg_m3: 7850, form: "bar", rate_per_kg: "96.00", scrap_rate_per_kg: "28.00", effective_from: ago(40).slice(0, 10) },
      { id: "mt3", grade: "CuSn12", standard: "EN 1982", category: "Bronze", density_kg_m3: 8800, form: "tube", rate_per_kg: "760.00", scrap_rate_per_kg: "480.00", effective_from: ago(40).slice(0, 10) },
      { id: "mt4", grade: "AL 6061-T6", standard: "ASTM B221", category: "Aluminium", density_kg_m3: 2700, form: "plate", rate_per_kg: "310.00", scrap_rate_per_kg: "140.00", effective_from: ago(40).slice(0, 10) },
      { id: "mt5", grade: "EN AW-6082-T6", standard: "EN 573", category: "Aluminium", density_kg_m3: 2700, form: "plate", rate_per_kg: "295.00", scrap_rate_per_kg: "140.00", effective_from: ago(40).slice(0, 10) },
      { id: "mt6", grade: "SS 304", standard: "ASTM A276", category: "Stainless steel", density_kg_m3: 8000, form: "bar", rate_per_kg: "245.00", scrap_rate_per_kg: "90.00", effective_from: ago(40).slice(0, 10) },
    ],
    processPlans: [
      {
        rfq_id: "20000000-0000-4000-8000-000000000001", version: 1, status: "approved", approved_by: "Priya Nair", approved_at: ago(14),
        operations: [
          { id: "op1", sequence: 10, operation_type: "sawing", description: "Saw Ø118 EN8 bar to 33.2 mm", machine_id: "m5", setup_time_min: 10, cycle_time_min: 1.5, tools: ["Bimetal bandsaw blade 27 mm"], gauges: ["Steel rule"], is_outsourced: false },
          { id: "op2", sequence: 20, operation_type: "turning", description: "Op 1: face, turn OD Ø114, rough bore", machine_id: "m1", setup_time_min: 45, cycle_time_min: 7.5, tools: ["CNMG 120408 insert", "Boring bar S16R"], gauges: ["Vernier caliper 0–150"], is_outsourced: false },
          { id: "op3", sequence: 30, operation_type: "boring", description: "Op 2: face to 28 ±0.05, finish bore Ø40 H7 Ra 1.6", machine_id: "m1", setup_time_min: 30, cycle_time_min: 5.5, tools: ["VBMT 160404 finishing insert", "Boring bar S16R"], gauges: ["Ø40 H7 plug gauge (GO/NO-GO)", "Micrometer 25–50"], is_outsourced: false },
          { id: "op4", sequence: 40, operation_type: "drilling", description: "Drill 4 × Ø11 on PCD Ø90", machine_id: "m3", setup_time_min: 5, cycle_time_min: 2.5, tools: ["Ø11 HSS-Co drill", "Centre drill A3.15"], gauges: ["PCD check fixture"], is_outsourced: false },
          { id: "op5", sequence: 50, operation_type: "deburring", description: "Deburr, break edges 0.5 × 45°", machine_id: null, setup_time_min: 0, cycle_time_min: 1, tools: ["Deburring tool"], gauges: [], is_outsourced: false },
          { id: "op6", sequence: 60, operation_type: "plating", description: "Zinc plating 8–12 µm + yellow passivation (vendor)", machine_id: null, setup_time_min: 0, cycle_time_min: 0, tools: [], gauges: ["Coating thickness gauge"], is_outsourced: true },
          { id: "op7", sequence: 70, operation_type: "inspection", description: "Final inspection and packing", machine_id: null, setup_time_min: 0, cycle_time_min: 0, tools: [], gauges: [], is_outsourced: false },
        ],
      },
      {
        rfq_id: "20000000-0000-4000-8000-000000000002", version: 1, status: "approved", approved_by: "Priya Nair", approved_at: ago(5),
        operations: [
          { id: "op20", sequence: 10, operation_type: "turning", description: "Rough and semi-finish turn forged preform", machine_id: "m1", setup_time_min: 60, cycle_time_min: 14, tools: ["CNMG 120408 insert", "Grooving insert 3 mm"], gauges: ["Vernier caliper 0–300"], is_outsourced: false },
          { id: "op21", sequence: 20, operation_type: "milling", description: "Mill keyway 10 × 5", machine_id: "m3", setup_time_min: 30, cycle_time_min: 4, tools: ["Ø10 carbide end mill"], gauges: ["Keyway width gauge 10 P9"], is_outsourced: false },
          { id: "op22", sequence: 30, operation_type: "heat_treatment", description: "Case carburise 0.8–1.2 mm, harden & temper 58–62 HRC (vendor)", machine_id: null, setup_time_min: 0, cycle_time_min: 0, tools: [], gauges: ["Hardness tester (HRC)"], is_outsourced: true },
          { id: "op23", sequence: 40, operation_type: "cylindrical_grinding", description: "Grind bearing journals Ø35 k6, Ra 0.4", machine_id: "m4", setup_time_min: 30, cycle_time_min: 9, tools: ["Grinding wheel A60"], gauges: ["Ø35 k6 snap gauge", "Surface roughness tester"], is_outsourced: false },
          { id: "op24", sequence: 50, operation_type: "inspection", description: "Final inspection, PPAP sample", machine_id: null, setup_time_min: 0, cycle_time_min: 0, tools: [], gauges: [], is_outsourced: false },
        ],
      },
      {
        rfq_id: "20000000-0000-4000-8000-000000000004", version: 1, status: "approved", approved_by: "Priya Nair", approved_at: ago(15),
        operations: [
          { id: "op40", sequence: 10, operation_type: "turning", description: "Turn OD Ø45 r6, face to length", machine_id: "m2", setup_time_min: 40, cycle_time_min: 4, tools: ["DCMT 11T304 insert"], gauges: ["Ø45 r6 snap gauge"], is_outsourced: false },
          { id: "op41", sequence: 20, operation_type: "boring", description: "Bore Ø35 H7, chamfers", machine_id: "m2", setup_time_min: 20, cycle_time_min: 3.2, tools: ["Boring bar S12M"], gauges: ["Ø35 H7 plug gauge (GO/NO-GO)"], is_outsourced: false },
          { id: "op42", sequence: 30, operation_type: "inspection", description: "Final inspection", machine_id: null, setup_time_min: 0, cycle_time_min: 0, tools: [], gauges: [], is_outsourced: false },
        ],
      },
    ],
    qualityItems: [
      { id: "q1", rfq_id: "20000000-0000-4000-8000-000000000001", characteristic: "Material certificate", specification: "EN8 (080M40), mill TC 3.1", method: "Document review", gauge: "—", sample_size: "Each heat", frequency: "Per lot", stage: "incoming", is_critical: true },
      { id: "q2", rfq_id: "20000000-0000-4000-8000-000000000001", characteristic: "Bore Ø40", specification: "Ø40 H7 (+0.025 / 0)", method: "Attribute gauging", gauge: "Ø40 H7 plug gauge (GO/NO-GO)", sample_size: "5", frequency: "Every hour", stage: "in_process", is_critical: true },
      { id: "q3", rfq_id: "20000000-0000-4000-8000-000000000001", characteristic: "Flange thickness", specification: "28 ±0.05 mm", method: "Measurement", gauge: "Micrometer 25–50", sample_size: "1", frequency: "1 in 20", stage: "in_process", is_critical: false },
      { id: "q4", rfq_id: "20000000-0000-4000-8000-000000000001", characteristic: "Bore surface finish", specification: "Ra ≤ 1.6 µm", method: "Measurement", gauge: "Surface roughness tester", sample_size: "1", frequency: "First piece + 1 per shift", stage: "in_process", is_critical: false },
      { id: "q5", rfq_id: "20000000-0000-4000-8000-000000000001", characteristic: "Coating thickness", specification: "8–12 µm Zn", method: "Measurement", gauge: "Coating thickness gauge", sample_size: "5", frequency: "Per plating lot", stage: "final", is_critical: false },
      { id: "q20", rfq_id: "20000000-0000-4000-8000-000000000002", characteristic: "Journal Ø35", specification: "Ø35 k6 (+0.018 / +0.002)", method: "Attribute gauging", gauge: "Ø35 k6 snap gauge", sample_size: "100%", frequency: "Every part", stage: "in_process", is_critical: true },
      { id: "q21", rfq_id: "20000000-0000-4000-8000-000000000002", characteristic: "Surface hardness", specification: "58–62 HRC", method: "Hardness test", gauge: "Hardness tester (HRC)", sample_size: "3", frequency: "Per heat-treatment batch", stage: "final", is_critical: true },
    ],
    feasibility: [
      {
        rfq_id: "20000000-0000-4000-8000-000000000001", version: 1, verdict: "feasible_with_outsourcing", status: "approved", approved_by: "Priya Nair", created_at: ago(14),
        items: [
          { operation: "10 Sawing", result: "ok", machines: ["BS-1 Bandsaw"], reason: "Ø118 bar within 330 mm capacity", recommendation: "none" },
          { operation: "20 Turning", result: "ok", machines: ["LT-1 CNC Lathe"], reason: "Ø114 within 300 mm swing; ±0.1 within 0.01 mm capability", recommendation: "none" },
          { operation: "30 Boring", result: "ok", machines: ["LT-1 CNC Lathe"], reason: "H7 (0.025 mm band) and Ra 1.6 achievable", recommendation: "none" },
          { operation: "40 Drilling", result: "ok", machines: ["VMC-1 Vertical Machining Centre"], reason: "Within travel envelope", recommendation: "none" },
          { operation: "60 Plating", result: "outsourced", machines: [], reason: "Zinc plating is done by an approved vendor", recommendation: "outsource" },
        ],
      },
      {
        rfq_id: "20000000-0000-4000-8000-000000000002", version: 1, verdict: "feasible_with_outsourcing", status: "approved", approved_by: "Priya Nair", created_at: ago(5),
        items: [
          { operation: "10 Turning", result: "ok", machines: ["LT-1 CNC Lathe"], reason: "420 mm length within 500 mm", recommendation: "none" },
          { operation: "20 Milling", result: "ok", machines: ["VMC-1 Vertical Machining Centre"], reason: "Within travel envelope", recommendation: "none" },
          { operation: "30 Heat treatment", result: "outsourced", machines: [], reason: "No in-house carburising furnace", recommendation: "outsource" },
          { operation: "40 Cylindrical grinding", result: "ok", machines: ["CG-1 Cylindrical Grinder"], reason: "k6 (0.016 mm band) and Ra 0.4 within 0.003 mm / Ra 0.2 capability", recommendation: "none" },
        ],
      },
    ],
    estimates: [
      {
        id: "e1", rfq_id: "20000000-0000-4000-8000-000000000001", version: 1, status: "approved", created_by: "Vikram Desai", created_at: ago(13), approved_by: "Priya Nair",
        inputs: { material_rate_per_kg: "78", gross_weight_kg: "2.85", machine_rate_per_hour: "650", cycle_time_hours: "0.30", setup_time_hours: "1.5", batch_quantity: 500, secondary_cost_per_piece: "12", overhead_pct: "12", margin_pct: "15" },
        input_sources: { material_rate_per_kg: "Material master · EN8 bar (demo rate)", gross_weight_kg: "Calculated · bar stock Ø118 × 33.2", machine_rate_per_hour: "Machine master · LT-1 CNC Lathe", cycle_time_hours: "Process plan v1 · Σ cycle times (18 min)", setup_time_hours: "Process plan v1 · Σ setup times (90 min)", batch_quantity: "RFQ quantity", secondary_cost_per_piece: "Zinc plating · vendor quote (demo)", overhead_pct: "Cost settings (demo)", margin_pct: "Cost settings (demo)" },
        result: FLANGE_RESULT,
      },
      {
        id: "e2", rfq_id: "20000000-0000-4000-8000-000000000002", version: 1, status: "approved", created_by: "Vikram Desai", created_at: ago(4), approved_by: "Priya Nair",
        inputs: { material_rate_per_kg: "96", gross_weight_kg: "4.2", machine_rate_per_hour: "720", cycle_time_hours: "0.45", setup_time_hours: "2", batch_quantity: 1000, secondary_cost_per_piece: "85", overhead_pct: "12", margin_pct: "14" },
        input_sources: { material_rate_per_kg: "Material master · 20MnCr5 bar (demo rate)", gross_weight_kg: "Drawing note 5 · forged preform (confirmed)", machine_rate_per_hour: "Blended rate LT-1 / VMC-1 / CG-1 (entered)", cycle_time_hours: "Process plan v1 · Σ cycle times (27 min)", setup_time_hours: "Process plan v1 · Σ setup times (120 min)", batch_quantity: "RFQ quantity (first break)", secondary_cost_per_piece: "Carburising · vendor quote (demo)", overhead_pct: "Cost settings (demo)", margin_pct: "Entered by estimator" },
        result: SHAFT_RESULT,
      },
      {
        id: "e3", rfq_id: "20000000-0000-4000-8000-000000000004", version: 1, status: "approved", created_by: "Vikram Desai", created_at: ago(15), approved_by: "Priya Nair",
        inputs: { material_rate_per_kg: "760", gross_weight_kg: "0.42", machine_rate_per_hour: "650", cycle_time_hours: "0.12", setup_time_hours: "1", batch_quantity: 2000, secondary_cost_per_piece: "0", overhead_pct: "10", margin_pct: "15" },
        input_sources: { material_rate_per_kg: "Material master · CuSn12 tube (demo rate)", gross_weight_kg: "Calculated · tube Ø48/Ø31 × 43", machine_rate_per_hour: "Entered (LT-2 at LT-1 rate)", cycle_time_hours: "Process plan v1 · Σ cycle times (7.2 min)", setup_time_hours: "Process plan v1 · Σ setup times (60 min)", batch_quantity: "RFQ quantity", secondary_cost_per_piece: "None", overhead_pct: "Entered by estimator", margin_pct: "Cost settings (demo)" },
        result: BUSH_RESULT,
      },
    ],
    quotations: [
      {
        id: "qt1", quote_number: "Q-2026-0041", revision: 0, rfq_id: "20000000-0000-4000-8000-000000000001", customer_id: "10000000-0000-4000-8000-000000000001", estimate_id: "e1", status: "sent",
        valid_until: daysAhead(now, 18), terms: TERMS, tax_pct: "18",
        lines: [{ description: "Coupling flange FL-2290 Rev C, EN8, zinc plated", quantity: 500, unit_price: "555.45", line_total: "277725.00" }],
        subtotal: "277725.00", tax_amount: "49990.50", grand_total: "327715.50", created_at: ago(12), sent_at: ago(12),
      },
      {
        id: "qt2", quote_number: "Q-2026-0038", revision: 0, rfq_id: "20000000-0000-4000-8000-000000000004", customer_id: "10000000-0000-4000-8000-000000000003", estimate_id: "e3", status: "accepted",
        valid_until: daysAhead(now, -1), terms: TERMS, tax_pct: "18",
        lines: [{ description: "Pivot bush BU-77 Rev D, CuSn12", quantity: 2000, unit_price: "502.87", line_total: "1005740.00" }],
        subtotal: "1005740.00", tax_amount: "181033.20", grand_total: "1186773.20", created_at: ago(14), sent_at: ago(14),
      },
    ],
    audit: [
      { id: "a1", at: ago(19), actor: "Vikram Desai", action: "create", entity: "rfq", entity_label: "RFQ-1001", detail: "Created RFQ for Coupling flange FL-2290" },
      { id: "a2", at: ago(14), actor: "Priya Nair", action: "approve", entity: "process_plan", entity_label: "RFQ-1001 plan v1", detail: "Approved process plan" },
      { id: "a3", at: ago(13), actor: "Priya Nair", action: "approve", entity: "estimate", entity_label: "RFQ-1001 estimate v1", detail: "Approved estimate: ₹555.45 per piece" },
      { id: "a4", at: ago(12), actor: "Vikram Desai", action: "send", entity: "quotation", entity_label: "Q-2026-0041", detail: "Marked quotation as sent" },
      { id: "a5", at: ago(8), actor: "Asha Menon", action: "update", entity: "quotation", entity_label: "Q-2026-0038", detail: "Customer accepted quotation" },
      { id: "a6", at: ago(4), actor: "Priya Nair", action: "approve", entity: "estimate", entity_label: "RFQ-1002 estimate v1", detail: "Approved estimate: ₹1,038.86 per piece" },
      { id: "a7", at: ago(2), actor: "System", action: "analyse", entity: "rfq", entity_label: "RFQ-1003", detail: "Drawing analysis finished: 6 characteristics, 4 findings" },
    ],
    inventory: [
      "Bimetal bandsaw blade 27 mm", "CNMG 120408 insert", "Boring bar S16R", "Vernier caliper 0–150", "Vernier caliper 0–300",
      "VBMT 160404 finishing insert", "Ø40 H7 plug gauge (GO/NO-GO)", "Micrometer 25–50", "Ø11 HSS-Co drill", "Centre drill A3.15",
      "Deburring tool", "Coating thickness gauge", "Grooving insert 3 mm", "Ø10 carbide end mill", "Hardness tester (HRC)",
      "Grinding wheel A60", "Surface roughness tester", "DCMT 11T304 insert", "Boring bar S12M", "Ø35 H7 plug gauge (GO/NO-GO)",
      "Steel rule",
    ],
    sequences: { rfq: 1007, quote: 41 },
  };
}
