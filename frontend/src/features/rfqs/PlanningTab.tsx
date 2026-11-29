import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, CopyPlus, Pencil, Plus, Trash2, Wand2, X } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";

import { useAuth } from "../../app/auth";
import { Badge, type Tone } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { Checkbox, Field, Input, Select } from "../../components/ui/Form";
import { ConfirmDialog, Modal } from "../../components/ui/Modal";
import { Alert, EmptyState, ErrorState, Spinner } from "../../components/ui/States";
import { MACHINE_OPERATIONS, MANUAL_OPERATIONS, OPERATION_TYPES, VENDOR_OPERATIONS } from "../../demo/rules";
import type { Rfq } from "../../demo/types";
import {
  type PlanOperation,
  type PlanOperationInput,
  type ProcessPlanRecord,
  type QualityPlanRecord,
  type QualityRow,
  type ResourceLine,
  currentDoc,
  engineeringApi,
  mastersApi,
} from "../../lib/backend";
import { humanize } from "../../lib/format";
import { useAppMutation } from "../../lib/mutation";
import { ApprovalDialog, AssumptionsAndRisks, DocStatusBadge, problemsOf } from "./engineering";

const needsMachine = (type: string, outsourced: boolean) => !outsourced && MACHINE_OPERATIONS.includes(type);
const isNum = (v: string) => v.trim() !== "" && Number.isFinite(Number(v)) && Number(v) >= 0;
const toInput = (o: PlanOperation): PlanOperationInput => ({ ...o });

type OpForm = { sequence: string; operation_type: string; description: string; machine_id: string; process_id: string; setup: string; cycle: string; is_outsourced: boolean; tools: PlanOperation["tools"]; otherTool: string; reason: string };

