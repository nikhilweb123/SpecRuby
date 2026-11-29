/**
 * DEMO DATA. Ids match the backend demo seed (backend/app/cli.py `seed-demo`) so browser-only modules attach to the
 * real RFQs and customers.
 * Every organisation, customer, person, rate and drawing below is fictional and exists only to
 * demonstrate the UI. Rates are illustrative, not market data. Cost breakdowns and quotation totals were
 * produced by the backend Decimal engines (engines/costing, engines/quotation), not typed by hand.
 */
import type { DemoDb } from "./types";

export const DEMO_DB_VERSION = 8;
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
    processPlans: [
      {
        rfq_id: "20000000-0000-4000-8000-000000000001", version: 1, status: "approved", approved_by: "Priya Nair", approved_at: ago(14),
        operations: [
          { id: "op1", sequence: 10, operation_type: "sawing", description: "Saw Ø118 EN8 bar to 33.2 mm", machine_id: "70000000-0000-4000-8000-000000000005", setup_time_min: 10, cycle_time_min: 1.5, tools: ["Bimetal bandsaw blade 27 mm"], gauges: ["Steel rule"], is_outsourced: false },
          { id: "op2", sequence: 20, operation_type: "turning", description: "Op 1: face, turn OD Ø114, rough bore", machine_id: "70000000-0000-4000-8000-000000000001", setup_time_min: 45, cycle_time_min: 7.5, tools: ["CNMG 120408 insert", "Boring bar S16R"], gauges: ["Vernier caliper 0–150"], is_outsourced: false },
          { id: "op3", sequence: 30, operation_type: "boring", description: "Op 2: face to 28 ±0.05, finish bore Ø40 H7 Ra 1.6", machine_id: "70000000-0000-4000-8000-000000000001", setup_time_min: 30, cycle_time_min: 5.5, tools: ["VBMT 160404 finishing insert", "Boring bar S16R"], gauges: ["Ø40 H7 plug gauge (GO/NO-GO)", "Micrometer 25–50"], is_outsourced: false },
          { id: "op4", sequence: 40, operation_type: "drilling", description: "Drill 4 × Ø11 on PCD Ø90", machine_id: "70000000-0000-4000-8000-000000000003", setup_time_min: 5, cycle_time_min: 2.5, tools: ["Ø11 HSS-Co drill", "Centre drill A3.15"], gauges: ["PCD check fixture"], is_outsourced: false },
          { id: "op5", sequence: 50, operation_type: "deburring", description: "Deburr, break edges 0.5 × 45°", machine_id: null, setup_time_min: 0, cycle_time_min: 1, tools: ["Deburring tool"], gauges: [], is_outsourced: false },
          { id: "op6", sequence: 60, operation_type: "plating", description: "Zinc plating 8–12 µm + yellow passivation (vendor)", machine_id: null, setup_time_min: 0, cycle_time_min: 0, tools: [], gauges: ["Coating thickness gauge"], is_outsourced: true },
          { id: "op7", sequence: 70, operation_type: "inspection", description: "Final inspection and packing", machine_id: null, setup_time_min: 0, cycle_time_min: 0, tools: [], gauges: [], is_outsourced: false },
        ],
      },
      {
        rfq_id: "20000000-0000-4000-8000-000000000002", version: 1, status: "approved", approved_by: "Priya Nair", approved_at: ago(5),
        operations: [
          { id: "op20", sequence: 10, operation_type: "turning", description: "Rough and semi-finish turn forged preform", machine_id: "70000000-0000-4000-8000-000000000001", setup_time_min: 60, cycle_time_min: 14, tools: ["CNMG 120408 insert", "Grooving insert 3 mm"], gauges: ["Vernier caliper 0–300"], is_outsourced: false },
          { id: "op21", sequence: 20, operation_type: "milling", description: "Mill keyway 10 × 5", machine_id: "70000000-0000-4000-8000-000000000003", setup_time_min: 30, cycle_time_min: 4, tools: ["Ø10 carbide end mill"], gauges: ["Keyway width gauge 10 P9"], is_outsourced: false },
          { id: "op22", sequence: 30, operation_type: "heat_treatment", description: "Case carburise 0.8–1.2 mm, harden & temper 58–62 HRC (vendor)", machine_id: null, setup_time_min: 0, cycle_time_min: 0, tools: [], gauges: ["Hardness tester (HRC)"], is_outsourced: true },
          { id: "op23", sequence: 40, operation_type: "cylindrical_grinding", description: "Grind bearing journals Ø35 k6, Ra 0.4", machine_id: "70000000-0000-4000-8000-000000000004", setup_time_min: 30, cycle_time_min: 9, tools: ["Grinding wheel A60"], gauges: ["Ø35 k6 snap gauge", "Surface roughness tester"], is_outsourced: false },
          { id: "op24", sequence: 50, operation_type: "inspection", description: "Final inspection, PPAP sample", machine_id: null, setup_time_min: 0, cycle_time_min: 0, tools: [], gauges: [], is_outsourced: false },
        ],
      },
      {
        rfq_id: "20000000-0000-4000-8000-000000000004", version: 1, status: "approved", approved_by: "Priya Nair", approved_at: ago(15),
        operations: [
          { id: "op40", sequence: 10, operation_type: "turning", description: "Turn OD Ø45 r6, face to length", machine_id: "70000000-0000-4000-8000-000000000002", setup_time_min: 40, cycle_time_min: 4, tools: ["DCMT 11T304 insert"], gauges: ["Ø45 r6 snap gauge"], is_outsourced: false },
          { id: "op41", sequence: 20, operation_type: "boring", description: "Bore Ø35 H7, chamfers", machine_id: "70000000-0000-4000-8000-000000000002", setup_time_min: 20, cycle_time_min: 3.2, tools: ["Boring bar S12M"], gauges: ["Ø35 H7 plug gauge (GO/NO-GO)"], is_outsourced: false },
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
