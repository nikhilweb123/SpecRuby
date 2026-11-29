import { useQuery } from "@tanstack/react-query";
import { createColumnHelper } from "@tanstack/react-table";
import { History, Pencil, Plus, Trash2 } from "lucide-react";
import { type FormEvent, type ReactNode, useEffect, useMemo, useState } from "react";

import { useAuth } from "../../app/auth";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardHeader, PageHeader } from "../../components/ui/Card";
import { DataTable } from "../../components/ui/DataTable";
import { Checkbox, Field, FilterBar, Input, SearchInput, Select } from "../../components/ui/Form";
import { ConfirmDialog, Modal } from "../../components/ui/Modal";
import { Alert, EmptyState, ErrorState, Spinner } from "../../components/ui/States";
import { MACHINE_OPERATIONS } from "../../demo/rules";
import { GAUGE_TYPES, type GaugeRecord, type MachineRecord, type MaterialRecord, type ProcessRecord, type Rate, type ToolRecord, mastersApi } from "../../lib/backend";
import { formatDate, formatMoney, humanize } from "../../lib/format";
import { useAppMutation } from "../../lib/mutation";

const isNonNeg = (v: string) => v.trim() !== "" && Number.isFinite(Number(v)) && Number(v) >= 0;
const opt = (v: string) => (v.trim() === "" ? null : v.trim());
const today = () => new Date().toISOString().slice(0, 10);
const MACHINE_OPS = MACHINE_OPERATIONS;

// ── Rate history (shared by machines, materials, processes) ───────────────
type RateField = { key: keyof Rate; label: string; required: boolean };

