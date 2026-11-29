import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, Pencil, Plus, Trash2, Wand2 } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";

import { useAuth, useUser } from "../../app/auth";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { Checkbox, Field, Input, Select } from "../../components/ui/Form";
import { ConfirmDialog, Modal } from "../../components/ui/Modal";
import { Alert, EmptyState, Spinner } from "../../components/ui/States";
import { OPERATION_TYPES } from "../../demo/rules";
import {
  approvePlan,
  deleteQualityItem,
  generatePlan,
  generateQualityPlan,
  getPlanning,
  listMachines,
  savePlanOperations,
  saveQualityItem,
} from "../../demo/service";
import { newId } from "../../demo/store";
import type { Operation, QualityItem, Rfq } from "../../demo/types";
import { analysisApi } from "../../lib/backend";
import { formatDateTime, humanize } from "../../lib/format";
import { useAppMutation } from "../../lib/mutation";

type OpForm = { sequence: string; operation_type: string; description: string; machine_id: string; setup_time_min: string; cycle_time_min: string; tools: string; gauges: string; is_outsourced: boolean };

const splitList = (s: string) => s.split(/[;\n]/).map((x) => x.trim()).filter(Boolean);

function OperationModal({ open, onClose, op, nextSequence, onSave }: { open: boolean; onClose: () => void; op: Operation | null; nextSequence: number; onSave: (op: Operation) => void }) {
  const machines = useQuery({ queryKey: ["machines"], queryFn: listMachines });
  const [form, setForm] = useState<OpForm | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => {
    if (!open) return;
    setErrors({});
    setForm(
      op
        ? { sequence: String(op.sequence), operation_type: op.operation_type, description: op.description, machine_id: op.machine_id ?? "", setup_time_min: String(op.setup_time_min), cycle_time_min: String(op.cycle_time_min), tools: op.tools.join("; "), gauges: op.gauges.join("; "), is_outsourced: op.is_outsourced }
        : { sequence: String(nextSequence), operation_type: "turning", description: "", machine_id: "", setup_time_min: "0", cycle_time_min: "0", tools: "", gauges: "", is_outsourced: false },
    );
  }, [open, op, nextSequence]);
  if (!form) return null;
  const set = (k: keyof OpForm) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setForm({ ...form, [k]: e.target.value });
  const capable = (machines.data ?? []).filter((m) => m.operations.includes(form.operation_type));

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!form) return;
    const next: Record<string, string> = {};
    const seq = Number(form.sequence);
    const setup = Number(form.setup_time_min);
    const cycle = Number(form.cycle_time_min);
    if (!Number.isInteger(seq) || seq <= 0) next.sequence = "Whole number, e.g. 10";
    if (!form.description.trim()) next.description = "Describe the operation";
    if (!Number.isFinite(setup) || setup < 0) next.setup_time_min = "Minutes ≥ 0";
    if (!Number.isFinite(cycle) || cycle < 0) next.cycle_time_min = "Minutes ≥ 0";
    setErrors(next);
    if (Object.keys(next).length) return;
    onSave({ id: op?.id ?? newId("op"), sequence: seq, operation_type: form.operation_type, description: form.description.trim(), machine_id: form.is_outsourced ? null : form.machine_id || null, setup_time_min: setup, cycle_time_min: cycle, tools: splitList(form.tools), gauges: splitList(form.gauges), is_outsourced: form.is_outsourced });
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="lg"
      title={op ? `Edit operation ${op.sequence}` : "Add operation"}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="op-form">Save operation</Button>
        </>
      }
    >
      <form id="op-form" onSubmit={submit} className="grid gap-4 sm:grid-cols-4" noValidate>
        <Field label="Seq." required error={errors.sequence}>
          <Input value={form.sequence} onChange={set("sequence")} inputMode="numeric" />
        </Field>
        <Field label="Operation" className="sm:col-span-3">
          <Select value={form.operation_type} onChange={set("operation_type")} options={OPERATION_TYPES.map((t) => ({ value: t, label: humanize(t) }))} />
        </Field>
        <Field label="Description" required error={errors.description} className="sm:col-span-4">
          <Input value={form.description} onChange={set("description")} />
        </Field>
        <div className="sm:col-span-4">
          <Checkbox label="Outsourced to a vendor" checked={form.is_outsourced} onChange={(e) => setForm({ ...form, is_outsourced: e.target.checked })} />
        </div>
        {!form.is_outsourced && (
          <Field label="Machine" hint={capable.length ? `${capable.length} machine(s) support this operation` : "No machine in the master supports this operation"} className="sm:col-span-2">
            <Select value={form.machine_id} onChange={set("machine_id")} placeholder="Manual / no machine" options={capable.map((m) => ({ value: m.id, label: `${m.name}${m.is_available ? "" : " (unavailable)"}` }))} />
          </Field>
        )}
        <Field label="Setup (min)" error={errors.setup_time_min}>
          <Input value={form.setup_time_min} onChange={set("setup_time_min")} inputMode="decimal" />
        </Field>
        <Field label="Cycle (min/pc)" error={errors.cycle_time_min}>
          <Input value={form.cycle_time_min} onChange={set("cycle_time_min")} inputMode="decimal" />
        </Field>
        <Field label="Cutting tools" hint="Separate with semicolons" className="sm:col-span-4">
          <Input value={form.tools} onChange={set("tools")} placeholder="CNMG 120408 insert; Boring bar S16R" />
        </Field>
        <Field label="Gauges" hint="Separate with semicolons" className="sm:col-span-4">
          <Input value={form.gauges} onChange={set("gauges")} placeholder="Ø40 H7 plug gauge (GO/NO-GO)" />
        </Field>
      </form>
    </Modal>
  );
}