function OperationModal({ open, onClose, op, nextSequence, onSave, saving }: { open: boolean; onClose: () => void; op: PlanOperation | null; nextSequence: number; onSave: (op: PlanOperationInput) => void; saving: boolean }) {
  const machines = useQuery({ queryKey: ["machines"], queryFn: mastersApi.machines.list });
  const tools = useQuery({ queryKey: ["tools"], queryFn: mastersApi.tools.list });
  const processes = useQuery({ queryKey: ["processes"], queryFn: mastersApi.processes.list });
  const [form, setForm] = useState<OpForm | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => {
    if (!open) return;
    setErrors({});
    setForm(
      op
        ? { sequence: String(op.sequence), operation_type: op.operation_type, description: op.description, machine_id: op.machine_id ?? "", process_id: op.process_id ?? "", setup: op.setup_minutes ?? "", cycle: op.cycle_minutes ?? "", is_outsourced: op.is_outsourced, tools: op.tools, otherTool: "", reason: op.reason }
        : { sequence: String(nextSequence), operation_type: "turning", description: "", machine_id: "", process_id: "", setup: "", cycle: "", is_outsourced: false, tools: [], otherTool: "", reason: "" },
    );
  }, [open, op, nextSequence]);
  if (!form) return null;
  const set = (k: keyof OpForm) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setForm({ ...form, [k]: e.target.value });
  const capable = (machines.data ?? []).filter((m) => m.operations.includes(form.operation_type));
  const machineOp = needsMachine(form.operation_type, form.is_outsourced);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!form) return;
    const next: Record<string, string> = {};
    const seq = Number(form.sequence);
    if (!Number.isInteger(seq) || seq <= 0) next.sequence = "Whole number, e.g. 10";
    if (!form.description.trim()) next.description = "Describe the operation";
    if (form.setup.trim() && !isNum(form.setup)) next.setup = "Minutes ≥ 0, or leave blank";
    if (form.cycle.trim() && !isNum(form.cycle)) next.cycle = "Minutes ≥ 0, or leave blank";
    setErrors(next);
    if (Object.keys(next).length) return;
    onSave({
      id: op?.id,
      sequence: seq,
      operation_type: form.operation_type,
      description: form.description.trim(),
      machine_id: machineOp ? form.machine_id || null : null,
      process_id: form.is_outsourced ? form.process_id || null : null,
      setup_minutes: form.setup.trim() || null, // blank stays blank: times are never invented
      cycle_minutes: form.cycle.trim() || null,
      is_outsourced: form.is_outsourced,
      tools: form.tools,
      reason: op ? form.reason : "Added by engineer",
    });
  }

  const addTool = (tool: PlanOperation["tools"][number]) => setForm({ ...form, tools: [...form.tools.filter((t) => t.name !== tool.name), tool], otherTool: "" });

  return (
    <Modal open={open} onClose={onClose} size="lg" title={op ? `Edit operation ${op.sequence}` : "Add operation"}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="op-form" loading={saving}>Save operation</Button></>}>
      <form id="op-form" onSubmit={submit} className="grid gap-4 sm:grid-cols-4" noValidate>
        <Field label="Seq." required error={errors.sequence}><Input value={form.sequence} onChange={set("sequence")} inputMode="numeric" /></Field>
        <Field label="Operation type" className="sm:col-span-3">
          <Select value={form.operation_type} onChange={(e) => setForm({ ...form, operation_type: e.target.value, is_outsourced: VENDOR_OPERATIONS.includes(e.target.value) ? true : form.is_outsourced })} options={OPERATION_TYPES.map((t) => ({ value: t, label: humanize(t) }))} />
        </Field>
        <Field label="Description" required error={errors.description} className="sm:col-span-4"><Input value={form.description} onChange={set("description")} /></Field>
        <div className="sm:col-span-4"><Checkbox label="Outsourced to a vendor" checked={form.is_outsourced} onChange={(e) => setForm({ ...form, is_outsourced: e.target.checked })} /></div>
        {machineOp && (
          <Field label="Machine" hint={capable.length ? `${capable.length} machine(s) support ${humanize(form.operation_type).toLowerCase()}` : "No machine in the master supports this operation"} className="sm:col-span-2">
            <Select value={form.machine_id} onChange={set("machine_id")} placeholder="Not assigned" options={capable.map((m) => ({ value: m.id, label: `${m.name}${m.is_available ? "" : " (unavailable)"}` }))} />
          </Field>
        )}
        {form.is_outsourced && (
          <Field label="Vendor process" hint="Links the rate from the process master" className="sm:col-span-2">
            <Select value={form.process_id} onChange={set("process_id")} placeholder="Not in master" options={(processes.data ?? []).map((p) => ({ value: p.id, label: p.name }))} />
          </Field>
        )}
        <Field label="Setup (min)" error={errors.setup} hint="Blank until known"><Input value={form.setup} onChange={set("setup")} inputMode="decimal" /></Field>
        <Field label="Cycle (min/pc)" error={errors.cycle} hint="Blank until known"><Input value={form.cycle} onChange={set("cycle")} inputMode="decimal" /></Field>
        <div className="sm:col-span-4">
          <p className="mb-1.5 text-sm font-medium text-slate-700">Cutting tools</p>
          <div className="mb-2 flex flex-wrap gap-1.5">
            {form.tools.length === 0 && <span className="text-xs text-slate-500">None listed.</span>}
            {form.tools.map((t) => (
              <span key={t.name} className="inline-flex items-center gap-1 rounded bg-slate-100 px-2 py-0.5 text-xs">
                {t.name}{!t.tool_id && <span className="text-amber-700">(not in master)</span>}
                <button type="button" aria-label={`Remove ${t.name}`} onClick={() => setForm({ ...form, tools: form.tools.filter((x) => x.name !== t.name) })} className="text-slate-500 hover:text-red-600"><X className="h-3 w-3" /></button>
              </span>
            ))}
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            <Select aria-label="Add tool from master" value="" onChange={(e) => { const t = tools.data?.find((x) => x.id === e.target.value); if (t) addTool({ tool_id: t.id, name: t.name }); }} placeholder="Add tool from master…" options={(tools.data ?? []).map((t) => ({ value: t.id, label: `${t.name}${t.in_stock ? "" : " (not in stock)"}` }))} />
            <div className="flex gap-2">
              <Input aria-label="Other tool" value={form.otherTool} onChange={set("otherTool")} placeholder="Other tool (not in master)" />
              <Button type="button" variant="secondary" size="sm" disabled={!form.otherTool.trim()} onClick={() => addTool({ tool_id: null, name: form.otherTool.trim() })}>Add</Button>
            </div>
          </div>
        </div>
      </form>
    </Modal>
  );
}