function RatesModal({ open, onClose, title, load, add, fields, canWrite }: {
  open: boolean;
  onClose: () => void;
  title: string;
  load: () => Promise<Rate[]>;
  add: (body: Record<string, string | null>) => Promise<Rate>;
  fields: RateField[];
  canWrite: boolean;
}) {
  const rates = useQuery({ queryKey: ["rates", title], queryFn: load, enabled: open });
  const blank = () => ({ effective_from: today(), note: "", ...Object.fromEntries(fields.map((f) => [f.key, ""])) }) as Record<string, string>;
  const [form, setForm] = useState<Record<string, string>>(blank);
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => {
    if (open) {
      setForm(blank());
      setErrors({});
    }
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const mutation = useAppMutation(add, { success: "New rate saved. Saved estimates keep the rates they were calculated with.", onSuccess: () => { setForm(blank()); void rates.refetch(); } });

  function submit(e: FormEvent) {
    e.preventDefault();
    const next: Record<string, string> = {};
    for (const f of fields) {
      const v = form[f.key as string] ?? "";
      if (f.required ? !isNonNeg(v) : v.trim() !== "" && !isNonNeg(v)) next[f.key as string] = f.required ? "Required, ≥ 0" : "Must be ≥ 0";
    }
    if (!form.effective_from) next.effective_from = "Choose a date";
    setErrors(next);
    if (!Object.keys(next).length) mutation.mutate(Object.fromEntries(Object.entries(form).map(([k, v]) => [k, k === "note" ? v : opt(v)])));
  }

  return (
    <Modal open={open} onClose={onClose} size="lg" title={`Rates: ${title}`} description="Rates are effective-dated and never edited. A change adds a new row; estimates use the rate in force on the day they're calculated.">
      {rates.isPending ? <Spinner /> : rates.error ? <ErrorState error={rates.error} /> : rates.data.length === 0 ? (
        <Alert tone="warning" title="No rate yet">Costing can't use this item until a rate is added.</Alert>
      ) : (
        <div className="relative overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold tracking-wide text-slate-600 uppercase">
              <tr><th className="px-3 py-2">Effective from</th>{fields.map((f) => <th key={f.key} className="px-3 py-2 text-right">{f.label}</th>)}<th className="px-3 py-2">Note</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rates.data.map((r, i) => {
                const future = r.effective_from > today();
                const current = !future && rates.data.findIndex((x) => x.effective_from <= today()) === i;
                return (
                  <tr key={r.id}>
                    <td className="px-3 py-2 whitespace-nowrap">{formatDate(r.effective_from)} {current && <Badge tone="success">Current</Badge>}{future && <Badge tone="info">Scheduled</Badge>}</td>
                    {fields.map((f) => <td key={f.key} className="px-3 py-2 text-right tabular-nums">{r[f.key] === null ? "—" : formatMoney(r[f.key] as string)}</td>)}
                    <td className="px-3 py-2 text-xs text-slate-500">{r.note}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {canWrite && (
        <form onSubmit={submit} className="mt-4 grid gap-3 border-t border-slate-100 pt-4 sm:grid-cols-4" noValidate>
          <Field label="Effective from" required error={errors.effective_from}><Input type="date" value={form.effective_from ?? ""} onChange={(e) => setForm({ ...form, effective_from: e.target.value })} /></Field>
          {fields.map((f) => (
            <Field key={f.key} label={`${f.label} (₹)`} required={f.required} error={errors[f.key as string]}>
              <Input value={form[f.key as string] ?? ""} onChange={(e) => setForm({ ...form, [f.key]: e.target.value })} inputMode="decimal" />
            </Field>
          ))}
          <Field label="Note" className="sm:col-span-4"><Input value={form.note ?? ""} onChange={(e) => setForm({ ...form, note: e.target.value })} placeholder="e.g. Supplier price revision Q4" /></Field>
          <div className="sm:col-span-4"><Button type="submit" icon={<Plus className="h-4 w-4" />} loading={mutation.isPending}>Add rate</Button></div>
        </form>
      )}
    </Modal>
  );
}

function rateCell(rate: Rate | null, field: keyof Rate, suffix = "") {
  if (!rate) return <Badge tone="warning">No rate</Badge>;
  const v = rate[field];
  return v === null ? "—" : <span className="tabular-nums">{formatMoney(v as string)}{suffix}</span>;
}

function ActionButtons({ label, onRates, onEdit, onDelete }: { label: string; onRates?: () => void; onEdit?: () => void; onDelete?: () => void }) {
  return (
    <div className="flex gap-1">
      {onRates && <button type="button" onClick={onRates} className="rounded p-1.5 text-slate-500 hover:bg-slate-100" aria-label={`Rates for ${label}`} title="Rate history"><History className="h-4 w-4" /></button>}
      {onEdit && <button type="button" onClick={onEdit} className="rounded p-1.5 text-slate-500 hover:bg-slate-100" aria-label={`Edit ${label}`}><Pencil className="h-4 w-4" /></button>}
      {onDelete && <button type="button" onClick={onDelete} className="rounded p-1.5 text-slate-500 hover:bg-red-50 hover:text-red-600" aria-label={`Delete ${label}`}><Trash2 className="h-4 w-4" /></button>}
    </div>
  );
}

function ListCard({ query, children }: { query: { isPending: boolean; error: unknown; refetch: () => unknown }; children: ReactNode }) {
  if (query.isPending) return <Card><Spinner /></Card>;
  if (query.error) return <Card><div className="p-4"><ErrorState error={query.error} onRetry={() => void query.refetch()} /></div></Card>;
  return <Card>{children}</Card>;
}

// ── Machines ──────────────────────────────────────────────────────────────
type MachineForm = Record<"name" | "machine_type" | "make" | "model" | "max_diameter_mm" | "max_length_mm" | "travel_x_mm" | "travel_y_mm" | "travel_z_mm" | "achievable_tolerance_mm" | "achievable_ra_um", string> & { operations: string[]; is_available: boolean; hourly_rate: string; labour_rate_per_hour: string };

function machineForm(m?: MachineRecord): MachineForm {
  const s = (v: string | null | undefined) => v ?? "";
  return { name: s(m?.name), machine_type: s(m?.machine_type), make: s(m?.make), model: s(m?.model), max_diameter_mm: s(m?.max_diameter_mm), max_length_mm: s(m?.max_length_mm), travel_x_mm: s(m?.travel_x_mm), travel_y_mm: s(m?.travel_y_mm), travel_z_mm: s(m?.travel_z_mm), achievable_tolerance_mm: s(m?.achievable_tolerance_mm), achievable_ra_um: s(m?.achievable_ra_um), operations: m?.operations ?? [], is_available: m?.is_available ?? true, hourly_rate: "", labour_rate_per_hour: "" };
}

function MachineModal({ open, onClose, machine }: { open: boolean; onClose: () => void; machine: MachineRecord | null }) {
  const [form, setForm] = useState<MachineForm>(machineForm());
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => {
    if (open) {
      setForm(machineForm(machine ?? undefined));
      setErrors({});
    }
  }, [open, machine]);
  const mutation = useAppMutation(
    async (f: MachineForm) => {
      const body = { name: f.name.trim(), machine_type: f.machine_type.trim(), make: f.make.trim(), model: f.model.trim(), max_diameter_mm: opt(f.max_diameter_mm), max_length_mm: opt(f.max_length_mm), travel_x_mm: opt(f.travel_x_mm), travel_y_mm: opt(f.travel_y_mm), travel_z_mm: opt(f.travel_z_mm), achievable_tolerance_mm: f.achievable_tolerance_mm.trim(), achievable_ra_um: f.achievable_ra_um.trim(), operations: f.operations, is_available: f.is_available };
      if (machine) return mastersApi.machines.update(machine.id, body);
      const created = await mastersApi.machines.create(body);
      await mastersApi.machines.addRate(created.id, { hourly_rate: f.hourly_rate, labour_rate_per_hour: f.labour_rate_per_hour, effective_from: today(), note: "Initial rate" });
      return created;
    },
    { success: machine ? "Machine updated" : "Machine added with its initial rate", onSuccess: onClose },
  );
  const set = (k: keyof MachineForm) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.value });

  function submit(e: FormEvent) {
    e.preventDefault();
    const next: Record<string, string> = {};
    if (!form.name.trim()) next.name = "Enter a name";
    if (!form.machine_type.trim()) next.machine_type = "Enter the machine type";
    if (!isNonNeg(form.achievable_tolerance_mm)) next.achievable_tolerance_mm = "Required (mm)";
    if (!isNonNeg(form.achievable_ra_um)) next.achievable_ra_um = "Required (µm)";
    for (const k of ["max_diameter_mm", "max_length_mm", "travel_x_mm", "travel_y_mm", "travel_z_mm"] as const) if (form[k] && !isNonNeg(form[k])) next[k] = "Number ≥ 0";
    if (form.operations.length === 0) next.operations = "Select at least one operation";
    if (!machine) {
      if (!isNonNeg(form.hourly_rate)) next.hourly_rate = "Enter the machine-hour rate";
      if (!isNonNeg(form.labour_rate_per_hour)) next.labour_rate_per_hour = "Enter the operator rate";
    }
    setErrors(next);
    if (!Object.keys(next).length) mutation.mutate(form);
  }

  return (
    <Modal open={open} onClose={onClose} size="lg" title={machine ? `Edit ${machine.name}` : "Add machine"} description={machine ? "Rates are changed from the rate history (they're effective-dated)." : undefined}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="machine-form" loading={mutation.isPending}>Save machine</Button></>}>
      <form id="machine-form" onSubmit={submit} className="grid gap-4 sm:grid-cols-6" noValidate>
        <Field label="Name" required error={errors.name} className="sm:col-span-3"><Input value={form.name} onChange={set("name")} placeholder="LT-3 CNC Lathe" /></Field>
        <Field label="Machine type" required error={errors.machine_type} className="sm:col-span-3"><Input value={form.machine_type} onChange={set("machine_type")} placeholder="CNC turning centre" /></Field>
        <Field label="Make" className="sm:col-span-3"><Input value={form.make} onChange={set("make")} /></Field>
        <Field label="Model" className="sm:col-span-3"><Input value={form.model} onChange={set("model")} /></Field>
        <Field label="Max Ø (mm)" error={errors.max_diameter_mm} className="sm:col-span-2"><Input value={form.max_diameter_mm} onChange={set("max_diameter_mm")} inputMode="decimal" /></Field>
        <Field label="Max length (mm)" error={errors.max_length_mm} className="sm:col-span-2"><Input value={form.max_length_mm} onChange={set("max_length_mm")} inputMode="decimal" /></Field>
        <Field label="Travel X (mm)" error={errors.travel_x_mm} className="sm:col-span-2"><Input value={form.travel_x_mm} onChange={set("travel_x_mm")} inputMode="decimal" /></Field>
        <Field label="Travel Y (mm)" error={errors.travel_y_mm} className="sm:col-span-2"><Input value={form.travel_y_mm} onChange={set("travel_y_mm")} inputMode="decimal" /></Field>
        <Field label="Travel Z (mm)" error={errors.travel_z_mm} className="sm:col-span-2"><Input value={form.travel_z_mm} onChange={set("travel_z_mm")} inputMode="decimal" /></Field>
        <Field label="Achievable tolerance (mm)" required error={errors.achievable_tolerance_mm} className="sm:col-span-2"><Input value={form.achievable_tolerance_mm} onChange={set("achievable_tolerance_mm")} inputMode="decimal" /></Field>
        <Field label="Achievable finish (µm Ra)" required error={errors.achievable_ra_um} className="sm:col-span-3"><Input value={form.achievable_ra_um} onChange={set("achievable_ra_um")} inputMode="decimal" /></Field>
        {!machine && (
          <>
            <Field label="Machine-hour rate (₹/h)" required error={errors.hourly_rate} className="sm:col-span-3"><Input value={form.hourly_rate} onChange={set("hourly_rate")} inputMode="decimal" /></Field>
            <Field label="Operator rate (₹/h)" required error={errors.labour_rate_per_hour} hint="Labour cost per operator-hour" className="sm:col-span-3"><Input value={form.labour_rate_per_hour} onChange={set("labour_rate_per_hour")} inputMode="decimal" /></Field>
          </>
        )}
        <fieldset className="sm:col-span-6">
          <legend className="mb-2 text-sm font-medium text-slate-700">Supported operations <span className="text-red-600">*</span></legend>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {MACHINE_OPS.map((t) => <Checkbox key={t} label={humanize(t)} checked={form.operations.includes(t)} onChange={(e) => setForm({ ...form, operations: e.target.checked ? [...form.operations, t] : form.operations.filter((x) => x !== t) })} />)}
          </div>
          {errors.operations && <p className="mt-1 text-xs text-red-600">{errors.operations}</p>}
        </fieldset>
        <div className="sm:col-span-6"><Checkbox label="Available for production" checked={form.is_available} onChange={(e) => setForm({ ...form, is_available: e.target.checked })} /></div>
      </form>
    </Modal>
  );
}

const mCol = createColumnHelper<MachineRecord>();

export function MachinesPage() {
  const { can } = useAuth();
  const machines = useQuery({ queryKey: ["machines"], queryFn: mastersApi.machines.list });
  const [q, setQ] = useState("");
  const [modal, setModal] = useState<{ open: boolean; machine: MachineRecord | null }>({ open: false, machine: null });
  const [rates, setRates] = useState<MachineRecord | null>(null);
  const [toDelete, setToDelete] = useState<MachineRecord | null>(null);
  const remove = useAppMutation(mastersApi.machines.remove, { success: "Machine removed", onSuccess: () => setToDelete(null) });
  const canWrite = can("masters:write");

  const columns = useMemo(() => [
    mCol.accessor("name", { header: "Machine", cell: (c) => <div><p className="font-medium text-slate-900">{c.getValue()}</p><p className="text-xs text-slate-500">{c.row.original.machine_type}{c.row.original.make && ` · ${c.row.original.make} ${c.row.original.model}`}</p></div> }),
    mCol.display({ id: "envelope", header: "Envelope", cell: (c) => { const m = c.row.original; return <span className="text-xs">{m.max_diameter_mm ? `Ø${Number(m.max_diameter_mm)} × ${m.max_length_mm ? Number(m.max_length_mm) : "—"} mm` : m.travel_x_mm ? `${Number(m.travel_x_mm)} × ${Number(m.travel_y_mm)} × ${Number(m.travel_z_mm)} mm` : "—"}</span>; } }),
    mCol.accessor("achievable_tolerance_mm", { header: "Capability", cell: (c) => <span className="text-xs">±{Number(c.getValue())} mm · Ra {Number(c.row.original.achievable_ra_um)}</span> }),
    mCol.display({ id: "rate", header: "Machine / operator ₹/h", cell: (c) => <span className="text-xs">{rateCell(c.row.original.current_rate, "hourly_rate")} / {rateCell(c.row.original.current_rate, "labour_rate_per_hour")}</span> }),
    mCol.accessor("is_available", { header: "Status", cell: (c) => (c.getValue() ? <Badge tone="success">Available</Badge> : <Badge tone="warning">Unavailable</Badge>) }),
    mCol.display({ id: "actions", header: () => <span className="sr-only">Actions</span>, cell: (c) => <ActionButtons label={c.row.original.name} onRates={() => setRates(c.row.original)} onEdit={canWrite ? () => setModal({ open: true, machine: c.row.original }) : undefined} onDelete={canWrite ? () => setToDelete(c.row.original) : undefined} /> }),
  ], [canWrite]);

  const rows = (machines.data ?? []).filter((m) => !q || `${m.name} ${m.machine_type} ${m.operations.join(" ")}`.toLowerCase().includes(q.toLowerCase()));
  return (
    <>
      <PageHeader title="Machines" description="Capabilities, machine-hour and operator rates used for feasibility, planning and costing." actions={canWrite && <Button icon={<Plus className="h-4 w-4" />} onClick={() => setModal({ open: true, machine: null })}>Add machine</Button>} />
      <FilterBar><SearchInput value={q} onChange={setQ} placeholder="Search machines or operations…" label="Search machines" /></FilterBar>
      <ListCard query={machines}><DataTable data={rows} columns={columns} caption="Machines" emptyTitle={machines.data?.length ? "No machines match" : "No machines yet"} emptyDescription="Add your machines so SpecRuby can check feasibility and cost operations." /></ListCard>
      <MachineModal open={modal.open} machine={modal.machine} onClose={() => setModal({ open: false, machine: null })} />
      <RatesModal open={Boolean(rates)} onClose={() => setRates(null)} title={rates?.name ?? ""} canWrite={canWrite} load={() => mastersApi.machines.rates(rates!.id)} add={(b) => mastersApi.machines.addRate(rates!.id, b)}
        fields={[{ key: "hourly_rate", label: "Machine ₹/h", required: true }, { key: "labour_rate_per_hour", label: "Operator ₹/h", required: true }]} />
      <ConfirmDialog open={Boolean(toDelete)} onClose={() => setToDelete(null)} onConfirm={() => toDelete && remove.mutate(toDelete.id)} title={`Remove ${toDelete?.name}?`} message="It disappears from planning and costing. Saved estimates keep the rates they were calculated with. Mark a machine unavailable instead if it's only temporarily out of use." confirmLabel="Remove" danger loading={remove.isPending} />
    </>
  );
}

// ── Materials ─────────────────────────────────────────────────────────────
const FORMS: MaterialRecord["form"][] = ["bar", "plate", "tube", "forging", "casting", "sheet"];
type MaterialForm = { grade: string; standard: string; category: string; form: MaterialRecord["form"]; density_kg_m3: string; rate_per_kg: string; scrap_rate_per_kg: string };

function MaterialModal({ open, onClose, material }: { open: boolean; onClose: () => void; material: MaterialRecord | null }) {
  const blank: MaterialForm = { grade: "", standard: "", category: "", form: "bar", density_kg_m3: "", rate_per_kg: "", scrap_rate_per_kg: "" };
  const [form, setForm] = useState<MaterialForm>(blank);
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => {
    if (open) {
      setForm(material ? { ...blank, grade: material.grade, standard: material.standard, category: material.category, form: material.form, density_kg_m3: String(Number(material.density_kg_m3)) } : blank);
      setErrors({});
    }
  }, [open, material]); // eslint-disable-line react-hooks/exhaustive-deps
  const mutation = useAppMutation(
    async (f: MaterialForm) => {
      const body = { grade: f.grade.trim(), standard: f.standard.trim(), category: f.category.trim(), form: f.form, density_kg_m3: f.density_kg_m3.trim() };
      if (material) return mastersApi.materials.update(material.id, body);
      const created = await mastersApi.materials.create(body);
      await mastersApi.materials.addRate(created.id, { rate_per_kg: f.rate_per_kg, scrap_rate_per_kg: f.scrap_rate_per_kg, effective_from: today(), note: "Initial rate" });
      return created;
    },
    { success: material ? "Material updated" : "Material added with its initial rate", onSuccess: onClose },
  );
  const set = (k: keyof MaterialForm) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setForm({ ...form, [k]: e.target.value });
  function submit(e: FormEvent) {
    e.preventDefault();
    const next: Record<string, string> = {};
    if (!form.grade.trim()) next.grade = "Enter the grade";
    if (!isNonNeg(form.density_kg_m3) || Number(form.density_kg_m3) === 0) next.density_kg_m3 = "Enter density (kg/m³)";
    if (!material) {
      if (!isNonNeg(form.rate_per_kg)) next.rate_per_kg = "Enter the buying rate";
      if (!isNonNeg(form.scrap_rate_per_kg)) next.scrap_rate_per_kg = "Enter the scrap rate (0 if none)";
    }
    setErrors(next);
    if (!Object.keys(next).length) mutation.mutate(form);
  }
  return (
    <Modal open={open} onClose={onClose} title={material ? `Edit ${material.grade}` : "Add material"} description={material ? "Buying and scrap rates are changed from the rate history." : undefined}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="material-form" loading={mutation.isPending}>Save</Button></>}>
      <form id="material-form" onSubmit={submit} className="grid gap-4 sm:grid-cols-2" noValidate>
        <Field label="Grade" required error={errors.grade}><Input value={form.grade} onChange={set("grade")} placeholder="EN8 (080M40)" /></Field>
        <Field label="Standard"><Input value={form.standard} onChange={set("standard")} placeholder="BS 970" /></Field>
        <Field label="Category"><Input value={form.category} onChange={set("category")} placeholder="Carbon steel" /></Field>
        <Field label="Stock form"><Select value={form.form} onChange={set("form")} options={FORMS.map((f) => ({ value: f, label: humanize(f) }))} /></Field>
        <Field label="Density (kg/m³)" required error={errors.density_kg_m3}><Input value={form.density_kg_m3} onChange={set("density_kg_m3")} inputMode="decimal" /></Field>
        {!material && (
          <>
            <Field label="Buying rate (₹/kg)" required error={errors.rate_per_kg}><Input value={form.rate_per_kg} onChange={set("rate_per_kg")} inputMode="decimal" /></Field>
            <Field label="Scrap rate (₹/kg)" required error={errors.scrap_rate_per_kg} hint="Paid for chips/offcuts"><Input value={form.scrap_rate_per_kg} onChange={set("scrap_rate_per_kg")} inputMode="decimal" /></Field>
          </>
        )}
      </form>
    </Modal>
  );
}

