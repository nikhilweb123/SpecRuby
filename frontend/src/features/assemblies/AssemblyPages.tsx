import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Download, Plus, Trash2, Upload } from "lucide-react";
import { type FormEvent, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { useAuth } from "../../app/auth";
import { Badge, type Tone } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader, PageHeader } from "../../components/ui/Card";
import { Field, Input, Select } from "../../components/ui/Form";
import { ConfirmDialog, Modal } from "../../components/ui/Modal";
import { Alert, EmptyState, ErrorState, Spinner } from "../../components/ui/States";
import { useToast } from "../../components/ui/Toast";
import { ApiError } from "../../lib/api";
import { type Assembly, type AssemblyInput, type AssemblyInputs, type AssemblyResult, type BomRow, type LinkableEstimate, assemblyApi } from "../../lib/commercial";
import { formatDateTime, formatMoney, humanize } from "../../lib/format";
import { useAppMutation } from "../../lib/mutation";

export const MAX_BOM_ROWS = 50;
const ESTIMATE_TONES: Record<string, Tone> = { draft: "warning", approved: "success", superseded: "neutral" };

/** The server's explanation, including which parts or inputs are missing. */
function problemText(error: unknown): string | null {
  if (!(error instanceof ApiError)) return null;
  const d = error.details as { problems?: string[]; parts?: string[]; missing?: string[] } | null;
  return (d?.problems ?? d?.missing)?.join("; ") ?? null;
}

function NewAssemblyModal({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const [number, setNumber] = useState("");
  const [name, setName] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const create = useAppMutation(
    () => assemblyApi.create({ assembly_number: number.trim(), revision: "A", name: name.trim(), rfq_id: null, notes: "", items: [], operations: [], other_costs: [], overhead_pct: null, profit_pct: null }),
    { success: "Assembly created", onSuccess: (a) => navigate(`/assemblies/${a.id}`) },
  );
  function submit(e: FormEvent) {
    e.preventDefault();
    const next: Record<string, string> = {};
    if (!number.trim()) next.number = "Enter the assembly number";
    if (!name.trim()) next.name = "Enter a name";
    setErrors(next);
    if (!Object.keys(next).length) create.mutate(undefined);
  }
  return (
    <Modal open onClose={onClose} title="New assembly" footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="assembly-new" loading={create.isPending}>Create</Button></>}>
      <form id="assembly-new" onSubmit={submit} className="space-y-4" noValidate>
        <Field label="Assembly number" required error={errors.number}><Input value={number} onChange={(e) => setNumber(e.target.value)} /></Field>
        <Field label="Name" required error={errors.name}><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
      </form>
    </Modal>
  );
}