function QualityModal({ open, onClose, rfqId, item }: { open: boolean; onClose: () => void; rfqId: string; item: QualityItem | null }) {
  const empty: Omit<QualityItem, "id"> = { rfq_id: rfqId, characteristic: "", specification: "", method: "Measurement", gauge: "", sample_size: "1", frequency: "First piece + 1 per shift", stage: "in_process", is_critical: false };
  const [form, setForm] = useState(empty);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open) {
      setForm(item ?? empty);
      setError(null);
    }
  }, [open, item]); // eslint-disable-line react-hooks/exhaustive-deps
  const mutation = useAppMutation(saveQualityItem, { success: "Inspection row saved", onSuccess: onClose });
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setForm({ ...form, [k]: e.target.value });
  return (
    <Modal
      open={open}
      onClose={onClose}
      title={item ? "Edit inspection row" : "Add inspection row"}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button
            loading={mutation.isPending}
            onClick={() => {
              if (!form.characteristic.trim() || !form.specification.trim()) return setError("Characteristic and specification are required");
              mutation.mutate(form);
            }}
          >
            Save
          </Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        {error && <p role="alert" className="text-sm text-red-600 sm:col-span-2">{error}</p>}
        <Field label="Characteristic" required><Input value={form.characteristic} onChange={set("characteristic")} /></Field>
        <Field label="Specification" required><Input value={form.specification} onChange={set("specification")} /></Field>
        <Field label="Method"><Input value={form.method} onChange={set("method")} /></Field>
        <Field label="Gauge / instrument"><Input value={form.gauge} onChange={set("gauge")} /></Field>
        <Field label="Sample size"><Input value={form.sample_size} onChange={set("sample_size")} /></Field>
        <Field label="Frequency"><Input value={form.frequency} onChange={set("frequency")} /></Field>
        <Field label="Stage">
          <Select value={form.stage} onChange={set("stage")} options={[{ value: "incoming", label: "Incoming" }, { value: "in_process", label: "In-process" }, { value: "final", label: "Final" }]} />
        </Field>
        <div className="flex items-end"><Checkbox label="Critical" checked={form.is_critical} onChange={(e) => setForm({ ...form, is_critical: e.target.checked })} /></div>
      </div>
    </Modal>
  );
}

