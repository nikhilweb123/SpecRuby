import type { ReactNode } from "react";

import { cn, humanize } from "../../lib/format";

export type Tone = "neutral" | "info" | "success" | "warning" | "danger" | "navy";

const TONES: Record<Tone, string> = {
  neutral: "bg-slate-100 text-slate-700 ring-slate-200",
  info: "bg-sky-50 text-sky-800 ring-sky-200",
  success: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  warning: "bg-amber-50 text-amber-900 ring-amber-200",
  danger: "bg-red-50 text-red-800 ring-red-200",
  navy: "bg-navy-50 text-navy-800 ring-navy-200",
};

export function Badge({ tone = "neutral", children, className }: { tone?: Tone; children: ReactNode; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ring-1 ring-inset",
        TONES[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

/** A badge for an enum value, with the tone looked up from a map. Text always names the state (never colour alone). */
export function EnumBadge({ value, tones }: { value: string; tones: Record<string, Tone> }) {
  return <Badge tone={tones[value] ?? "neutral"}>{humanize(value)}</Badge>;
}

export const RFQ_STATUS_TONES: Record<string, Tone> = {
  draft: "neutral",
  in_analysis: "info",
  in_review: "warning",
  costed: "navy",
  approved: "success",
  quoted: "navy",
  won: "success",
  lost: "danger",
  cancelled: "neutral",
};

export const PROVENANCE_TONES: Record<string, Tone> = {
  extracted: "info",
  inferred: "warning",
  calculated: "navy",
  user_entered: "neutral",
  user_confirmed: "success",
};

export const REVIEW_TONES: Record<string, Tone> = {
  pending: "warning",
  confirmed: "success",
  corrected: "navy",
  rejected: "danger",
};

export const SEVERITY_TONES: Record<string, Tone> = { critical: "danger", major: "warning", minor: "neutral" };

export const QUOTE_STATUS_TONES: Record<string, Tone> = {
  draft: "neutral",
  sent: "info",
  accepted: "success",
  rejected: "danger",
  expired: "neutral",
  superseded: "neutral",
};

export function ConfidenceMeter({ value }: { value: number }) {
  const pct = Math.round(value * 100);
  const tone = value >= 0.9 ? "bg-emerald-500" : value >= 0.7 ? "bg-amber-500" : "bg-red-500";
  const label = value >= 0.9 ? "High" : value >= 0.7 ? "Medium" : "Low";
  return (
    <span className="inline-flex items-center gap-2" title={`${label} confidence (${pct}%)`}>
      <span className="h-1.5 w-12 overflow-hidden rounded-full bg-slate-200" aria-hidden>
        <span className={cn("block h-full rounded-full", tone)} style={{ width: `${pct}%` }} />
      </span>
      <span className="text-xs text-slate-600 tabular-nums">{pct}%</span>
      <span className="sr-only">{label} confidence</span>
    </span>
  );
}
