import { useQuery } from "@tanstack/react-query";
import { Check, Download, Eye, Pencil, PlayCircle, Plus, X } from "lucide-react";
import { type FormEvent, useEffect, useMemo, useState } from "react";

import { useAuth } from "../../app/auth";
import { Badge, ConfidenceMeter, EnumBadge, PROVENANCE_TONES, REVIEW_TONES, SEVERITY_TONES } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { Checkbox, Field, Input, Select, Textarea } from "../../components/ui/Form";
import { Modal } from "../../components/ui/Modal";
import { Alert, EmptyState, ErrorState, Spinner } from "../../components/ui/States";
import type { Characteristic, Finding, Rfq } from "../../demo/types";
import { type AnalysisCharacteristic, type CharacteristicInput, analysisApi, documentApi } from "../../lib/backend";
import { formatDateTime, humanize } from "../../lib/format";
import { useAppMutation } from "../../lib/mutation";

const TYPES = ["linear_dim", "diameter", "radius", "angle", "thread", "surface_finish", "gdt", "material", "heat_treatment", "hardness", "coating", "envelope", "mass", "note", "general_tolerance"];
const LOW_CONFIDENCE = 0.7;

export const METHOD_LABELS: Record<string, string> = {
  pdf_text: "PDF text layer",
  ocr: "OCR",
  step: "STEP geometry",
  dxf: "DXF entities",
  llm: "LLM (cited)",
  rule: "Rule / formula",
  manual: "Manual entry",
};

export function formatCharacteristic(c: Characteristic): string {
  if (c.nominal_value === null) return c.text_value ?? "—";
  let text = `${c.characteristic_type === "diameter" ? "Ø" : ""}${c.nominal_value}`;
  if (c.fit_code) text += ` ${c.fit_code}`;
  if (c.upper_tol !== null && c.lower_tol !== null) {
    text += Number(c.upper_tol) === -Number(c.lower_tol) ? ` ±${c.upper_tol}` : ` (+${c.upper_tol} / ${c.lower_tol})`;
  }
  if (c.unit) text += ` ${c.unit}`;
  if (c.text_value && c.characteristic_type !== "material") text += ` · ${c.text_value}`;
  return text;
}

type CharForm = { label: string; characteristic_type: string; nominal_value: string; unit: string; upper_tol: string; lower_tol: string; fit_code: string; text_value: string; is_critical: boolean };

function toForm(c?: Characteristic): CharForm {
  return {
    label: c?.label ?? "",
    characteristic_type: c?.characteristic_type ?? "linear_dim",
    nominal_value: c?.nominal_value ?? "",
    unit: c?.unit ?? "mm",
    upper_tol: c?.upper_tol ?? "",
    lower_tol: c?.lower_tol ?? "",
    fit_code: c?.fit_code ?? "",
    text_value: c?.text_value ?? "",
    is_critical: c?.is_critical ?? false,
  };
}