export function PlanningTab({ rfq }: { rfq: Rfq }) {
  const { can } = useAuth();
  const user = useUser();
  const planning = useQuery({ queryKey: ["planning", rfq.id], queryFn: () => getPlanning(rfq.id) });
  const machines = useQuery({ queryKey: ["machines"], queryFn: listMachines });
  const [opModal, setOpModal] = useState<{ open: boolean; op: Operation | null }>({ open: false, op: null });
  const [toDelete, setToDelete] = useState<Operation | null>(null);
  const [qModal, setQModal] = useState<{ open: boolean; item: QualityItem | null }>({ open: false, item: null });

  const generate = useAppMutation(() => generatePlan(rfq.id), { success: "Template plan created. Enter setup and cycle times for each operation." });
  const saveOps = useAppMutation((ops: Operation[]) => savePlanOperations(rfq.id, ops), { success: (p) => `Plan v${p.version} saved` });
  const approve = useAppMutation(() => approvePlan(rfq.id, user.full_name), { success: "Process plan approved" });
  const genQuality = useAppMutation(async () => generateQualityPlan(rfq.id, (await analysisApi.get(rfq.id)).characteristics), { success: (rows) => `${rows.length} inspection rows generated from confirmed characteristics` });
  const delQuality = useAppMutation(deleteQualityItem, { success: "Inspection row removed" });

  if (planning.isPending) return <Spinner />;
  const { plan, quality, inventory } = planning.data!;
  const canEdit = can("rfq:write");
  const machineName = (id: string | null) => machines.data?.find((m) => m.id === id)?.name;
  const ops = plan ? [...plan.operations].sort((a, b) => a.sequence - b.sequence) : [];
  const owned = new Set(inventory);
  const allTools = [...new Set(ops.flatMap((o) => o.tools))];
  const allGauges = [...new Set(ops.flatMap((o) => o.gauges))];
  const missing = [...allTools, ...allGauges].filter((t) => !owned.has(t));
  const totals = ops.reduce((acc, o) => ({ setup: acc.setup + o.setup_time_min, cycle: acc.cycle + o.cycle_time_min }), { setup: 0, cycle: 0 });

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader
          title="Process plan"
          description={plan ? `Version ${plan.version} · ${plan.status === "approved" ? `approved by ${plan.approved_by} on ${formatDateTime(plan.approved_at)}` : "draft"}` : "Operation sequence, machines, times, tools and gauges"}
          actions={
            plan && (
              <>
                {plan.status === "approved" ? <Badge tone="success"><CheckCircle2 className="h-3 w-3" /> Approved</Badge> : <Badge tone="warning">Draft</Badge>}
                {canEdit && <Button size="sm" variant="secondary" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setOpModal({ open: true, op: null })}>Add operation</Button>}
                {plan.status === "draft" && can("engineering:approve") && <Button size="sm" onClick={() => approve.mutate(undefined)} loading={approve.isPending}>Approve plan</Button>}
              </>
            )
          }
        />
        {!plan ? (
          <EmptyState
            title="No process plan yet"
            description={`Start from the ${rfq.part_family} template. Setup and cycle times are left blank for the engineer to enter; they are never guessed.`}
            action={canEdit && <Button icon={<Wand2 className="h-4 w-4" />} onClick={() => generate.mutate(undefined)} loading={generate.isPending}>Create from template</Button>}
          />
        ) : (
          <>
            {plan.status === "approved" && canEdit && (
              <div className="px-4 pt-4 sm:px-5"><Alert tone="info">Editing an approved plan creates a new draft version that needs approval again.</Alert></div>
            )}
            <div className="relative overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-sm">
                <thead className="bg-slate-50 text-left text-xs font-semibold tracking-wide text-slate-600 uppercase">
                  <tr>
                    <th className="px-4 py-2.5">Seq.</th>
                    <th className="px-4 py-2.5">Operation</th>
                    <th className="px-4 py-2.5">Machine</th>
                    <th className="px-4 py-2.5 text-right">Setup</th>
                    <th className="px-4 py-2.5 text-right">Cycle</th>
                    <th className="px-4 py-2.5">Tools & gauges</th>
                    {canEdit && <th className="px-4 py-2.5"><span className="sr-only">Actions</span></th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {ops.map((o) => (
                    <tr key={o.id}>
                      <td className="px-4 py-3 font-medium text-slate-900">{o.sequence}</td>
                      <td className="px-4 py-3">
                        <p className="font-medium text-slate-900">{humanize(o.operation_type)}</p>
                        <p className="text-xs text-slate-500">{o.description}</p>
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap">{o.is_outsourced ? <Badge tone="info">Outsourced</Badge> : machineName(o.machine_id) ?? <span className="text-slate-400">Manual</span>}</td>
                      <td className="px-4 py-3 text-right whitespace-nowrap tabular-nums">{o.setup_time_min} min</td>
                      <td className="px-4 py-3 text-right whitespace-nowrap tabular-nums">
                        {o.cycle_time_min > 0 || o.is_outsourced || ["inspection", "deburring"].includes(o.operation_type) ? `${o.cycle_time_min} min` : <Badge tone="warning">Enter time</Badge>}
                      </td>
                      <td className="max-w-64 px-4 py-3 text-xs text-slate-600">
                        {[...o.tools, ...o.gauges].map((t) => (
                          <span key={t} className={`mr-1 mb-1 inline-block rounded px-1.5 py-0.5 ${owned.has(t) ? "bg-slate-100" : "bg-amber-100 text-amber-900"}`}>{t}</span>
                        ))}
                      </td>
                      {canEdit && (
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
                    <td className="px-4 py-2.5" colSpan={3}>Total</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{totals.setup} min</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{Math.round(totals.cycle * 100) / 100} min</td>
                    <td colSpan={canEdit ? 2 : 1} />
                  </tr>
                </tfoot>
              </table>
            </div>
          </>
        )}
      </Card>

      {plan && (
        <div className="grid gap-6 lg:grid-cols-3">
          <Card>
            <CardHeader title="Cutting tools" description={`${allTools.length} item(s)`} />
            <CardBody>
              {allTools.length ? <ul className="space-y-1.5 text-sm">{allTools.map((t) => <li key={t} className="flex justify-between gap-2"><span>{t}</span>{!owned.has(t) && <Badge tone="warning">Not in stock</Badge>}</li>)}</ul> : <p className="text-sm text-slate-500">No tools listed yet.</p>}
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="Gauges" description={`${allGauges.length} item(s)`} />
            <CardBody>
              {allGauges.length ? <ul className="space-y-1.5 text-sm">{allGauges.map((t) => <li key={t} className="flex justify-between gap-2"><span>{t}</span>{!owned.has(t) && <Badge tone="warning">Not in stock</Badge>}</li>)}</ul> : <p className="text-sm text-slate-500">No gauges listed yet.</p>}
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="Missing resources" description="Tools and gauges to procure before production" />
            <CardBody>
              {missing.length ? (
                <ul className="space-y-1.5 text-sm text-amber-900">{missing.map((t) => <li key={t}>• {t}</li>)}</ul>
              ) : (
                <p className="flex items-center gap-2 text-sm text-emerald-800"><CheckCircle2 className="h-4 w-4" /> Everything listed is in stock.</p>
              )}
            </CardBody>
          </Card>
        </div>
      )}

      <Card>
        <CardHeader
          title="Quality plan"
          description="Inspection characteristics, methods, gauges and frequencies"
          actions={
            canEdit && (
              <>
                <Button size="sm" variant="secondary" icon={<Wand2 className="h-3.5 w-3.5" />} onClick={() => genQuality.mutate(undefined)} loading={genQuality.isPending}>
                  {quality.length ? "Regenerate" : "Generate from drawing"}
                </Button>
                <Button size="sm" variant="secondary" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setQModal({ open: true, item: null })}>Add row</Button>
              </>
            )
          }
        />
        {quality.length === 0 ? (
          <EmptyState title="No quality plan yet" description="Generate rows from confirmed critical and toleranced characteristics, then adjust." />
        ) : (
          <div className="relative overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-left text-xs font-semibold tracking-wide text-slate-600 uppercase">
                <tr>
                  <th className="px-4 py-2.5">Characteristic</th><th className="px-4 py-2.5">Specification</th><th className="px-4 py-2.5">Method / gauge</th><th className="px-4 py-2.5">Sample · frequency</th><th className="px-4 py-2.5">Stage</th>
                  {canEdit && <th className="px-4 py-2.5"><span className="sr-only">Actions</span></th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {quality.map((q) => (
                  <tr key={q.id}>
                    <td className="px-4 py-3 font-medium whitespace-nowrap text-slate-900">{q.characteristic} {q.is_critical && <Badge tone="danger" className="ml-1">Critical</Badge>}</td>
                    <td className="px-4 py-3 font-mono text-xs">{q.specification}</td>
                    <td className="px-4 py-3"><p>{q.method}</p><p className="text-xs text-slate-500">{q.gauge}</p></td>
                    <td className="px-4 py-3 text-xs">{q.sample_size} · {q.frequency}</td>
                    <td className="px-4 py-3"><Badge>{humanize(q.stage)}</Badge></td>
                    {canEdit && (
                      <td className="px-4 py-3">
                        <div className="flex gap-1">
                          <button type="button" onClick={() => setQModal({ open: true, item: q })} className="rounded p-1.5 text-slate-500 hover:bg-slate-100" aria-label={`Edit ${q.characteristic}`}><Pencil className="h-4 w-4" /></button>
                          <button type="button" onClick={() => delQuality.mutate(q.id)} className="rounded p-1.5 text-slate-500 hover:bg-red-50 hover:text-red-600" aria-label={`Delete ${q.characteristic}`}><Trash2 className="h-4 w-4" /></button>
                        </div>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <OperationModal
        open={opModal.open}
        op={opModal.op}
        nextSequence={(ops.at(-1)?.sequence ?? 0) + 10}
        onClose={() => setOpModal({ open: false, op: null })}
        onSave={(op) => {
          const others = ops.filter((o) => o.id !== op.id);
          saveOps.mutate([...others, op], { onSuccess: () => setOpModal({ open: false, op: null }) });
        }}
      />
      <ConfirmDialog
        open={Boolean(toDelete)}
        onClose={() => setToDelete(null)}
        onConfirm={() => toDelete && saveOps.mutate(ops.filter((o) => o.id !== toDelete.id), { onSuccess: () => setToDelete(null) })}
        title={`Delete operation ${toDelete?.sequence}?`}
        message="The operation is removed from the plan. If the plan was approved, a new draft version is created."
        confirmLabel="Delete"
        danger
        loading={saveOps.isPending}
      />
      <QualityModal open={qModal.open} item={qModal.item} rfqId={rfq.id} onClose={() => setQModal({ open: false, item: null })} />
    </div>
  );
}