export function AssemblyListPage() {
  const { can } = useAuth();
  const list = useQuery({ queryKey: ["assemblies"], queryFn: assemblyApi.list });
  const [creating, setCreating] = useState(false);
  return (
    <>
      <PageHeader title="Assemblies" description={`Bills of material with up to ${MAX_BOM_ROWS} child parts, costed from known costs and approved part estimates.`} actions={can("rfq:write") && <Button icon={<Plus className="h-4 w-4" />} onClick={() => setCreating(true)}>New assembly</Button>} />
      <Card>
        {list.isPending ? <Spinner /> : list.error ? <div className="p-4"><ErrorState error={list.error} /></div> : list.data.length === 0 ? <EmptyState title="No assemblies yet" /> : (
          <ul className="divide-y divide-slate-100">
            {list.data.map((a) => (
              <li key={a.id}>
                <Link to={`/assemblies/${a.id}`} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm hover:bg-slate-50 sm:px-5">
                  <div className="min-w-0 flex-1">
                    <p className="font-medium text-navy-800">{a.assembly_number} Rev {a.revision} · {a.name}</p>
                    <p className="text-xs text-slate-500">{a.items.length} BOM row{a.items.length === 1 ? "" : "s"}</p>
                  </div>
                  {a.latest_estimate ? (<><span className="tabular-nums">v{a.latest_estimate.version}: {formatMoney(a.latest_estimate.cost_per_assembly)} cost</span><Badge tone={ESTIMATE_TONES[a.latest_estimate.status]}>{humanize(a.latest_estimate.status)}</Badge></>) : <span className="text-xs text-slate-500">Not costed</span>}
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>
      {creating && <NewAssemblyModal onClose={() => setCreating(false)} />}
    </>
  );
}

function nextKey(rows: BomRow[]): string {
  let n = rows.length + 1;
  while (rows.some((r) => r.key === String(n))) n += 1;
  return String(n);
}

const blankToNull = (v: string | null) => (v === null || v.trim() === "" ? null : v.trim());

function BomEditor({ assembly, linkable, readOnly, onDirty }: { assembly: Assembly; linkable: LinkableEstimate[]; readOnly: boolean; onDirty: (dirty: boolean) => void }) {
  const [form, setForm] = useState<AssemblyInput>(assembly);
  const [dirty, setDirty] = useState(false);
  const [invalid, setInvalid] = useState<string | null>(null);
  const change = (patch: Partial<AssemblyInput>) => {
    setForm((f) => ({ ...f, ...patch }));
    setDirty(true);
    onDirty(true);
  };
  const setRow = (key: string, patch: Partial<BomRow>) => change({ items: form.items.map((r) => (r.key === key ? { ...r, ...patch } : r)) });
  const parents = new Set(form.items.map((r) => r.parent_key).filter(Boolean));
  const save = useAppMutation((body: AssemblyInput) => assemblyApi.update(assembly.id, { ...body, edit_version: assembly.edit_version }), { success: "BOM saved", onSuccess: () => { setDirty(false); onDirty(false); } });

  function submit() {
    if (form.items.some((r) => !r.part_name.trim() || !Number.isInteger(r.quantity) || r.quantity < 1)) return setInvalid("Every row needs a part name and a whole quantity of at least 1.");
    if (form.operations.some((o) => !o.description.trim()) || form.other_costs.some((o) => !o.description.trim())) return setInvalid("Every operation and other cost needs a description.");
    setInvalid(null);
    save.mutate({
      ...form,
      items: form.items.map((r) => {
        if (parents.has(r.key)) return { ...r, cost_source: "known_cost", known_unit_cost: null, estimate_id: null, estimate_quantity: null };
        return r.cost_source === "estimate" ? { ...r, known_unit_cost: null } : { ...r, known_unit_cost: blankToNull(r.known_unit_cost), estimate_id: null, estimate_quantity: null };
      }),
      operations: form.operations.map((o) => ({ ...o, minutes: blankToNull(o.minutes), rate_per_hour: blankToNull(o.rate_per_hour) })),
      other_costs: form.other_costs.map((o) => ({ ...o, amount: blankToNull(o.amount) })),
      overhead_pct: blankToNull(form.overhead_pct),
      profit_pct: blankToNull(form.profit_pct),
    });
  }

  const addRow = () => change({ items: [...form.items, { key: nextKey(form.items), parent_key: null, part_name: "", part_number: "", quantity: 1, cost_source: "known_cost", known_unit_cost: null, cost_note: "", estimate_id: null, estimate_quantity: null }] });
  const removeRow = (key: string) => change({ items: form.items.filter((r) => r.key !== key).map((r) => (r.parent_key === key ? { ...r, parent_key: null } : r)) });

  return (
    <Card>
      <CardHeader title="Bill of materials" description={`${form.items.length} of ${MAX_BOM_ROWS} rows. A row with child rows is a sub-assembly: its cost is the sum of its children.`} />
      <CardBody className="space-y-4">
        <fieldset disabled={readOnly} className="space-y-3">
          {form.items.length === 0 && <p className="text-sm text-slate-500">No rows yet. Add rows or import an Excel file.</p>}
          {form.items.map((r, index) => {
            const isParent = parents.has(r.key);
            const chosen = linkable.find((l) => l.estimate_id === r.estimate_id);
            const label = `row ${index + 1}`;
            return (
              <div key={r.key} className="grid gap-2 rounded-md border border-slate-200 p-3 sm:grid-cols-12 sm:items-end">
                <Field label={`Part name, ${label}`} className="sm:col-span-4"><Input value={r.part_name} onChange={(e) => setRow(r.key, { part_name: e.target.value })} /></Field>
                <Field label={`Part number, ${label}`} className="sm:col-span-3"><Input value={r.part_number} onChange={(e) => setRow(r.key, { part_number: e.target.value })} /></Field>
                <Field label={`Quantity, ${label}`} className="sm:col-span-2"><Input inputMode="numeric" value={r.quantity || ""} onChange={(e) => setRow(r.key, { quantity: Number(e.target.value.replace(/\D/g, "")) })} /></Field>
                <Field label={`Inside, ${label}`} className="sm:col-span-3">
                  <Select value={r.parent_key ?? ""} onChange={(e) => setRow(r.key, { parent_key: e.target.value || null })} placeholder="Top level" options={form.items.filter((x) => x.key !== r.key).map((x) => ({ value: x.key, label: x.part_name || `Row ${x.key}` }))} />
                </Field>
                {isParent ? (
                  <p className="text-xs text-slate-500 sm:col-span-11">Sub-assembly: cost comes from its child rows.</p>
                ) : (
                  <>
                    <Field label={`Cost source, ${label}`} className="sm:col-span-3">
                      <Select value={r.cost_source} onChange={(e) => setRow(r.key, { cost_source: e.target.value as BomRow["cost_source"] })} options={[{ value: "known_cost", label: "Known cost" }, { value: "estimate", label: "Approved estimate" }]} />
                    </Field>
                    {r.cost_source === "known_cost" ? (
                      <>
                        <Field label={`Unit cost ₹, ${label}`} className="sm:col-span-3"><Input inputMode="decimal" value={r.known_unit_cost ?? ""} onChange={(e) => setRow(r.key, { known_unit_cost: e.target.value })} placeholder="Missing" /></Field>
                        <Field label={`Cost note, ${label}`} className="sm:col-span-5"><Input value={r.cost_note} onChange={(e) => setRow(r.key, { cost_note: e.target.value })} placeholder="Supplier quote reference" /></Field>
                      </>
                    ) : (
                      <>
                        <Field label={`Estimate, ${label}`} className="sm:col-span-5">
                          <Select value={r.estimate_id ?? ""} onChange={(e) => setRow(r.key, { estimate_id: e.target.value || null, estimate_quantity: null })} placeholder="Choose an approved estimate" options={[...linkable.map((l) => ({ value: l.estimate_id, label: `${l.rfq_number} v${l.version} · ${l.part_number}` })), ...(r.estimate_id && !chosen ? [{ value: r.estimate_id, label: "Linked estimate no longer approved" }] : [])]} />
                        </Field>
                        <Field label={`Costed at, ${label}`} className="sm:col-span-3">
                          <Select value={r.estimate_quantity ? String(r.estimate_quantity) : ""} onChange={(e) => setRow(r.key, { estimate_quantity: e.target.value ? Number(e.target.value) : null })} placeholder="Choose quantity" options={(chosen?.options ?? []).map((o) => ({ value: String(o.quantity), label: `${o.quantity} pcs · ${formatMoney(o.cost_per_piece)}` }))} />
                        </Field>
                      </>
                    )}
                  </>
                )}
                {!readOnly && <button type="button" aria-label={`Remove ${label}`} onClick={() => removeRow(r.key)} className="justify-self-start rounded p-2 text-slate-400 hover:bg-red-50 hover:text-red-600 sm:col-span-1"><Trash2 className="h-4 w-4" /></button>}
              </div>
            );
          })}
          {!readOnly && <Button size="sm" variant="ghost" icon={<Plus className="h-3.5 w-3.5" />} onClick={addRow} disabled={form.items.length >= MAX_BOM_ROWS}>Add BOM row</Button>}

          <div className="space-y-2 border-t border-slate-100 pt-3">
            <p className="text-sm font-medium text-slate-900">Assembly operations</p>
            {form.operations.map((o, i) => {
              const edit = (patch: Partial<typeof o>) => change({ operations: form.operations.map((x, n) => (n === i ? { ...x, ...patch } : x)) });
              return (
                <div key={i} className="grid gap-2 sm:grid-cols-[1fr_8rem_9rem_auto] sm:items-end">
                  <Field label={`Operation ${i + 1}`}><Input value={o.description} onChange={(e) => edit({ description: e.target.value })} /></Field>
                  <Field label={`Minutes, operation ${i + 1}`}><Input inputMode="decimal" value={o.minutes ?? ""} onChange={(e) => edit({ minutes: e.target.value })} /></Field>
                  <Field label={`Rate ₹/h, operation ${i + 1}`}><Input inputMode="decimal" value={o.rate_per_hour ?? ""} onChange={(e) => edit({ rate_per_hour: e.target.value })} /></Field>
                  {!readOnly && <button type="button" aria-label={`Remove operation ${i + 1}`} onClick={() => change({ operations: form.operations.filter((_, n) => n !== i) })} className="justify-self-start rounded p-2 text-slate-400 hover:text-red-600"><Trash2 className="h-4 w-4" /></button>}
                </div>
              );
            })}
            {!readOnly && <Button size="sm" variant="ghost" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => change({ operations: [...form.operations, { description: "", minutes: null, rate_per_hour: null }] })}>Add assembly operation</Button>}
          </div>

          <div className="space-y-2 border-t border-slate-100 pt-3">
            <p className="text-sm font-medium text-slate-900">Other costs per assembly</p>
            {form.other_costs.map((o, i) => {
              const edit = (patch: Partial<typeof o>) => change({ other_costs: form.other_costs.map((x, n) => (n === i ? { ...x, ...patch } : x)) });
              return (
                <div key={i} className="grid gap-2 sm:grid-cols-[1fr_9rem_auto] sm:items-end">
                  <Field label={`Other cost ${i + 1}`}><Input value={o.description} onChange={(e) => edit({ description: e.target.value })} placeholder="Packing" /></Field>
                  <Field label={`Amount ₹, other cost ${i + 1}`}><Input inputMode="decimal" value={o.amount ?? ""} onChange={(e) => edit({ amount: e.target.value })} /></Field>
                  {!readOnly && <button type="button" aria-label={`Remove other cost ${i + 1}`} onClick={() => change({ other_costs: form.other_costs.filter((_, n) => n !== i) })} className="justify-self-start rounded p-2 text-slate-400 hover:text-red-600"><Trash2 className="h-4 w-4" /></button>}
                </div>
              );
            })}
            {!readOnly && <Button size="sm" variant="ghost" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => change({ other_costs: [...form.other_costs, { description: "", amount: null }] })}>Add other cost</Button>}
          </div>

          <div className="grid gap-3 border-t border-slate-100 pt-3 sm:grid-cols-2">
            <Field label="Overhead (%)" hint="Blank = organisation default"><Input inputMode="decimal" value={form.overhead_pct ?? ""} onChange={(e) => change({ overhead_pct: e.target.value })} /></Field>
            <Field label="Profit (%)" hint="Blank = organisation default"><Input inputMode="decimal" value={form.profit_pct ?? ""} onChange={(e) => change({ profit_pct: e.target.value })} /></Field>
          </div>
        </fieldset>
        {invalid && <Alert tone="warning">{invalid}</Alert>}
        {save.error ? <><ErrorState error={save.error} />{problemText(save.error) && <p className="text-xs text-red-700">{problemText(save.error)}</p>}</> : null}
        {!readOnly && <div className="flex justify-end"><Button onClick={submit} loading={save.isPending} disabled={!dirty}>Save BOM</Button></div>}
      </CardBody>
    </Card>
  );
}

function ResultTable({ result, inputs }: { result: AssemblyResult; inputs: AssemblyInputs }) {
  const sources = new Map(inputs.items.map((i) => [i.key, i.source]));
  const summary: [string, string][] = [
    ["Parts", result.parts_cost], ["Assembly operations", result.operations_cost], ["Other costs", result.other_cost], ["Direct cost", result.direct_cost],
    ["Overhead", result.overhead], ["Cost per assembly", result.cost_per_assembly], ["Profit", result.profit], ["Price per assembly", result.price_per_assembly],
    [`Batch cost (${result.build_quantity})`, result.batch_cost], [`Batch price (${result.build_quantity})`, result.batch_price],
  ];
  return (
    <div className="space-y-3">
      <div className="relative overflow-x-auto">
        <table className="min-w-full text-sm">
          <caption className="sr-only">BOM cost lines</caption>
          <thead className="text-left text-xs text-slate-500 uppercase"><tr><th className="py-1 pr-3">Part</th><th className="px-2 py-1 text-right">Qty</th><th className="px-2 py-1 text-right">Per assembly</th><th className="px-2 py-1 text-right">Unit cost</th><th className="px-2 py-1 text-right">Line total</th><th className="px-2 py-1">Cost source</th></tr></thead>
          <tbody className="divide-y divide-slate-100">
            {result.lines.map((l) => (
              <tr key={l.key}>
                <td className="py-1.5 pr-3" style={{ paddingLeft: `${(l.level - 1) * 1.25}rem` }}>{l.part_name}</td>
                <td className="px-2 text-right tabular-nums">{l.quantity}</td>
                <td className="px-2 text-right tabular-nums">{l.total_quantity}</td>
                <td className="px-2 text-right whitespace-nowrap tabular-nums">{formatMoney(l.unit_cost)}</td>
                <td className="px-2 text-right whitespace-nowrap tabular-nums">{formatMoney(l.line_total)}</td>
                <td className="px-2 text-xs text-slate-500">{sources.get(l.key)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-slate-500">A child row's line total is per one of its parent. Only top-level line totals add up to “Parts”.</p>
      <dl className="ml-auto max-w-sm text-sm">
        {summary.map(([label, value]) => <div key={label} className="flex justify-between gap-3 py-0.5"><dt className="text-slate-600">{label}</dt><dd className="tabular-nums">{formatMoney(value)}</dd></div>)}
      </dl>
    </div>
  );
}

function Costing({ assembly, dirty }: { assembly: Assembly; dirty: boolean }) {
  const { can } = useAuth();
  const versions = useQuery({ queryKey: ["assembly-estimates", assembly.id], queryFn: () => assemblyApi.estimates(assembly.id) });
  const [quantity, setQuantity] = useState("1");
  const [preview, setPreview] = useState<{ version: number; quantity: string; inputs: AssemblyInputs; result: AssemblyResult } | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [calculating, setCalculating] = useState(false);
  const save = useAppMutation(() => assemblyApi.saveEstimate(assembly.id, Number(quantity)), { success: (e) => `Estimate v${e.version} saved`, onSuccess: () => setPreview(null) });
  const approve = useAppMutation((id: string) => assemblyApi.approve(id), { success: "Assembly estimate approved" });
  const validQuantity = /^[1-9]\d*$/.test(quantity);
  // A preview is only shown while it still matches the saved BOM and the quantity typed.
  const current = preview && !dirty && preview.version === assembly.edit_version && preview.quantity === quantity ? preview : null;

  async function calculate() {
    setCalculating(true);
    setError(null);
    try {
      setPreview({ ...(await assemblyApi.preview(assembly.id, Number(quantity))), version: assembly.edit_version, quantity });
    } catch (e) {
      setError(e);
      setPreview(null);
    } finally {
      setCalculating(false);
    }
  }
  const missing = error instanceof ApiError ? (error.details as { missing?: string[] } | null)?.missing : undefined;

  return (
    <>
      {can("rfq:write") && (
        <Card>
          <CardHeader title="Cost this assembly" description="Calculated on the server from the saved BOM. A missing child cost blocks the total." />
          <CardBody className="space-y-4">
            <div className="flex flex-wrap items-end gap-3">
              <Field label="Assemblies to build"><Input inputMode="numeric" value={quantity} onChange={(e) => setQuantity(e.target.value)} /></Field>
              <Button variant="secondary" onClick={() => void calculate()} loading={calculating} disabled={dirty || !validQuantity || assembly.items.length === 0}>Calculate</Button>
              {current && <Button onClick={() => save.mutate(undefined)} loading={save.isPending}>Save as new version</Button>}
            </div>
            {dirty && <Alert tone="info">Save the BOM before costing it.</Alert>}
            {error && !dirty ? <><ErrorState error={error} />{missing && <p className="text-sm text-red-700">Missing: {missing.join(", ")}</p>}</> : null}
            {current && <ResultTable result={current.result} inputs={current.inputs} />}
          </CardBody>
        </Card>
      )}
      <Card>
        <CardHeader title="Costing versions" description="Saved versions never change. Approving one supersedes the previously approved version." />
        {versions.isPending ? <Spinner /> : versions.error ? <div className="p-4"><ErrorState error={versions.error} /></div> : versions.data.length === 0 ? <EmptyState title="No versions saved yet" /> : (
          <ul className="divide-y divide-slate-100">
            {versions.data.map((v) => (
              <li key={v.id} className="px-4 py-3 sm:px-5">
                <div className="flex flex-wrap items-center gap-3 text-sm">
                  <span className="font-medium text-slate-900">v{v.version}</span>
                  <Badge tone={ESTIMATE_TONES[v.status]}>{humanize(v.status)}</Badge>
                  <span className="tabular-nums">{formatMoney(v.result.cost_per_assembly)} cost · {formatMoney(v.result.price_per_assembly)} price</span>
                  <span className="text-xs text-slate-500">{v.created_by_name} · {formatDateTime(v.created_at)}{v.approved_by_name ? ` · approved by ${v.approved_by_name}` : ""}</span>
                  <span className="ml-auto flex gap-2">
                    <Button size="sm" variant="ghost" onClick={() => setOpen(open === v.id ? null : v.id)}>{open === v.id ? "Hide" : "Details"}</Button>
                    {v.status === "draft" && can("engineering:approve") && <Button size="sm" onClick={() => approve.mutate(v.id)} loading={approve.isPending}>Approve</Button>}
                  </span>
                </div>
                {open === v.id && <div className="mt-3"><ResultTable result={v.result} inputs={v.inputs} /></div>}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}

export function AssemblyDetailPage() {
  const { id = "" } = useParams();
  const { can } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const fileInput = useRef<HTMLInputElement>(null);
  const assembly = useQuery({ queryKey: ["assembly", id], queryFn: () => assemblyApi.get(id) });
  const linkable = useQuery({ queryKey: ["linkable-estimates"], queryFn: assemblyApi.linkable });
  const [dirty, setDirty] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const importBom = useAppMutation((file: File) => assemblyApi.importBom(id, file), { success: (a) => `Imported ${a.items.length} BOM rows`, onSuccess: () => setDirty(false) });
  const remove = useAppMutation(() => assemblyApi.remove(id), { success: "Assembly removed", onSuccess: () => navigate("/assemblies") });

  if (assembly.isPending || linkable.isPending) return <Spinner />;
  if (assembly.error) return <EmptyState title="Assembly not found" action={<Link to="/assemblies" className="text-sm font-medium text-navy-700 hover:underline">Back to assemblies</Link>} />;
  const a = assembly.data;
  const canWrite = can("rfq:write");

  return (
    <>
      <PageHeader
        breadcrumb={<Link to="/assemblies" className="inline-flex items-center gap-1 hover:text-slate-700"><ArrowLeft className="h-3 w-3" /> Assemblies</Link>}
        title={`${a.assembly_number} Rev ${a.revision} · ${a.name}`}
        actions={canWrite && (
          <>
            <Button variant="secondary" icon={<Download className="h-4 w-4" />} onClick={() => void assemblyApi.importTemplate().catch((e: Error) => toast(e.message, "error"))}>Excel template</Button>
            <Button variant="secondary" icon={<Upload className="h-4 w-4" />} loading={importBom.isPending} onClick={() => fileInput.current?.click()}>Import (replaces rows)</Button>
            <input ref={fileInput} type="file" accept=".xlsx" className="sr-only" aria-label="Import BOM file" onChange={(e) => { const f = e.target.files?.[0]; if (f) importBom.mutate(f); e.target.value = ""; }} />
            <Button variant="ghost" onClick={() => setConfirmDelete(true)}>Delete</Button>
          </>
        )}
      />
      <div className="space-y-6">
        {importBom.error ? <><ErrorState error={importBom.error} />{problemText(importBom.error) && <p className="text-sm text-red-700">{problemText(importBom.error)}</p>}</> : null}
        {linkable.error ? <ErrorState error={linkable.error} /> : null}
        <BomEditor key={a.edit_version} assembly={a} linkable={linkable.data ?? []} readOnly={!canWrite} onDirty={setDirty} />
        <Costing assembly={a} dirty={dirty} />
      </div>
      <ConfirmDialog open={confirmDelete} onClose={() => setConfirmDelete(false)} onConfirm={() => remove.mutate(undefined)} title="Delete assembly?" message="It is removed from the list. An assembly with an approved estimate can't be deleted." confirmLabel="Delete" danger loading={remove.isPending} />
    </>
  );
}