function CharacteristicModal({ open, onClose, rfqId, editing }: { open: boolean; onClose: () => void; rfqId: string; editing: Characteristic | null }) {
  const [form, setForm] = useState<CharForm>(toForm());
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => {
    if (open) {
      setForm(toForm(editing ?? undefined));
      setErrors({});
    }
  }, [open, editing]);

  const mutation = useAppMutation(
    (f: CharForm) => {
      const blank = (v: string) => (v.trim() === "" ? null : v.trim());
      const values: CharacteristicInput = {
        label: f.label.trim(), characteristic_type: f.characteristic_type, nominal_value: blank(f.nominal_value), unit: blank(f.unit),
        upper_tol: blank(f.upper_tol), lower_tol: blank(f.lower_tol), fit_code: blank(f.fit_code), text_value: blank(f.text_value), is_critical: f.is_critical,
      };
      return editing ? analysisApi.correct(editing.id, values) : analysisApi.add(rfqId, values);
    },
    { success: editing ? "Correction saved; the original reading is kept for traceability" : "Characteristic added", onSuccess: onClose },
  );

  function submit(e: FormEvent) {
    e.preventDefault();
    const next: Record<string, string> = {};
    const isNum = (v: string) => v.trim() === "" || Number.isFinite(Number(v));
    if (!form.label.trim()) next.label = "Enter a label";
    if (!form.nominal_value.trim() && !form.text_value.trim()) next.nominal_value = "Enter a value or a text specification";
    if (!isNum(form.upper_tol)) next.upper_tol = "Must be a number";
    if (!isNum(form.lower_tol)) next.lower_tol = "Must be a number";
    if ((form.upper_tol.trim() === "") !== (form.lower_tol.trim() === "")) next.lower_tol = "Enter both tolerance limits or neither";
    setErrors(next);
    if (!Object.keys(next).length) mutation.mutate(form);
  }
  const set = (k: keyof CharForm) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setForm({ ...form, [k]: e.target.value });

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="lg"
      title={editing ? `Correct “${editing.label}”` : "Add characteristic manually"}
      description={editing ? `Read from the drawing as: ${editing.raw_text ?? "—"}` : "Use this when a value is missing from the analysis. It is recorded as user-entered."}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="char-form" loading={mutation.isPending}>{editing ? "Save correction" : "Add"}</Button>
        </>
      }
    >
      <form id="char-form" onSubmit={submit} className="grid gap-4 sm:grid-cols-6" noValidate>
        <Field label="Label" required error={errors.label} className="sm:col-span-4"><Input value={form.label} onChange={set("label")} /></Field>
        <Field label="Type" className="sm:col-span-2"><Select value={form.characteristic_type} onChange={set("characteristic_type")} options={TYPES.map((t) => ({ value: t, label: humanize(t) }))} /></Field>
        <Field label="Nominal" error={errors.nominal_value} className="sm:col-span-2"><Input value={form.nominal_value} onChange={set("nominal_value")} inputMode="decimal" /></Field>
        <Field label="Unit" className="sm:col-span-1"><Input value={form.unit} onChange={set("unit")} /></Field>
        <Field label="Fit" hint="e.g. H7" className="sm:col-span-1"><Input value={form.fit_code} onChange={set("fit_code")} /></Field>
        <Field label="Upper tol." error={errors.upper_tol} className="sm:col-span-1"><Input value={form.upper_tol} onChange={set("upper_tol")} inputMode="decimal" /></Field>
        <Field label="Lower tol." error={errors.lower_tol} className="sm:col-span-1"><Input value={form.lower_tol} onChange={set("lower_tol")} inputMode="decimal" /></Field>
        <Field label="Text specification" hint="For materials, notes, threads, coatings" className="sm:col-span-6"><Textarea value={form.text_value} onChange={set("text_value")} className="min-h-14" /></Field>
        <div className="sm:col-span-6"><Checkbox label="Critical characteristic (drives inspection and approval)" checked={form.is_critical} onChange={(e) => setForm({ ...form, is_critical: e.target.checked })} /></div>
      </form>
    </Modal>
  );
}

function FindingModal({ finding, onClose }: { finding: Finding | null; onClose: () => void }) {
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    setNote("");
    setError(null);
  }, [finding]);
  const mutation = useAppMutation(({ status }: { status: "resolved" | "waived" }) => analysisApi.resolveFinding(finding!.id, status, note.trim()), {
    success: (f) => `Finding ${f.status}`,
    onSuccess: onClose,
  });
  const act = (status: "resolved" | "waived") => {
    if (note.trim().length < 3) return setError("Record how this was resolved (e.g. the customer's answer)");
    mutation.mutate({ status });
  };
  return (
    <Modal
      open={Boolean(finding)}
      onClose={onClose}
      title="Close drawing finding"
      description={finding?.message}
      footer={
        <>
          <Button variant="secondary" onClick={() => act("waived")} disabled={mutation.isPending}>Waive</Button>
          <Button onClick={() => act("resolved")} loading={mutation.isPending}>Mark resolved</Button>
        </>
      }
    >
      <p className="mb-3 text-sm text-slate-600"><span className="font-medium text-slate-900">Suggested question:</span> {finding?.suggested_clarification}</p>
      <Field label="Resolution note" required error={error ?? undefined}>
        <Textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. Customer confirmed EN AW-6082-T6 by email on 12 Nov." />
      </Field>
    </Modal>
  );
}