const matCol = createColumnHelper<MaterialRecord>();

export function MaterialsPage() {
  const { can } = useAuth();
  const materials = useQuery({ queryKey: ["materials"], queryFn: mastersApi.materials.list });
  const [q, setQ] = useState("");
  const [modal, setModal] = useState<{ open: boolean; material: MaterialRecord | null }>({ open: false, material: null });
  const [rates, setRates] = useState<MaterialRecord | null>(null);
  const [toDelete, setToDelete] = useState<MaterialRecord | null>(null);
  const remove = useAppMutation(mastersApi.materials.remove, { success: "Material removed", onSuccess: () => setToDelete(null) });
  const canWrite = can("masters:write");
  const columns = useMemo(() => [
    matCol.accessor("grade", { header: "Grade", cell: (c) => <div><p className="font-medium text-slate-900">{c.getValue()}</p><p className="text-xs text-slate-500">{c.row.original.standard}</p></div> }),
    matCol.accessor("category", { header: "Category" }),
    matCol.accessor("form", { header: "Form", cell: (c) => humanize(c.getValue()) }),
    matCol.accessor("density_kg_m3", { header: "Density", cell: (c) => <span className="tabular-nums">{Number(c.getValue()).toLocaleString("en-IN")} kg/m³</span> }),
    matCol.display({ id: "rate", header: "Rate / kg", cell: (c) => rateCell(c.row.original.current_rate, "rate_per_kg") }),
    matCol.display({ id: "scrap", header: "Scrap / kg", cell: (c) => rateCell(c.row.original.current_rate, "scrap_rate_per_kg") }),
    matCol.display({ id: "since", header: "Rate since", cell: (c) => formatDate(c.row.original.current_rate?.effective_from) }),
    matCol.display({ id: "actions", header: () => <span className="sr-only">Actions</span>, cell: (c) => <ActionButtons label={c.row.original.grade} onRates={() => setRates(c.row.original)} onEdit={canWrite ? () => setModal({ open: true, material: c.row.original }) : undefined} onDelete={canWrite ? () => setToDelete(c.row.original) : undefined} /> }),
  ], [canWrite]);
  const rows = (materials.data ?? []).filter((m) => !q || `${m.grade} ${m.standard} ${m.category}`.toLowerCase().includes(q.toLowerCase()));
  return (
    <>
      <PageHeader title="Materials & rates" description="Raw-material buying and scrap rates used by the cost engine." actions={canWrite && <Button icon={<Plus className="h-4 w-4" />} onClick={() => setModal({ open: true, material: null })}>Add material</Button>} />
      <FilterBar><SearchInput value={q} onChange={setQ} placeholder="Search grade, standard, category…" label="Search materials" /></FilterBar>
      <ListCard query={materials}><DataTable data={rows} columns={columns} caption="Materials" emptyTitle={materials.data?.length ? "No materials match" : "No materials yet"} emptyDescription="Add the grades you buy and their current rates." /></ListCard>
      <MaterialModal open={modal.open} material={modal.material} onClose={() => setModal({ open: false, material: null })} />
      <RatesModal open={Boolean(rates)} onClose={() => setRates(null)} title={rates?.grade ?? ""} canWrite={canWrite} load={() => mastersApi.materials.rates(rates!.id)} add={(b) => mastersApi.materials.addRate(rates!.id, b)}
        fields={[{ key: "rate_per_kg", label: "Buying ₹/kg", required: true }, { key: "scrap_rate_per_kg", label: "Scrap ₹/kg", required: true }]} />
      <ConfirmDialog open={Boolean(toDelete)} onClose={() => setToDelete(null)} onConfirm={() => toDelete && remove.mutate(toDelete.id)} title={`Remove ${toDelete?.grade}?`} message="Saved estimates keep their rates; new estimates can no longer use this material." confirmLabel="Remove" danger loading={remove.isPending} />
    </>
  );
}