const STOCK: Record<ResourceLine["status"], { tone: Tone; text: string }> = {
  in_stock: { tone: "success", text: "In stock" },
  not_in_stock: { tone: "warning", text: "Not in stock" },
  not_in_master: { tone: "warning", text: "Not in master" },
  missing: { tone: "danger", text: "Missing" },
};

function Resources({ plan }: { plan: ProcessPlanRecord }) {
  const res = useQuery({ queryKey: ["resources", plan.id, plan.version], queryFn: () => engineeringApi.resources(plan.id) });
  if (res.isPending) return <Spinner />;
  if (res.error) return <ErrorState error={res.error} onRetry={() => void res.refetch()} />;
  const r = res.data;
  const list = (title: string, lines: ResourceLine[], empty: string) => (
    <Card>
      <CardHeader title={title} description={`${lines.length} item(s)`} />
      <CardBody>
        {lines.length ? (
          <ul className="space-y-2 text-sm">
            {lines.map((l) => (
              <li key={l.name + l.used_for.join()} className="flex flex-wrap items-start justify-between gap-2">
                <span className="min-w-0"><span className="text-slate-900">{l.name}</span><span className="block text-xs text-slate-500">{l.used_for.join(", ")}{l.note && ` · ${l.note}`}</span></span>
                <Badge tone={STOCK[l.status].tone}>{STOCK[l.status].text}</Badge>
              </li>
            ))}
          </ul>
        ) : <p className="text-sm text-slate-500">{empty}</p>}
      </CardBody>
    </Card>
  );
  return (
    <div className="space-y-4">
      <div className="grid gap-6 lg:grid-cols-3">
        {list("Tool requirements", r.tools, "No tools listed yet.")}
        {list("Gauge requirements", r.gauges, "No confirmed fits, threads, finishes or toleranced dimensions yet.")}
        <Card>
          <CardHeader title="To procure" description="Missing, not in stock or not in the masters" />
          <CardBody>
            {r.to_procure.length ? <ul className="space-y-1.5 text-sm text-amber-900">{r.to_procure.map((t) => <li key={t}>• {t}</li>)}</ul>
              : <p className="flex items-center gap-2 text-sm text-emerald-800"><CheckCircle2 className="h-4 w-4" /> Everything required is in stock.</p>}
          </CardBody>
        </Card>
      </div>
      <AssumptionsAndRisks assumptions={r.assumptions} risks={[]} />
    </div>
  );
}

const EMPTY_ROW: QualityRow = { characteristic_id: null, characteristic: "", specification: "", method: "Measurement", gauge: "", sample_size: "1", frequency: "First piece + 1 per shift", stage: "in_process", is_critical: false, source: "user_entered" };

