/**
 * Shared UI constants. The engineering rules (feasibility, plan templates, tools and gauges, quality, VA/VE) run on
 * the server in backend/engines/engineering; nothing here decides anything.
 */
import type { RfqStatus } from "./types";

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

/** Operations that run on a machine (mirrors backend engines/engineering/common.py MACHINE_OPS). */
export const MACHINE_OPERATIONS = [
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
];
/** Normally bought from vendors. */
export const VENDOR_OPERATIONS = ["anodising", "heat_treatment", "painting", "plating"];
/** Need no machine. */
export const MANUAL_OPERATIONS = ["assembly", "deburring", "inspection", "packing"];
export const OPERATION_TYPES = [...MACHINE_OPERATIONS, ...VENDOR_OPERATIONS, ...MANUAL_OPERATIONS];