// ── Secondary processes & tooling ─────────────────────────────────────────
function ProcessModal({ open, onClose, process }: { open: boolean; onClose: () => void; process: ProcessRecord | null }) {
  const [form, setForm] = useState({ name: "", category: "", rate_basis: "per_piece" as ProcessRecord["rate_basis"], vendor: "", rate: "", minimum_charge: "" });
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => {
    if (open) {
      setForm({ name: process?.name ?? "", category: process?.category ?? "", rate_basis: process?.rate_basis ?? "per_piece", vendor: process?.vendor ?? "", rate: "", minimum_charge: "" });
      setErrors({});
    }
  }, [open, process]);
  const mutation = useAppMutation(
    async () => {
      const body = { name: form.name.trim(), category: form.category.trim(), rate_basis: form.rate_basis, vendor: form.vendor.trim() };
      if (process) return mastersApi.processes.update(process.id, body);
      const created = await mastersApi.processes.create(body);
      await mastersApi.processes.addRate(created.id, { rate: form.rate, minimum_charge: opt(form.minimum_charge), effective_from: today(), note: "Initial rate" });
      return created;
    },
    { success: process ? "Process updated" : "Process added with its initial rate", onSuccess: onClose },
  );
  function submit(e: FormEvent) {
    e.preventDefault();
    const next: Record<string, string> = {};
    if (!form.name.trim()) next.name = "Enter a name";
    if (!process && !isNonNeg(form.rate)) next.rate = "Enter the rate";
    if (!process && form.minimum_charge && !isNonNeg(form.minimum_charge)) next.minimum_charge = "Must be ≥ 0";
    setErrors(next);
    if (!Object.keys(next).length) mutation.mutate(undefined);
  }
  return (
    <Modal open={open} onClose={onClose} title={process ? `Edit ${process.name}` : "Add secondary process"} footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="process-form" loading={mutation.isPending}>Save</Button></>}>
      <form id="process-form" onSubmit={submit} className="grid gap-4 sm:grid-cols-2" noValidate>
        <Field label="Process" required error={errors.name} className="sm:col-span-2"><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Zinc plating" /></Field>
        <Field label="Category"><Input value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} placeholder="plating" /></Field>
        <Field label="Vendor"><Input value={form.vendor} onChange={(e) => setForm({ ...form, vendor: e.target.value })} /></Field>
        <Field label="Rate basis"><Select value={form.rate_basis} onChange={(e) => setForm({ ...form, rate_basis: e.target.value as ProcessRecord["rate_basis"] })} options={[{ value: "per_piece", label: "Per piece" }, { value: "per_kg", label: "Per kg" }, { value: "per_batch", label: "Per batch" }]} /></Field>
        {!process && (
          <>
            <Field label="Rate (₹)" required error={errors.rate}><Input value={form.rate} onChange={(e) => setForm({ ...form, rate: e.target.value })} inputMode="decimal" /></Field>
            <Field label="Minimum charge per batch (₹)" hint="Optional" error={errors.minimum_charge}><Input value={form.minimum_charge} onChange={(e) => setForm({ ...form, minimum_charge: e.target.value })} inputMode="decimal" /></Field>
          </>
        )}
      </form>
    </Modal>
  );
}