function QualityModal({ open, onClose, row, onSave, saving }: { open: boolean; onClose: () => void; row: QualityRow | null; onSave: (row: QualityRow) => void; saving: boolean }) {
  const [form, setForm] = useState<QualityRow>(EMPTY_ROW);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open) {
      setForm(row ?? EMPTY_ROW);
      setError(null);
    }
  }, [open, row]);
  const set = (k: keyof QualityRow) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setForm({ ...form, [k]: e.target.value });
  return (
    <Modal open={open} onClose={onClose} title={row ? "Edit inspection row" : "Add inspection row"}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={saving} onClick={() => { if (!form.characteristic.trim() || !form.specification.trim() || !form.method.trim() || !form.sample_size.trim() || !form.frequency.trim()) return setError("Characteristic, specification, method, sample size and frequency are required"); onSave(form); }}>Save</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        {error && <p role="alert" className="text-sm text-red-600 sm:col-span-2">{error}</p>}
        <Field label="Characteristic" required><Input value={form.characteristic} onChange={set("characteristic")} /></Field>
        <Field label="Specification" required><Input value={form.specification} onChange={set("specification")} /></Field>
        <Field label="Method" required><Input value={form.method} onChange={set("method")} /></Field>
        <Field label="Gauge / instrument"><Input value={form.gauge} onChange={set("gauge")} /></Field>
        <Field label="Sample size" required><Input value={form.sample_size} onChange={set("sample_size")} /></Field>
        <Field label="Frequency" required><Input value={form.frequency} onChange={set("frequency")} /></Field>
        <Field label="Stage"><Select value={form.stage} onChange={set("stage")} options={[{ value: "incoming", label: "Incoming" }, { value: "in_process", label: "In-process" }, { value: "final", label: "Final" }]} /></Field>
        <div className="flex items-end"><Checkbox label="Critical" checked={form.is_critical} onChange={(e) => setForm({ ...form, is_critical: e.target.checked })} /></div>
      </div>
    </Modal>
  );
}

