/**
 * Deterministic engineering rules used by the demo (no money maths here; money is computed by the backend).
 * Phase 8/9 move these to backend/engines with the same behaviour.
 */
import type {
  Characteristic,
  FeasibilityItem,
  FeasibilityReport,
  Machine,
  Operation,
  PartFamily,
  QualityItem,
  RfqStatus,
} from "./types";

export const STATUS_TRANSITIONS: Record<RfqStatus, RfqStatus[]> = {
  draft: ["in_analysis", "cancelled"],
  in_analysis: ["in_review", "cancelled"],
  in_review: ["costed", "in_analysis", "cancelled"],
  costed: ["approved", "in_review", "cancelled"],
  approved: ["quoted", "costed", "cancelled"],
  quoted: ["won", "lost", "approved"],
  won: [],
  lost: ["quoted"],
  cancelled: ["draft"],
};

/** Operations that never need a machine. */
const MANUAL_OPS = new Set(["deburring", "inspection", "packing", "assembly"]);
/** Operations normally bought from vendors. */
const VENDOR_OPS = new Set(["heat_treatment", "plating", "painting", "anodising"]);

export const OPERATION_TYPES = [
  "sawing",
  "turning",
  "facing",
  "boring",
  "drilling",
  "tapping",
  "milling",
  "grooving",
  "threading",
  "cylindrical_grinding",
  "heat_treatment",
  "plating",
  "anodising",
  "painting",
  "deburring",
  "inspection",
];

function num(value: string | null | undefined): number | null {
  if (value === null || value === undefined || value === "") return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}

/** Tightest tolerance band (mm) and finest Ra (µm) among usable characteristics. */
export function partRequirements(chars: Characteristic[]) {
  const usable = chars.filter((c) => c.review_status !== "rejected" && c.review_status !== "corrected");
  let tightestBand: number | null = null;
  let finestRa: number | null = null;
  let maxDiameter: number | null = null;
  let maxLength: number | null = null;
  for (const c of usable) {
    const upper = num(c.upper_tol);
    const lower = num(c.lower_tol);
    if (upper !== null && lower !== null) {
      const band = Math.abs(upper - lower);
      if (band > 0 && (tightestBand === null || band < tightestBand)) tightestBand = band;
    }
    if (c.characteristic_type === "surface_finish") {
      const ra = num(c.nominal_value);
      if (ra !== null && (finestRa === null || ra < finestRa)) finestRa = ra;
    }
    if (c.characteristic_type === "diameter") {
      const d = num(c.nominal_value);
      if (d !== null && (maxDiameter === null || d > maxDiameter)) maxDiameter = d;
    }
    if (c.characteristic_type === "envelope" && c.label.toLowerCase().includes("length")) {
      maxLength = num(c.nominal_value);
    }
  }
  return { tightestBand, finestRa, maxDiameter, maxLength };
}

export function evaluateFeasibility(
  rfqId: string,
  operations: Operation[],
  machines: Machine[],
  chars: Characteristic[],
  version: number,
): FeasibilityReport {
  const req = partRequirements(chars);
  const items: FeasibilityItem[] = [];
  const planMachines: Machine[] = [];
  const unique = (values: string[]) => [...new Set(values)];

  for (const op of [...operations].sort((a, b) => a.sequence - b.sequence)) {
    const label = `${op.sequence} ${op.operation_type.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase())}`;
    if (MANUAL_OPS.has(op.operation_type)) continue;
    if (op.is_outsourced || VENDOR_OPS.has(op.operation_type)) {
      items.push({ operation: label, result: "outsourced", machines: [], reason: "Planned with an external vendor", recommendation: "outsource" });
      continue;
    }
    const capable = machines.filter((m) => m.operations.includes(op.operation_type));
    if (capable.length === 0) {
      items.push({ operation: label, result: "no_machine", machines: [], reason: `No machine in the master supports ${op.operation_type.replace(/_/g, " ")}`, recommendation: "outsource" });
      continue;
    }
    const available = capable.filter((m) => m.is_available);
    if (available.length === 0) {
      items.push({ operation: label, result: "no_machine", machines: [], reason: `Capable machine(s) unavailable: ${capable.map((m) => m.name).join(", ")}`, recommendation: "outsource" });
      continue;
    }
    const envelopeOk = available.filter((m) => {
      if (req.maxDiameter !== null && m.max_diameter_mm !== null && req.maxDiameter > m.max_diameter_mm) return false;
      if (req.maxLength !== null && m.max_length_mm !== null && req.maxLength > m.max_length_mm) return false;
      return true;
    });
    if (envelopeOk.length === 0) {
      items.push({ operation: label, result: "envelope", machines: [], reason: "Part exceeds the size envelope of available machines", recommendation: "invest" });
      continue;
    }
    planMachines.push(...envelopeOk);
    items.push({ operation: label, result: "ok", machines: envelopeOk.map((m) => m.name), reason: "Operation supported, machine available, part within envelope", recommendation: "none" });
  }

  // Tightest tolerance / finest finish must be achievable by at least one machine used in the plan
  // (rough operations don't need it; the finishing operation does). Rule: capability ≤ half the band.
  if (req.tightestBand !== null) {
    const needed = req.tightestBand / 2;
    const best = planMachines.filter((m) => Number(m.achievable_tolerance_mm) <= needed);
    items.push(
      best.length
        ? { operation: "Tightest tolerance", result: "ok", machines: unique(best.map((m) => m.name)), reason: `Band ${req.tightestBand} mm; capability ≤ ${needed} mm available`, recommendation: "none" }
        : { operation: "Tightest tolerance", result: "tolerance", machines: [], reason: `Band ${req.tightestBand} mm needs capability ≤ ${needed} mm; none of the planned machines achieve it`, recommendation: "outsource" },
    );
  }
  if (req.finestRa !== null) {
    const best = planMachines.filter((m) => Number(m.achievable_ra_um) <= (req.finestRa ?? 0));
    items.push(
      best.length
        ? { operation: "Finest surface finish", result: "ok", machines: unique(best.map((m) => m.name)), reason: `Ra ${req.finestRa} µm achievable`, recommendation: "none" }
        : { operation: "Finest surface finish", result: "finish", machines: [], reason: `Ra ${req.finestRa} µm is finer than any planned machine achieves`, recommendation: "outsource" },
    );
  }

  const blocking = items.some((i) => ["no_machine", "envelope", "tolerance", "finish"].includes(i.result));
  const outsourced = items.some((i) => i.result === "outsourced");
  return {
    rfq_id: rfqId,
    version,
    verdict: blocking ? "not_feasible" : outsourced ? "feasible_with_outsourcing" : "feasible",
    items,
    status: "draft",
    approved_by: null,
    created_at: new Date().toISOString(),
  };
}

