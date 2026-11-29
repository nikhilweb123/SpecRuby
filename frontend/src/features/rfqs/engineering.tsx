/** Shared pieces for engineer-approved documents: status, assumptions and risks, approval with a note. */
import { AlertTriangle, CheckCircle2, Info } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";

import { Badge, type Tone } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Field, Textarea } from "../../components/ui/Form";
import { Modal } from "../../components/ui/Modal";
import { ApiError } from "../../lib/api";
import type { DocStatus, Risk } from "../../lib/backend";
import { formatDateTime } from "../../lib/format";

export function DocStatusBadge({ doc }: { doc: { status: DocStatus; approved_by_name: string | null; approved_at: string | null } }) {
  if (doc.status === "approved")
    return (
      <Badge tone="success">
        <CheckCircle2 className="h-3 w-3" /> Approved{doc.approved_by_name ? ` by ${doc.approved_by_name}` : ""}
        {doc.approved_at ? ` · ${formatDateTime(doc.approved_at)}` : ""}
      </Badge>
    );
  if (doc.status === "superseded") return <Badge>Superseded</Badge>;
  return <Badge tone="warning">Draft · awaiting engineer approval</Badge>;
}

const RISK_TONE: Record<Risk["severity"], Tone> = { high: "danger", medium: "warning", low: "neutral" };

/** Assumptions and risks always travel with a result, so a reader can see what it rests on. */
export function AssumptionsAndRisks({ assumptions, risks }: { assumptions: string[]; risks: (Risk | string)[] }) {
  if (!assumptions.length && !risks.length) return null;
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <section aria-labelledby="risks-h" className="min-w-0 rounded-lg border border-slate-200 p-3">
        <h4 id="risks-h" className="mb-2 flex items-center gap-1.5 text-sm font-semibold text-slate-900"><AlertTriangle className="h-4 w-4 text-amber-600" /> Risks</h4>
        {risks.length ? (
          <ul className="space-y-1.5 text-sm">
            {risks.map((r, i) => {
              const risk = typeof r === "string" ? { severity: "medium" as const, message: r } : r;
              return (
                <li key={i} className="flex gap-2">
                  <Badge tone={RISK_TONE[risk.severity]} className="h-fit shrink-0">{risk.severity}</Badge>
                  <span className="text-slate-700">{risk.message}</span>
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="text-sm text-slate-500">None identified.</p>
        )}
      </section>
      <section aria-labelledby="assumptions-h" className="min-w-0 rounded-lg border border-slate-200 p-3">
        <h4 id="assumptions-h" className="mb-2 flex items-center gap-1.5 text-sm font-semibold text-slate-900"><Info className="h-4 w-4 text-navy-600" /> Assumptions</h4>
        <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">{assumptions.map((a, i) => <li key={i}>{a}</li>)}</ul>
      </section>
    </div>
  );
}

/** Problems the server returned with a 409 PRECONDITION (e.g. missing cycle times), or null. */
export function problemsOf(error: unknown): string[] | null {
  if (error instanceof ApiError && Array.isArray((error.details as { problems?: unknown })?.problems)) return (error.details as { problems: string[] }).problems;
  return null;
}

export function ApprovalDialog({ open, onClose, title, message, noteRequired, confirmLabel = "Approve", loading, onConfirm, children }: {
  open: boolean;
  onClose: () => void;
  title: string;
  message: string;
  noteRequired?: boolean;
  confirmLabel?: string;
  loading?: boolean;
  onConfirm: (note: string) => void;
  children?: ReactNode;
}) {
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open) {
      setNote("");
      setError(null);
    }
  }, [open]);
  return (
    <Modal
      open={open}
      onClose={onClose}
      title={title}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button
            loading={loading}
            onClick={() => {
              if (noteRequired && !note.trim()) return setError("A note is required here");
              onConfirm(note.trim());
            }}
          >
            {confirmLabel}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <p className="text-sm text-slate-700">{message}</p>
        {children}
        <Field label={noteRequired ? "Note" : "Note (optional)"} required={noteRequired} error={error ?? undefined}>
          <Textarea value={note} onChange={(e) => setNote(e.target.value)} rows={3} />
        </Field>
      </div>
    </Modal>
  );
}