function ToolModal({ open, onClose, tool }: { open: boolean; onClose: () => void; tool: ToolRecord | null }) {
  const [form, setForm] = useState({ name: "", tool_type: "", unit_cost: "", parts_per_tool: "", in_stock: true });
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => {
    if (open) {
      setForm(tool ? { name: tool.name, tool_type: tool.tool_type, unit_cost: String(Number(tool.unit_cost)), parts_per_tool: String(tool.parts_per_tool), in_stock: tool.in_stock } : { name: "", tool_type: "", unit_cost: "", parts_per_tool: "", in_stock: true });
      setErrors({});
    }
  }, [open, tool]);
  const mutation = useAppMutation(
    () => {
      const body = { name: form.name.trim(), tool_type: form.tool_type.trim(), unit_cost: form.unit_cost.trim(), parts_per_tool: Number(form.parts_per_tool), in_stock: form.in_stock };
      return tool ? mastersApi.tools.update(tool.id, body) : mastersApi.tools.create(body);
    },
    { success: tool ? "Tool updated" : "Tool added", onSuccess: onClose },
  );
  function submit(e: FormEvent) {
    e.preventDefault();
    const next: Record<string, string> = {};
    if (!form.name.trim()) next.name = "Enter a name";
    if (!isNonNeg(form.unit_cost)) next.unit_cost = "Enter the cost";
    if (!/^\d+$/.test(form.parts_per_tool) || Number(form.parts_per_tool) < 1) next.parts_per_tool = "Whole number ≥ 1";
    setErrors(next);
    if (!Object.keys(next).length) mutation.mutate(undefined);
  }
  return (
    <Modal open={open} onClose={onClose} title={tool ? `Edit ${tool.name}` : "Add tool"} footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="tool-form" loading={mutation.isPending}>Save</Button></>}>
      <form id="tool-form" onSubmit={submit} className="grid gap-4 sm:grid-cols-2" noValidate>
        <Field label="Tool" required error={errors.name} className="sm:col-span-2"><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="CNMG 120408 insert" /></Field>
        <Field label="Type"><Input value={form.tool_type} onChange={(e) => setForm({ ...form, tool_type: e.target.value })} placeholder="Turning insert" /></Field>
        <Field label="Cost per tool / edge (₹)" required error={errors.unit_cost}><Input value={form.unit_cost} onChange={(e) => setForm({ ...form, unit_cost: e.target.value })} inputMode="decimal" /></Field>
        <Field label="Parts per tool / edge" required error={errors.parts_per_tool} hint="Tool life in parts"><Input value={form.parts_per_tool} onChange={(e) => setForm({ ...form, parts_per_tool: e.target.value })} inputMode="numeric" /></Field>
        <div className="flex items-end"><Checkbox label="In stock" checked={form.in_stock} onChange={(e) => setForm({ ...form, in_stock: e.target.checked })} /></div>
      </form>
    </Modal>
  );
}