function QualitySection({ rfq }: { rfq: Rfq }) {
  const { can } = useAuth();
  const plans = useQuery({ queryKey: ["quality", rfq.id], queryFn: () => engineeringApi.quality(rfq.id) });
  const [modal, setModal] = useState<{ open: boolean; index: number | null }>({ open: false, index: null });
  const [approving, setApproving] = useState(false);
  const q: QualityPlanRecord | null = currentDoc(plans.data);
  const generate = useAppMutation(() => engineeringApi.generateQuality(rfq.id), { success: (p) => `${p.items.length} inspection rows generated from confirmed characteristics (v${p.version})` });
  const save = useAppMutation((items: QualityRow[]) => engineeringApi.updateQuality(q!.id, items), { success: "Quality plan saved", onSuccess: () => setModal({ open: false, index: null }) });
  const revise = useAppMutation(() => engineeringApi.reviseQuality(q!.id), { success: (p) => `Revision v${p.version} started` });
  const approve = useAppMutation((note: string) => engineeringApi.approveQuality(q!.id, note), { success: "Quality plan approved", onSuccess: () => setApproving(false) });
  if (plans.isPending) return <Spinner />;
  if (plans.error) return <ErrorState error={plans.error} onRetry={() => void plans.refetch()} />;
  const canEdit = can("rfq:write");
  const draft = q?.status === "draft";
  const items = q?.items ?? [];

  return (
    <Card>
      <CardHeader
        title="Quality plan"
        description={q ? <span className="flex flex-wrap items-center gap-2">Version {q.version} <DocStatusBadge doc={q} /></span> : "Inspection characteristics, methods, gauges and frequencies"}
        actions={
          <>
            {canEdit && (!q || draft) && <Button size="sm" variant="secondary" icon={<Wand2 className="h-3.5 w-3.5" />} onClick={() => generate.mutate(undefined)} loading={generate.isPending}>{q ? "Regenerate" : "Generate from drawing"}</Button>}
            {canEdit && draft && <Button size="sm" variant="secondary" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setModal({ open: true, index: null })}>Add row</Button>}
            {canEdit && q?.status === "approved" && <Button size="sm" variant="secondary" icon={<CopyPlus className="h-3.5 w-3.5" />} onClick={() => revise.mutate(undefined)} loading={revise.isPending}>Start revision</Button>}
            {draft && can("engineering:approve") && <Button size="sm" onClick={() => setApproving(true)}>Approve quality plan</Button>}
          </>
        }
      />
      {!q ? (
        <EmptyState title="No quality plan yet" description="Rows are generated from engineer-confirmed critical, toleranced and specified characteristics, then adjusted." />
      ) : (
        <>
          <div className="relative overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-left text-xs font-semibold tracking-wide text-slate-600 uppercase">
                <tr>
                  <th className="px-4 py-2.5">Characteristic</th><th className="px-4 py-2.5">Specification</th><th className="px-4 py-2.5">Method / gauge</th><th className="px-4 py-2.5">Sample · frequency</th><th className="px-4 py-2.5">Stage</th>
                  {canEdit && draft && <th className="px-4 py-2.5"><span className="sr-only">Actions</span></th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {items.map((r, i) => (
                  <tr key={r.id ?? i}>
                    <td className="px-4 py-3 font-medium whitespace-nowrap text-slate-900">{r.characteristic} {r.is_critical && <Badge tone="danger" className="ml-1">Critical</Badge>}<span className="block text-xs font-normal text-slate-500">{humanize(r.source)}</span></td>
                    <td className="px-4 py-3 font-mono text-xs">{r.specification}</td>
                    <td className="px-4 py-3"><p>{r.method}</p><p className="text-xs text-slate-500">{r.gauge}</p></td>
                    <td className="px-4 py-3 text-xs">{r.sample_size} · {r.frequency}</td>
                    <td className="px-4 py-3"><Badge>{humanize(r.stage)}</Badge></td>
                    {canEdit && draft && (
                      <td className="px-4 py-3">
                        <div className="flex gap-1">
                          <button type="button" onClick={() => setModal({ open: true, index: i })} className="rounded p-1.5 text-slate-500 hover:bg-slate-100" aria-label={`Edit ${r.characteristic}`}><Pencil className="h-4 w-4" /></button>
                          <button type="button" onClick={() => save.mutate(items.filter((_, j) => j !== i))} className="rounded p-1.5 text-slate-500 hover:bg-red-50 hover:text-red-600" aria-label={`Delete ${r.characteristic}`}><Trash2 className="h-4 w-4" /></button>
                        </div>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="p-4 sm:p-5"><AssumptionsAndRisks assumptions={q.assumptions} risks={q.risks} /></div>
        </>
      )}
      <QualityModal open={modal.open} row={modal.index === null ? null : items[modal.index] ?? null} saving={save.isPending} onClose={() => setModal({ open: false, index: null })}
        onSave={(row) => save.mutate(modal.index === null ? [...items, row] : items.map((r, j) => (j === modal.index ? row : r)))} />
      <ApprovalDialog open={approving} onClose={() => setApproving(false)} title={`Approve quality plan v${q?.version}`} message="Approving locks this version. Later changes start a new revision." loading={approve.isPending} onConfirm={(note) => approve.mutate(note)} />
    </Card>
  );
}

export function PlanningTab({ rfq }: { rfq: Rfq }) {
  const { can } = useAuth();
  const plans = useQuery({ queryKey: ["plans", rfq.id], queryFn: () => engineeringApi.plans(rfq.id) });
  const machines = useQuery({ queryKey: ["machines"], queryFn: mastersApi.machines.list });
  const processes = useQuery({ queryKey: ["processes"], queryFn: mastersApi.processes.list });
  const [opModal, setOpModal] = useState<{ open: boolean; op: PlanOperation | null }>({ open: false, op: null });
  const [toDelete, setToDelete] = useState<PlanOperation | null>(null);
  const [approving, setApproving] = useState(false);
  const plan = currentDoc(plans.data);

  const generate = useAppMutation(() => engineeringApi.generatePlan(rfq.id), { success: "Plan generated from the template and confirmed drawing values. Enter setup and cycle times." });
  const saveOps = useAppMutation((ops: PlanOperationInput[]) => engineeringApi.updatePlan(plan!.id, { operations: ops, notes: plan!.notes }), { success: (p) => `Plan v${p.version} saved` });
  const revise = useAppMutation(() => engineeringApi.revisePlan(plan!.id), { success: (p) => `Revision v${p.version} started` });
  const approve = useAppMutation((note: string) => engineeringApi.approvePlan(plan!.id, note), { success: "Process plan approved", onSuccess: () => setApproving(false) });

  if (plans.isPending) return <Spinner />;
  if (plans.error) return <ErrorState error={plans.error} onRetry={() => void plans.refetch()} />;
  const canEdit = can("rfq:write");
  const draft = plan?.status === "draft";
  const machineName = (id: string | null) => machines.data?.find((m) => m.id === id)?.name;
  const processName = (id: string | null) => processes.data?.find((p) => p.id === id)?.name;
  const ops = plan ? [...plan.operations].sort((a, b) => a.sequence - b.sequence) : [];
  const total = (k: "setup_minutes" | "cycle_minutes") => ops.reduce((acc, o) => acc + Number(o[k] ?? 0), 0);
  const missingTime = (o: PlanOperation) => needsMachine(o.operation_type, o.is_outsourced) && (o.setup_minutes === null || o.cycle_minutes === null || Number(o.cycle_minutes) <= 0);
  const problems = problemsOf(approve.error);

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader
          title="Process plan"
          description={plan ? <span className="flex flex-wrap items-center gap-2">Version {plan.version} <DocStatusBadge doc={plan} /></span> : "Operation sequence, machines, times and tools"}
          actions={
            plan && (
              <>
                {canEdit && draft && <Button size="sm" variant="secondary" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setOpModal({ open: true, op: null })}>Add operation</Button>}
                {canEdit && plan.status === "approved" && <Button size="sm" variant="secondary" icon={<CopyPlus className="h-3.5 w-3.5" />} onClick={() => revise.mutate(undefined)} loading={revise.isPending}>Start revision</Button>}
                {draft && can("engineering:approve") && <Button size="sm" onClick={() => setApproving(true)}>Approve plan</Button>}
              </>
            )
          }
        />
        {!plan ? (
          <EmptyState
            title="No process plan yet"
            description={`Generated from the ${rfq.part_family} template plus the confirmed drawing values (threads, heat treatment, coatings), with capable machines picked from your master. Setup and cycle times stay blank for the engineer.`}
            action={canEdit && <Button icon={<Wand2 className="h-4 w-4" />} onClick={() => generate.mutate(undefined)} loading={generate.isPending}>Generate plan</Button>}
          />
        ) : (
          <>
            {problems && <div className="px-4 pt-4 sm:px-5"><Alert tone="warning" title="Not ready for approval"><ul className="list-disc pl-5">{problems.map((p) => <li key={p}>{p}</li>)}</ul></Alert></div>}
            {plan.status === "approved" && canEdit && <div className="px-4 pt-4 sm:px-5"><Alert tone="info">Approved plans are locked. Start a revision to change it; the revision needs approval again.</Alert></div>}
            <div className="relative overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-sm">
                <thead className="bg-slate-50 text-left text-xs font-semibold tracking-wide text-slate-600 uppercase">
                  <tr>
                    <th className="px-4 py-2.5">Seq.</th><th className="px-4 py-2.5">Operation</th><th className="px-4 py-2.5">Machine / vendor</th>
                    <th className="px-4 py-2.5 text-right">Setup</th><th className="px-4 py-2.5 text-right">Cycle</th><th className="px-4 py-2.5">Tools</th>
                    {canEdit && draft && <th className="px-4 py-2.5"><span className="sr-only">Actions</span></th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {ops.map((o) => (
                    <tr key={o.id}>
                      <td className="px-4 py-3 font-medium text-slate-900">{o.sequence}</td>
                      <td className="min-w-48 px-4 py-3">
                        <p className="font-medium text-slate-900">{humanize(o.operation_type)}</p>
                        <p className="text-xs text-slate-600">{o.description}</p>
                        {o.reason && <p className="text-xs text-slate-400">{o.reason}</p>}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap">
                        {o.is_outsourced ? <><Badge tone="info">Outsourced</Badge><span className="block text-xs text-slate-500">{processName(o.process_id) ?? "Vendor not in master"}</span></>
                          : MANUAL_OPERATIONS.includes(o.operation_type) ? <span className="text-slate-400">Manual</span>
                          : machineName(o.machine_id) ?? <Badge tone="warning">Assign machine</Badge>}
                      </td>
                      <td className="px-4 py-3 text-right whitespace-nowrap tabular-nums">{o.setup_minutes !== null ? `${Number(o.setup_minutes)} min` : missingTime(o) ? <Badge tone="warning">Enter time</Badge> : "—"}</td>
                      <td className="px-4 py-3 text-right whitespace-nowrap tabular-nums">{o.cycle_minutes !== null && Number(o.cycle_minutes) > 0 ? `${Number(o.cycle_minutes)} min` : missingTime(o) ? <Badge tone="warning">Enter time</Badge> : "—"}</td>
                      <td className="max-w-64 px-4 py-3 text-xs text-slate-600">{o.tools.map((t) => <span key={t.name} className="mr-1 mb-1 inline-block rounded bg-slate-100 px-1.5 py-0.5">{t.name}</span>)}</td>
                      {canEdit && draft && (
                        <td className="px-4 py-3">
                          <div className="flex gap-1">
                            <button type="button" onClick={() => setOpModal({ open: true, op: o })} className="rounded p-1.5 text-slate-500 hover:bg-slate-100" aria-label={`Edit operation ${o.sequence}`}><Pencil className="h-4 w-4" /></button>
                            <button type="button" onClick={() => setToDelete(o)} className="rounded p-1.5 text-slate-500 hover:bg-red-50 hover:text-red-600" aria-label={`Delete operation ${o.sequence}`}><Trash2 className="h-4 w-4" /></button>
                          </div>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
                <tfoot className="bg-slate-50 text-sm font-medium text-slate-700">
                  <tr>
                    <td className="px-4 py-2.5" colSpan={3}>Total (entered times)</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{Math.round(total("setup_minutes") * 100) / 100} min</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{Math.round(total("cycle_minutes") * 1000) / 1000} min</td>
                    <td colSpan={canEdit && draft ? 2 : 1} />
                  </tr>
                </tfoot>
              </table>
            </div>
            <div className="p-4 sm:p-5"><AssumptionsAndRisks assumptions={plan.assumptions} risks={plan.risks} /></div>
          </>
        )}
      </Card>

      {plan && <Resources plan={plan} />}
      <QualitySection rfq={rfq} />

      <OperationModal open={opModal.open} op={opModal.op} saving={saveOps.isPending} nextSequence={(ops.at(-1)?.sequence ?? 0) + 10} onClose={() => setOpModal({ open: false, op: null })}
        onSave={(op) => saveOps.mutate([...ops.filter((o) => o.id !== op.id).map(toInput), op], { onSuccess: () => setOpModal({ open: false, op: null }) })} />
      <ConfirmDialog open={Boolean(toDelete)} onClose={() => setToDelete(null)} onConfirm={() => toDelete && saveOps.mutate(ops.filter((o) => o.id !== toDelete.id).map(toInput), { onSuccess: () => setToDelete(null) })}
        title={`Delete operation ${toDelete?.sequence}?`} message="The operation is removed from this draft plan." confirmLabel="Delete" danger loading={saveOps.isPending} />
      <ApprovalDialog open={approving} onClose={() => setApproving(false)} title={`Approve process plan v${plan?.version}`} message="Every machining operation needs a machine and setup and cycle times. Approving locks this version and supersedes the previously approved one." loading={approve.isPending} onConfirm={(note) => approve.mutate(note, { onSettled: () => setApproving(false) })} />
    </div>
  );
}