/**
 * Operation sequence templates by part family. Times are left at 0 on purpose: cycle and setup times
 * are never invented — the engineer enters them.
 */
const TEMPLATES: Record<PartFamily, [string, string][]> = {
  shaft: [["sawing", "Cut bar to length"], ["turning", "Rough turn"], ["turning", "Finish turn"], ["milling", "Mill keyways / flats"], ["cylindrical_grinding", "Grind bearing journals"], ["deburring", "Deburr"], ["inspection", "Final inspection"]],
  flange: [["sawing", "Cut bar to length"], ["turning", "Op 1: face, turn OD, rough bore"], ["boring", "Op 2: face, finish bore"], ["drilling", "Drill bolt holes"], ["deburring", "Deburr"], ["inspection", "Final inspection"]],
  housing: [["milling", "Square block, mill faces"], ["boring", "Bore main features"], ["drilling", "Drill ports and holes"], ["tapping", "Tap threads"], ["deburring", "Deburr"], ["inspection", "Final inspection"]],
  bracket: [["sawing", "Cut plate blank"], ["milling", "Mill profile and faces"], ["drilling", "Drill holes"], ["deburring", "Deburr"], ["inspection", "Final inspection"]],
  bush: [["turning", "Turn OD and face"], ["boring", "Bore ID, chamfers"], ["inspection", "Final inspection"]],
  other: [["turning", "Primary machining"], ["deburring", "Deburr"], ["inspection", "Final inspection"]],
};

export function templateOperations(family: PartFamily, machines: Machine[], newId: (p: string) => string): Operation[] {
  return TEMPLATES[family].map(([type, description], index) => {
    const machine = MANUAL_OPS.has(type) ? undefined : machines.find((m) => m.is_available && m.operations.includes(type));
    return {
      id: newId("op"),
      sequence: (index + 1) * 10,
      operation_type: type,
      description,
      machine_id: machine?.id ?? null,
      setup_time_min: 0,
      cycle_time_min: 0,
      tools: [],
      gauges: [],
      is_outsourced: VENDOR_OPS.has(type),
    };
  });
}

/** One inspection row per critical/toleranced characteristic. Method follows the characteristic type. */
export function generateQualityItems(rfqId: string, chars: Characteristic[], newId: (p: string) => string): QualityItem[] {
  const usable = chars.filter((c) => c.review_status === "confirmed" || c.provenance === "user_entered" || c.provenance === "user_confirmed");
  const rows: QualityItem[] = [];
  for (const c of usable) {
    const toleranced = c.upper_tol !== null && c.lower_tol !== null;
    if (!c.is_critical && !toleranced && c.characteristic_type !== "surface_finish") continue;
    let method = "Measurement";
    let gauge = "Vernier caliper";
    let spec = c.text_value ?? `${c.nominal_value ?? ""} ${c.unit ?? ""}`.trim();
    if (c.fit_code) {
      method = "Attribute gauging";
      gauge = `Ø${c.nominal_value} ${c.fit_code} ${c.fit_code === c.fit_code.toUpperCase() ? "plug" : "snap"} gauge`;
      spec = `Ø${c.nominal_value} ${c.fit_code} (+${c.upper_tol} / ${c.lower_tol})`;
    } else if (c.characteristic_type === "surface_finish") {
      gauge = "Surface roughness tester";
      spec = `Ra ≤ ${c.nominal_value} µm`;
    } else if (c.characteristic_type === "material") {
      method = "Document review";
      gauge = "—";
    } else if (c.characteristic_type === "hardness") {
      method = "Hardness test";
      gauge = "Hardness tester";
    } else if (toleranced) {
      const band = Math.abs(Number(c.upper_tol) - Number(c.lower_tol));
      gauge = band < 0.1 ? "Micrometer" : "Vernier caliper";
      spec = `${c.nominal_value} ${c.unit ?? ""} (+${c.upper_tol} / ${c.lower_tol})`;
    }
    rows.push({
      id: newId("q"),
      rfq_id: rfqId,
      characteristic: c.label,
      specification: spec,
      method,
      gauge,
      sample_size: c.is_critical ? "5" : "1",
      frequency: c.characteristic_type === "material" ? "Per lot" : c.is_critical ? "Every hour" : "First piece + 1 per shift",
      stage: c.characteristic_type === "material" ? "incoming" : c.characteristic_type === "hardness" ? "final" : "in_process",
      is_critical: c.is_critical,
    });
  }
  return rows;
}
