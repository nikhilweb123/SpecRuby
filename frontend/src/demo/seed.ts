/**
 * DEMO DATA. Ids match the backend demo seed (backend/app/cli.py `seed-demo`) so browser-only modules attach to the
 * real RFQs and customers.
 * Every organisation, customer, person, rate and drawing below is fictional and exists only to
 * demonstrate the UI. Rates are illustrative, not market data. Cost breakdowns and quotation totals were
 * produced by the backend Decimal engines (engines/costing, engines/quotation), not typed by hand.
 */
import type { DemoDb } from "./types";

export const DEMO_DB_VERSION = 9;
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
    documents: [], // live now (backend seed-demo creates the synthetic demo files)
    characteristics: [], // live now: produced by the backend analysis pipeline (seed-demo runs it)
    findings: [], // live now: produced by the backend analysis pipeline (seed-demo runs it)
    analysisRuns: [], // live now: produced by the backend analysis pipeline (seed-demo runs it)
    machines: [], // live now (backend seed-demo creates the demo masters and approved estimates)
    materials: [], // live now (backend seed-demo creates the demo masters and approved estimates)
    estimates: [], // live now (backend seed-demo creates the demo masters and approved estimates)
    quotations: [
      {
        id: "qt1", quote_number: "Q-2026-0041", revision: 0, rfq_id: "20000000-0000-4000-8000-000000000001", customer_id: "10000000-0000-4000-8000-000000000001", estimate_id: "74000000-0000-4000-8000-000000000001", status: "sent",
        valid_until: daysAhead(now, 18), terms: TERMS, tax_pct: "18",
        lines: [{ description: "Coupling flange FL-2290 Rev C, EN8, zinc plated", quantity: 500, unit_price: "588.32", line_total: "294160.00" }],
        subtotal: "294160.00", tax_amount: "52948.80", grand_total: "347108.80", created_at: ago(12), sent_at: ago(12),
      },
      {
        id: "qt2", quote_number: "Q-2026-0038", revision: 0, rfq_id: "20000000-0000-4000-8000-000000000004", customer_id: "10000000-0000-4000-8000-000000000003", estimate_id: "74000000-0000-4000-8000-000000000004", status: "accepted",
        valid_until: daysAhead(now, -1), terms: TERMS, tax_pct: "18",
        lines: [{ description: "Pivot bush BU-77 Rev D, CuSn12", quantity: 2000, unit_price: "408.10", line_total: "816200.00" }],
        subtotal: "816200.00", tax_amount: "146916.00", grand_total: "963116.00", created_at: ago(14), sent_at: ago(14),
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
    sequences: { rfq: 1007, quote: 41 },
  };
}