function GaugeModal({ open, onClose, gauge }: { open: boolean; onClose: () => void; gauge: GaugeRecord | null }) {
  const [form, setForm] = useState({ name: "", gauge_type: "plug" as GaugeRecord["gauge_type"], size: "", in_stock: true });
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open) {
      setForm(gauge ? { name: gauge.name, gauge_type: gauge.gauge_type, size: gauge.size, in_stock: gauge.in_stock } : { name: "", gauge_type: "plug", size: "", in_stock: true });
      setError(null);
    }
  }, [open, gauge]);
  const sized = ["plug", "snap", "ring", "thread_plug", "thread_ring"].includes(form.gauge_type);
  const mutation = useAppMutation(
    () => {
      const body = { ...form, name: form.name.trim(), size: sized ? form.size.trim() : "" };
      return gauge ? mastersApi.gauges.update(gauge.id, body) : mastersApi.gauges.create(body);
    },
    { success: gauge ? "Gauge updated" : "Gauge added", onSuccess: onClose },
  );
  function submit(e: FormEvent) {
    e.preventDefault();
    if (!form.name.trim()) return setError("Enter a name");
    if (sized && !form.size.trim()) return setError("Sized gauges need the size they check, e.g. Ø40 H7 or M18x1.5");
    mutation.mutate(undefined);
  }
  return (
    <Modal open={open} onClose={onClose} title={gauge ? `Edit ${gauge.name}` : "Add gauge"} footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="gauge-form" loading={mutation.isPending}>Save</Button></>}>
      <form id="gauge-form" onSubmit={submit} className="grid gap-4 sm:grid-cols-2" noValidate>
        {error && <p role="alert" className="text-sm text-red-600 sm:col-span-2">{error}</p>}
        <Field label="Gauge / instrument" required className="sm:col-span-2"><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Ø40 H7 plug gauge (GO/NO-GO)" /></Field>
        <Field label="Type"><Select value={form.gauge_type} onChange={(e) => setForm({ ...form, gauge_type: e.target.value as GaugeRecord["gauge_type"] })} options={GAUGE_TYPES.map((t) => ({ value: t, label: humanize(t) }))} /></Field>
        {sized && <Field label="Size checked" required hint="Matched against drawing fits and threads"><Input value={form.size} onChange={(e) => setForm({ ...form, size: e.target.value })} placeholder="Ø40 H7" /></Field>}
        <div className="flex items-end"><Checkbox label="In stock" checked={form.in_stock} onChange={(e) => setForm({ ...form, in_stock: e.target.checked })} /></div>
      </form>
    </Modal>
  );
}