/** The rendered drawing page with the region the value was read from highlighted. */
function SourceViewer({ characteristic, filename, onClose }: { characteristic: AnalysisCharacteristic | null; filename: string; onClose: () => void }) {
  const c = characteristic;
  const image = useQuery({
    queryKey: ["page-image", c?.source_document_id, c?.page],
    queryFn: () => analysisApi.pageImage(c!.source_document_id!, c!.page ?? 1),
    enabled: Boolean(c?.source_document_id),
    staleTime: Infinity,
    gcTime: 60_000,
  });
  useEffect(() => () => {
    if (image.data) URL.revokeObjectURL(image.data);
  }, [image.data]);
  const [x0 = 0, y0 = 0, x1 = 0, y1 = 0] = c?.bbox ?? [];
  return (
    <Modal open={Boolean(c)} onClose={onClose} size="lg" title={c ? `${c.label}: ${formatCharacteristic(c)}` : ""} description={c ? `${filename} · page ${c.page} · read as “${c.raw_text}” · ${METHOD_LABELS[c.method] ?? c.method} · ${Math.round((c.confidence ?? 0) * 100)}% confidence` : undefined}>
      {image.isPending ? (
        <Spinner label="Rendering page…" />
      ) : image.error ? (
        <ErrorState error={image.error} />
      ) : (
        <div className="relative w-full overflow-hidden rounded border border-slate-200 bg-white">
          <img src={image.data} alt={`Page ${c?.page} of ${filename}`} className="block w-full" />
          {c?.bbox && (
            <div
              aria-label="Source region"
              className="pointer-events-none absolute rounded-sm border-2 border-amber-500 bg-amber-300/25"
              style={{ left: `${x0 * 100}%`, top: `${y0 * 100}%`, width: `${(x1 - x0) * 100}%`, height: `${(y1 - y0) * 100}%`, boxShadow: "0 0 0 4px rgb(245 158 11 / 0.25)" }}
            />
          )}
        </div>
      )}
    </Modal>
  );
}