export function ProcessesToolsPage() {
  const { can } = useAuth();
  const canWrite = can("masters:write");
  const processes = useQuery({ queryKey: ["processes"], queryFn: mastersApi.processes.list });
  const tools = useQuery({ queryKey: ["tools"], queryFn: mastersApi.tools.list });
  const gauges = useQuery({ queryKey: ["gauges"], queryFn: mastersApi.gauges.list });
  const [gModal, setGModal] = useState<{ open: boolean; item: GaugeRecord | null }>({ open: false, item: null });
  const [pModal, setPModal] = useState<{ open: boolean; item: ProcessRecord | null }>({ open: false, item: null });
  const [tModal, setTModal] = useState<{ open: boolean; item: ToolRecord | null }>({ open: false, item: null });
  const [rates, setRates] = useState<ProcessRecord | null>(null);
  const [toDelete, setToDelete] = useState<{ kind: "process" | "tool" | "gauge"; id: string; name: string } | null>(null);
  const removers = { process: mastersApi.processes.remove, tool: mastersApi.tools.remove, gauge: mastersApi.gauges.remove };
  const remove = useAppMutation(({ kind, id }: { kind: "process" | "tool" | "gauge"; id: string }) => removers[kind](id), { success: "Removed", onSuccess: () => setToDelete(null) });
  const basisLabel = { per_piece: "/pc", per_kg: "/kg", per_batch: "/batch" };

  return (
    <>
      <PageHeader title="Processes & tooling" description="Secondary-operation rates and tooling costs used by the cost engine, and the gauges checked against process plans." />
      <ListCard query={processes}>
        <CardHeader title="Secondary processes" description="Plating, heat treatment, packing… with effective-dated rates" actions={canWrite && <Button size="sm" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setPModal({ open: true, item: null })}>Add process</Button>} />
        {!processes.data?.length ? <EmptyState title="No secondary processes yet" /> : (
          <ul className="divide-y divide-slate-100">
            {processes.data.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm sm:px-5">
                <div className="min-w-0 flex-1"><p className="font-medium text-slate-900">{p.name}</p><p className="text-xs text-slate-500">{[humanize(p.category || "—"), p.vendor].filter(Boolean).join(" · ")}</p></div>
                <span className="tabular-nums">{p.current_rate ? <>{formatMoney(p.current_rate.rate)}{basisLabel[p.rate_basis]}{p.current_rate.minimum_charge && <span className="text-xs text-slate-500"> · min {formatMoney(p.current_rate.minimum_charge)}/batch</span>}</> : <Badge tone="warning">No rate</Badge>}</span>
                <ActionButtons label={p.name} onRates={() => setRates(p)} onEdit={canWrite ? () => setPModal({ open: true, item: p }) : undefined} onDelete={canWrite ? () => setToDelete({ kind: "process", id: p.id, name: p.name }) : undefined} />
              </li>
            ))}
          </ul>
        )}
      </ListCard>
      <div className="mt-6">
        <ListCard query={tools}>
          <CardHeader title="Cutting tools" description="Tooling cost per part = cost per tool ÷ parts per tool" actions={canWrite && <Button size="sm" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setTModal({ open: true, item: null })}>Add tool</Button>} />
          {!tools.data?.length ? <EmptyState title="No tools yet" /> : (
            <ul className="divide-y divide-slate-100">
              {tools.data.map((t) => (
                <li key={t.id} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm sm:px-5">
                  <div className="min-w-0 flex-1"><p className="font-medium text-slate-900">{t.name}</p><p className="text-xs text-slate-500">{t.tool_type || "—"} {!t.in_stock && <Badge tone="warning">Not in stock</Badge>}</p></div>
                  <span className="text-right text-xs tabular-nums">{formatMoney(t.unit_cost)} ÷ {t.parts_per_tool} pcs = <span className="font-medium">{formatMoney((Number(t.unit_cost) / t.parts_per_tool).toFixed(2))}</span>/pc (indicative)</span>
                  <ActionButtons label={t.name} onEdit={canWrite ? () => setTModal({ open: true, item: t }) : undefined} onDelete={canWrite ? () => setToDelete({ kind: "tool", id: t.id, name: t.name }) : undefined} />
                </li>
              ))}
            </ul>
          )}
        </ListCard>
      </div>
      <div className="mt-6">
        <ListCard query={gauges}>
          <CardHeader title="Gauges & instruments" description="Process plans check required gauges against this list" actions={canWrite && <Button size="sm" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setGModal({ open: true, item: null })}>Add gauge</Button>} />
          {!gauges.data?.length ? <EmptyState title="No gauges yet" description="Add plug, snap and thread gauges and measuring instruments so plans can show what needs procuring." /> : (
            <ul className="divide-y divide-slate-100">
              {gauges.data.map((g) => (
                <li key={g.id} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm sm:px-5">
                  <div className="min-w-0 flex-1"><p className="font-medium text-slate-900">{g.name}</p><p className="text-xs text-slate-500">{humanize(g.gauge_type)}{g.size && ` · ${g.size}`} {!g.in_stock && <Badge tone="warning">Not in stock</Badge>}</p></div>
                  <ActionButtons label={g.name} onEdit={canWrite ? () => setGModal({ open: true, item: g }) : undefined} onDelete={canWrite ? () => setToDelete({ kind: "gauge", id: g.id, name: g.name }) : undefined} />
                </li>
              ))}
            </ul>
          )}
        </ListCard>
      </div>
      <GaugeModal open={gModal.open} gauge={gModal.item} onClose={() => setGModal({ open: false, item: null })} />
      <ProcessModal open={pModal.open} process={pModal.item} onClose={() => setPModal({ open: false, item: null })} />
      <ToolModal open={tModal.open} tool={tModal.item} onClose={() => setTModal({ open: false, item: null })} />
      <RatesModal open={Boolean(rates)} onClose={() => setRates(null)} title={rates?.name ?? ""} canWrite={canWrite} load={() => mastersApi.processes.rates(rates!.id)} add={(b) => mastersApi.processes.addRate(rates!.id, b)}
        fields={[{ key: "rate", label: "Rate", required: true }, { key: "minimum_charge", label: "Minimum charge", required: false }]} />
      <ConfirmDialog open={Boolean(toDelete)} onClose={() => setToDelete(null)} onConfirm={() => toDelete && remove.mutate(toDelete)} title={`Remove ${toDelete?.name}?`} message="Saved estimates keep their values; new estimates can no longer use it." confirmLabel="Remove" danger loading={remove.isPending} />
    </>
  );
}