function downloadClarificationSheet(rfq: Rfq, findings: Finding[]) {
  const escape = (v: string) => `"${v.replace(/"/g, '""')}"`;
  const rows = [["#", "Severity", "Field", "Issue", "Question for customer"], ...findings.map((f, i) => [String(i + 1), f.severity, humanize(f.field), f.message, f.suggested_clarification])];
  const blob = new Blob(["﻿" + rows.map((r) => r.map(escape).join(",")).join("\r\n")], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${rfq.rfq_number}_clarifications.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

export function AnalysisTab({ rfq }: { rfq: Rfq }) {
  const { can } = useAuth();
  const analysis = useQuery({
    queryKey: ["analysis", rfq.id],
    queryFn: () => analysisApi.get(rfq.id),
    // Poll while a job is queued or running in the worker
    refetchInterval: (q) => (q.state.data?.run && ["queued", "running"].includes(q.state.data.run.status) ? 2000 : false),
  });
  const docs = useQuery({ queryKey: ["documents", rfq.id], queryFn: () => documentApi.list(rfq.id) });
  const [showHistory, setShowHistory] = useState(false);
  const [modal, setModal] = useState<{ open: boolean; editing: Characteristic | null }>({ open: false, editing: null });
  const [finding, setFinding] = useState<Finding | null>(null);
  const [viewing, setViewing] = useState<AnalysisCharacteristic | null>(null);
  const confirm = useAppMutation(analysisApi.confirm, { success: "Value confirmed" });
  const reject = useAppMutation(analysisApi.reject, { success: "Reading rejected" });
  const run = useAppMutation(() => analysisApi.start(rfq.id), { success: (j) => `Analysis started (${j.credits_charged} credits)` });

  const chars = useMemo(() => {
    const all = analysis.data?.characteristics ?? [];
    return showHistory ? all : all.filter((c) => c.review_status !== "corrected");
  }, [analysis.data, showHistory]);

  if (analysis.isPending) return <Spinner />;
  if (analysis.error) return <ErrorState error={analysis.error} onRetry={() => void analysis.refetch()} />;
  const { run: job, findings } = analysis.data;
  const docName = (id: string | null) => docs.data?.find((d) => d.id === id)?.filename ?? "Removed document";
  const pending = chars.filter((c) => c.review_status === "pending").length;
  const openFindings = findings.filter((f) => f.status === "open" && f.finding_type !== "info");
  const canReview = can("analysis:review");
  const busy = job && ["queued", "running"].includes(job.status);
  const drawings = (docs.data ?? []).filter((d) => ["drawing_pdf", "drawing_image", "dxf"].includes(d.kind));

  return (
    <div className="space-y-6">
      <Card>
        <CardBody className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="text-sm">
            {!job ? (
              <>
                <p className="font-medium text-slate-900">Not analysed yet</p>
                <p className="text-slate-500">
                  {drawings.length ? `${drawings.length} drawing(s) ready. Analysis reads the PDF text layer, OCRs scans and images, and parses DXF entities.` : "Upload a drawing (PDF, image or DXF) on the Documents tab first."}
                </p>
              </>
            ) : busy ? (
              <p className="font-medium text-slate-900">Analysis {job.status}… {job.progress_pct ? `${job.progress_pct}%` : ""}</p>
            ) : job.status === "failed" ? (
              <>
                <p className="font-medium text-red-700">Analysis failed · {formatDateTime(job.finished_at)}</p>
                <p className="text-slate-600">{job.error_message} Credits were refunded.</p>
              </>
            ) : (
              <>
                <p className="font-medium text-slate-900">Analysis finished · {formatDateTime(job.finished_at)}</p>
                <p className="text-slate-500">Methods: {job.methods.join(", ") || "—"} · {job.credits_charged} credits</p>
                {job.warnings.map((w) => <p key={w} className="text-amber-800">{w}</p>)}
              </>
            )}
          </div>
          <div className="flex shrink-0 flex-wrap gap-2">
            {pending > 0 && <Badge tone="warning">{pending} awaiting review</Badge>}
            {can("rfq:write") && drawings.length > 0 && (
              <Button variant={job ? "secondary" : "primary"} icon={<PlayCircle className="h-4 w-4" />} onClick={() => run.mutate(undefined)} loading={run.isPending} disabled={Boolean(busy)}>
                {job ? "Re-run analysis" : "Run analysis"}
              </Button>
            )}
            {canReview && <Button variant="secondary" icon={<Plus className="h-4 w-4" />} onClick={() => setModal({ open: true, editing: null })}>Add value</Button>}
          </div>
        </CardBody>
      </Card>

      {pending > 0 && canReview && (
        <Alert tone="warning" title="Engineering review required">
          Extracted and inferred values are not used for costing, feasibility or quality planning until an engineer confirms or corrects them. Use the eye icon to check each value against the drawing.
        </Alert>
      )}

      <Card>
        <CardHeader
          title="Extracted characteristics"
          description="Every value shows where it came from, how it was read, and how confident the reading is. Values are never guessed."
          actions={<label className="flex items-center gap-2 text-xs text-slate-600"><input type="checkbox" checked={showHistory} onChange={(e) => setShowHistory(e.target.checked)} className="rounded border-slate-300" /> Show corrected originals</label>}
        />
        {chars.length === 0 ? (
          <EmptyState title="No characteristics yet" description={job?.status === "succeeded" ? "Nothing readable was found. Add the key values from the drawing manually." : "Run the analysis, or add values manually."} />
        ) : (
          <div className="relative overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-left text-xs font-semibold tracking-wide text-slate-600 uppercase">
                <tr>
                  <th className="px-4 py-2.5">Characteristic</th><th className="px-4 py-2.5">Value</th><th className="px-4 py-2.5">Provenance</th><th className="px-4 py-2.5">Source</th><th className="px-4 py-2.5">Confidence</th><th className="px-4 py-2.5">Review</th>
                  <th className="px-4 py-2.5"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {chars.map((c) => (
                  <tr key={c.id} className={c.review_status === "corrected" || c.review_status === "rejected" ? "bg-slate-50 text-slate-400" : c.review_status === "pending" && c.confidence < LOW_CONFIDENCE ? "bg-amber-50/60" : undefined}>
                    <td className="px-4 py-3">
                      <p className="font-medium whitespace-nowrap text-slate-900">{c.label} {c.is_critical && <Badge tone="danger" className="ml-1">Critical</Badge>}</p>
                      <p className="text-xs text-slate-500">{humanize(c.characteristic_type)}</p>
                    </td>
                    <td className={`px-4 py-3 font-mono text-xs whitespace-nowrap ${c.review_status === "corrected" ? "line-through" : "text-slate-900"}`}>{formatCharacteristic(c)}</td>
                    <td className="px-4 py-3">
                      <EnumBadge value={c.provenance} tones={PROVENANCE_TONES} />
                      <p className="mt-0.5 text-xs text-slate-500">{METHOD_LABELS[c.method] ?? c.method}</p>
                    </td>
                    <td className="max-w-56 px-4 py-3 text-xs text-slate-600">
                      {c.source_document_id ? (
                        <>
                          <p className="truncate">{docName(c.source_document_id)}{c.page ? ` · p.${c.page}` : ""}</p>
                          {c.raw_text && <p className="truncate font-mono text-slate-500" title={c.raw_text}>“{c.raw_text}”</p>}
                        </>
                      ) : (
                        <p>Entered manually</p>
                      )}
                    </td>
                    <td className="px-4 py-3"><ConfidenceMeter value={c.confidence} /></td>
                    <td className="px-4 py-3">
                      <EnumBadge value={c.review_status} tones={REVIEW_TONES} />
                      {c.reviewed_by && <p className="mt-0.5 text-xs whitespace-nowrap text-slate-500">{c.reviewed_by}</p>}
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex gap-1">
                        {c.source_document_id && c.bbox && (
                          <button type="button" onClick={() => setViewing(c)} className="rounded p-1.5 text-slate-500 hover:bg-slate-100" aria-label={`Show ${c.label} on the drawing`} title="Show on drawing"><Eye className="h-4 w-4" /></button>
                        )}
                        {canReview && c.review_status === "pending" && (
                          <>
                            <button type="button" onClick={() => confirm.mutate(c.id)} className="rounded p-1.5 text-emerald-700 hover:bg-emerald-50" aria-label={`Confirm ${c.label}`} title="Confirm"><Check className="h-4 w-4" /></button>
                            <button type="button" onClick={() => setModal({ open: true, editing: c })} className="rounded p-1.5 text-navy-700 hover:bg-navy-50" aria-label={`Correct ${c.label}`} title="Correct"><Pencil className="h-4 w-4" /></button>
                            <button type="button" onClick={() => reject.mutate(c.id)} className="rounded p-1.5 text-red-600 hover:bg-red-50" aria-label={`Reject ${c.label}`} title="Reject"><X className="h-4 w-4" /></button>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card>
        <CardHeader
          title="Missing or conflicting information"
          description={openFindings.length ? `${openFindings.length} open finding${openFindings.length === 1 ? "" : "s"}` : "No open findings"}
          actions={openFindings.length > 0 && <Button variant="secondary" size="sm" icon={<Download className="h-3.5 w-3.5" />} onClick={() => downloadClarificationSheet(rfq, openFindings)}>Clarification sheet (CSV)</Button>}
        />
        {findings.length === 0 ? (
          <EmptyState title="No findings" description="Gap and conflict checks run with the drawing analysis." />
        ) : (
          <ul className="divide-y divide-slate-100">
            {findings.map((f) => (
              <li key={f.id} className="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-start sm:gap-4 sm:px-5">
                <div className="flex shrink-0 gap-1.5">
                  <EnumBadge value={f.severity} tones={SEVERITY_TONES} />
                  <Badge>{humanize(f.finding_type)}</Badge>
                </div>
                <div className="min-w-0 flex-1 text-sm">
                  <p className={f.status === "open" ? "text-slate-900" : "text-slate-500 line-through"}>{f.message}</p>
                  <p className="mt-0.5 text-xs text-slate-500">{f.finding_type === "info" ? f.suggested_clarification : `Ask: ${f.suggested_clarification}`}</p>
                  {f.resolution_note && <p className="mt-1 text-xs text-emerald-800">{humanize(f.status)}: {f.resolution_note}</p>}
                </div>
                {f.status === "open" && canReview && <Button size="sm" variant="secondary" onClick={() => setFinding(f)}>Close finding</Button>}
              </li>
            ))}
          </ul>
        )}
      </Card>

      <CharacteristicModal open={modal.open} editing={modal.editing} rfqId={rfq.id} onClose={() => setModal({ open: false, editing: null })} />
      <FindingModal finding={finding} onClose={() => setFinding(null)} />
      <SourceViewer characteristic={viewing} filename={docName(viewing?.source_document_id ?? null)} onClose={() => setViewing(null)} />
    </div>
  );
}
