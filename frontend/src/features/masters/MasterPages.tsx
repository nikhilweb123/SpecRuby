import { useQuery } from "@tanstack/react-query";
import { createColumnHelper } from "@tanstack/react-table";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { type FormEvent, useEffect, useMemo, useState } from "react";

import { useAuth } from "../../app/auth";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, PageHeader } from "../../components/ui/Card";
import { DataTable } from "../../components/ui/DataTable";
import { Checkbox, Field, FilterBar, Input, SearchInput, Select } from "../../components/ui/Form";
import { ConfirmDialog, Modal } from "../../components/ui/Modal";
import { Alert, Spinner } from "../../components/ui/States";
import { OPERATION_TYPES } from "../../demo/rules";
import { deleteMachine, deleteMaterial, listMachines, listMaterials, saveMachine, saveMaterial } from "../../demo/service";
import type { Machine, Material } from "../../demo/types";
import { formatDate, formatMoney, humanize } from "../../lib/format";
import { useAppMutation } from "../../lib/mutation";

const isNonNeg = (v: string) => v.trim() !== "" && Number.isFinite(Number(v)) && Number(v) >= 0;
const optNum = (v: string) => (v.trim() === "" ? null : Number(v));

// ── Machines ────────────────────────────────────────────────────────────────
type MachineForm = Record<"name" | "machine_type" | "make" | "model" | "max_diameter_mm" | "max_length_mm" | "travel_x_mm" | "travel_y_mm" | "travel_z_mm" | "achievable_tolerance_mm" | "achievable_ra_um" | "hourly_rate", string> & { operations: string[]; is_available: boolean };

function machineToForm(m?: Machine): MachineForm {
  const s = (v: number | null | undefined) => (v === null || v === undefined ? "" : String(v));
  return { name: m?.name ?? "", machine_type: m?.machine_type ?? "", make: m?.make ?? "", model: m?.model ?? "", max_diameter_mm: s(m?.max_diameter_mm), max_length_mm: s(m?.max_length_mm), travel_x_mm: s(m?.travel_x_mm), travel_y_mm: s(m?.travel_y_mm), travel_z_mm: s(m?.travel_z_mm), achievable_tolerance_mm: m?.achievable_tolerance_mm ?? "", achievable_ra_um: m?.achievable_ra_um ?? "", hourly_rate: m?.hourly_rate ?? "", operations: m?.operations ?? [], is_available: m?.is_available ?? true };
}

function MachineModal({ open, onClose, machine }: { open: boolean; onClose: () => void; machine: Machine | null }) {
  const [form, setForm] = useState<MachineForm>(machineToForm());
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => {
    if (open) {
      setForm(machineToForm(machine ?? undefined));
      setErrors({});
    }
  }, [open, machine]);
  const mutation = useAppMutation(saveMachine, { success: machine ? "Machine updated" : "Machine added", onSuccess: onClose });
  const set = (k: keyof MachineForm) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.value });

  function submit(e: FormEvent) {
    e.preventDefault();
    const next: Record<string, string> = {};
    if (!form.name.trim()) next.name = "Enter a name";
    if (!form.machine_type.trim()) next.machine_type = "Enter the machine type";
    if (!isNonNeg(form.hourly_rate)) next.hourly_rate = "Enter the hourly rate";
    if (!isNonNeg(form.achievable_tolerance_mm)) next.achievable_tolerance_mm = "Required (mm)";
    if (!isNonNeg(form.achievable_ra_um)) next.achievable_ra_um = "Required (µm)";
    for (const k of ["max_diameter_mm", "max_length_mm", "travel_x_mm", "travel_y_mm", "travel_z_mm"] as const) if (form[k] && !isNonNeg(form[k])) next[k] = "Number ≥ 0";
    if (form.operations.length === 0) next.operations = "Select at least one operation";
    setErrors(next);
    if (Object.keys(next).length) return;
    mutation.mutate({ id: machine?.id, name: form.name.trim(), machine_type: form.machine_type.trim(), make: form.make.trim(), model: form.model.trim(), max_diameter_mm: optNum(form.max_diameter_mm), max_length_mm: optNum(form.max_length_mm), travel_x_mm: optNum(form.travel_x_mm), travel_y_mm: optNum(form.travel_y_mm), travel_z_mm: optNum(form.travel_z_mm), achievable_tolerance_mm: form.achievable_tolerance_mm, achievable_ra_um: form.achievable_ra_um, hourly_rate: Number(form.hourly_rate).toFixed(2), operations: form.operations, is_available: form.is_available });
  }

  return (
    <Modal open={open} onClose={onClose} size="lg" title={machine ? `Edit ${machine.name}` : "Add machine"}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="machine-form" loading={mutation.isPending}>Save machine</Button></>}>
      <form id="machine-form" onSubmit={submit} className="grid gap-4 sm:grid-cols-6" noValidate>
        <Field label="Name" required error={errors.name} className="sm:col-span-3"><Input value={form.name} onChange={set("name")} placeholder="LT-3 CNC Lathe" /></Field>
        <Field label="Machine type" required error={errors.machine_type} className="sm:col-span-3"><Input value={form.machine_type} onChange={set("machine_type")} placeholder="CNC turning centre" /></Field>
        <Field label="Make" className="sm:col-span-3"><Input value={form.make} onChange={set("make")} /></Field>
        <Field label="Model" className="sm:col-span-3"><Input value={form.model} onChange={set("model")} /></Field>
        <Field label="Max Ø (mm)" error={errors.max_diameter_mm} className="sm:col-span-2"><Input value={form.max_diameter_mm} onChange={set("max_diameter_mm")} inputMode="decimal" /></Field>
        <Field label="Max length (mm)" error={errors.max_length_mm} className="sm:col-span-2"><Input value={form.max_length_mm} onChange={set("max_length_mm")} inputMode="decimal" /></Field>
        <Field label="Hourly rate (₹)" required error={errors.hourly_rate} className="sm:col-span-2"><Input value={form.hourly_rate} onChange={set("hourly_rate")} inputMode="decimal" /></Field>
        <Field label="Travel X (mm)" error={errors.travel_x_mm} className="sm:col-span-2"><Input value={form.travel_x_mm} onChange={set("travel_x_mm")} inputMode="decimal" /></Field>
        <Field label="Travel Y (mm)" error={errors.travel_y_mm} className="sm:col-span-2"><Input value={form.travel_y_mm} onChange={set("travel_y_mm")} inputMode="decimal" /></Field>
        <Field label="Travel Z (mm)" error={errors.travel_z_mm} className="sm:col-span-2"><Input value={form.travel_z_mm} onChange={set("travel_z_mm")} inputMode="decimal" /></Field>
        <Field label="Achievable tolerance (mm)" required error={errors.achievable_tolerance_mm} className="sm:col-span-3"><Input value={form.achievable_tolerance_mm} onChange={set("achievable_tolerance_mm")} inputMode="decimal" /></Field>
        <Field label="Achievable finish (µm Ra)" required error={errors.achievable_ra_um} className="sm:col-span-3"><Input value={form.achievable_ra_um} onChange={set("achievable_ra_um")} inputMode="decimal" /></Field>
        <fieldset className="sm:col-span-6">
          <legend className="mb-2 text-sm font-medium text-slate-700">Supported operations <span className="text-red-600">*</span></legend>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {OPERATION_TYPES.filter((t) => !["heat_treatment", "plating", "anodising", "painting", "deburring", "inspection"].includes(t)).map((t) => (
              <Checkbox key={t} label={humanize(t)} checked={form.operations.includes(t)} onChange={(e) => setForm({ ...form, operations: e.target.checked ? [...form.operations, t] : form.operations.filter((x) => x !== t) })} />
            ))}
          </div>
          {errors.operations && <p className="mt-1 text-xs text-red-600">{errors.operations}</p>}
        </fieldset>
        <div className="sm:col-span-6"><Checkbox label="Available for production" checked={form.is_available} onChange={(e) => setForm({ ...form, is_available: e.target.checked })} /></div>
      </form>
    </Modal>
  );
}

const mCol = createColumnHelper<Machine>();

export function MachinesPage() {
  const { can } = useAuth();
  const machines = useQuery({ queryKey: ["machines"], queryFn: listMachines });
  const [q, setQ] = useState("");
  const [modal, setModal] = useState<{ open: boolean; machine: Machine | null }>({ open: false, machine: null });
  const [toDelete, setToDelete] = useState<Machine | null>(null);
  const remove = useAppMutation(deleteMachine, { success: "Machine removed", onSuccess: () => setToDelete(null) });
  const canWrite = can("masters:write");

  const columns = useMemo(() => [
    mCol.accessor("name", { header: "Machine", cell: (c) => <div><p className="font-medium text-slate-900">{c.getValue()}</p><p className="text-xs text-slate-500">{c.row.original.machine_type} · {c.row.original.make} {c.row.original.model}</p></div> }),
    mCol.display({ id: "envelope", header: "Envelope", cell: (c) => { const m = c.row.original; return <span className="text-xs">{m.max_diameter_mm ? `Ø${m.max_diameter_mm} × ${m.max_length_mm ?? "—"} mm` : m.travel_x_mm ? `${m.travel_x_mm} × ${m.travel_y_mm} × ${m.travel_z_mm} mm` : "—"}</span>; } }),
    mCol.accessor("achievable_tolerance_mm", { header: "Capability", cell: (c) => <span className="text-xs">±{c.getValue()} mm · Ra {c.row.original.achievable_ra_um}</span> }),
    mCol.accessor("operations", { header: "Operations", enableSorting: false, cell: (c) => <span className="text-xs text-slate-600">{c.getValue().map(humanize).join(", ")}</span> }),
    mCol.accessor("hourly_rate", { header: "Rate / h", sortingFn: (a, b) => Number(a.original.hourly_rate) - Number(b.original.hourly_rate), cell: (c) => <span className="tabular-nums">{formatMoney(c.getValue())}</span> }),
    mCol.accessor("is_available", { header: "Status", cell: (c) => (c.getValue() ? <Badge tone="success">Available</Badge> : <Badge tone="warning">Unavailable</Badge>) }),
    ...(canWrite ? [mCol.display({ id: "actions", header: () => <span className="sr-only">Actions</span>, cell: (c) => (
      <div className="flex gap-1">
        <button type="button" onClick={(e) => { e.stopPropagation(); setModal({ open: true, machine: c.row.original }); }} className="rounded p-1.5 text-slate-500 hover:bg-slate-100" aria-label={`Edit ${c.row.original.name}`}><Pencil className="h-4 w-4" /></button>
        <button type="button" onClick={(e) => { e.stopPropagation(); setToDelete(c.row.original); }} className="rounded p-1.5 text-slate-500 hover:bg-red-50 hover:text-red-600" aria-label={`Delete ${c.row.original.name}`}><Trash2 className="h-4 w-4" /></button>
      </div>
    ) })] : []),
  ], [canWrite]);

  const rows = (machines.data ?? []).filter((m) => !q || `${m.name} ${m.machine_type} ${m.operations.join(" ")}`.toLowerCase().includes(q.toLowerCase()));

  return (
    <>
      <PageHeader title="Machines" description="Capabilities and rates used for feasibility, process planning and costing."
        actions={canWrite && <Button icon={<Plus className="h-4 w-4" />} onClick={() => setModal({ open: true, machine: null })}>Add machine</Button>} />
      <FilterBar><SearchInput value={q} onChange={setQ} placeholder="Search machines or operations…" label="Search machines" /></FilterBar>
      <div className="mb-4"><Alert tone="info">Demo rates are illustrative. Replace them with your own shop rates before costing real enquiries.</Alert></div>
      <Card>{machines.isPending ? <Spinner /> : <DataTable data={rows} columns={columns} caption="Machines" emptyTitle={machines.data?.length ? "No machines match" : "No machines yet"} emptyDescription="Add your machines so SpecRuby can check feasibility and cost operations." />}</Card>
      <MachineModal open={modal.open} machine={modal.machine} onClose={() => setModal({ open: false, machine: null })} />
      <ConfirmDialog open={Boolean(toDelete)} onClose={() => setToDelete(null)} onConfirm={() => toDelete && remove.mutate(toDelete.id)} title={`Remove ${toDelete?.name}?`} message="Machines used in a process plan cannot be removed; mark them unavailable instead." confirmLabel="Remove" danger loading={remove.isPending} />
    </>
  );
}

// ── Materials ───────────────────────────────────────────────────────────────
const FORMS: Material["form"][] = ["bar", "plate", "tube", "forging", "casting", "sheet"];
type MaterialForm = { grade: string; standard: string; category: string; density_kg_m3: string; form: Material["form"]; rate_per_kg: string; scrap_rate_per_kg: string; effective_from: string };

function MaterialModal({ open, onClose, material }: { open: boolean; onClose: () => void; material: Material | null }) {
  const blank: MaterialForm = { grade: "", standard: "", category: "", density_kg_m3: "", form: "bar", rate_per_kg: "", scrap_rate_per_kg: "", effective_from: new Date().toISOString().slice(0, 10) };
  const [form, setForm] = useState<MaterialForm>(blank);
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => {
    if (open) {
      setForm(material ? { ...material, density_kg_m3: String(material.density_kg_m3), effective_from: new Date().toISOString().slice(0, 10) } : blank);
      setErrors({});
    }
  }, [open, material]); // eslint-disable-line react-hooks/exhaustive-deps
  const mutation = useAppMutation(saveMaterial, { success: material ? "Material rate updated" : "Material added", onSuccess: onClose });
  const set = (k: keyof MaterialForm) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setForm({ ...form, [k]: e.target.value });

  function submit(e: FormEvent) {
    e.preventDefault();
    const next: Record<string, string> = {};
    if (!form.grade.trim()) next.grade = "Enter the grade";
    if (!isNonNeg(form.density_kg_m3) || Number(form.density_kg_m3) === 0) next.density_kg_m3 = "Enter density (kg/m³)";
    if (!isNonNeg(form.rate_per_kg)) next.rate_per_kg = "Enter the buying rate";
    if (!isNonNeg(form.scrap_rate_per_kg)) next.scrap_rate_per_kg = "Enter the scrap rate (0 if none)";
    if (!form.effective_from) next.effective_from = "Choose a date";
    setErrors(next);
    if (Object.keys(next).length) return;
    mutation.mutate({ id: material?.id, grade: form.grade.trim(), standard: form.standard.trim(), category: form.category.trim(), density_kg_m3: Number(form.density_kg_m3), form: form.form, rate_per_kg: Number(form.rate_per_kg).toFixed(2), scrap_rate_per_kg: Number(form.scrap_rate_per_kg).toFixed(2), effective_from: form.effective_from });
  }

  return (
    <Modal open={open} onClose={onClose} title={material ? `Update ${material.grade}` : "Add material"} description={material ? "Saved estimates keep the rate they were calculated with." : undefined}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="material-form" loading={mutation.isPending}>Save</Button></>}>
      <form id="material-form" onSubmit={submit} className="grid gap-4 sm:grid-cols-2" noValidate>
        <Field label="Grade" required error={errors.grade}><Input value={form.grade} onChange={set("grade")} placeholder="EN8 (080M40)" /></Field>
        <Field label="Standard"><Input value={form.standard} onChange={set("standard")} placeholder="BS 970" /></Field>
        <Field label="Category"><Input value={form.category} onChange={set("category")} placeholder="Carbon steel" /></Field>
        <Field label="Stock form"><Select value={form.form} onChange={set("form")} options={FORMS.map((f) => ({ value: f, label: humanize(f) }))} /></Field>
        <Field label="Density (kg/m³)" required error={errors.density_kg_m3}><Input value={form.density_kg_m3} onChange={set("density_kg_m3")} inputMode="decimal" /></Field>
        <Field label="Effective from" required error={errors.effective_from}><Input type="date" value={form.effective_from} onChange={set("effective_from")} /></Field>
        <Field label="Buying rate (₹/kg)" required error={errors.rate_per_kg}><Input value={form.rate_per_kg} onChange={set("rate_per_kg")} inputMode="decimal" /></Field>
        <Field label="Scrap rate (₹/kg)" required error={errors.scrap_rate_per_kg}><Input value={form.scrap_rate_per_kg} onChange={set("scrap_rate_per_kg")} inputMode="decimal" /></Field>
      </form>
    </Modal>
  );
}

const matCol = createColumnHelper<Material>();

export function MaterialsPage() {
  const { can } = useAuth();
  const materials = useQuery({ queryKey: ["materials"], queryFn: listMaterials });
  const [q, setQ] = useState("");
  const [modal, setModal] = useState<{ open: boolean; material: Material | null }>({ open: false, material: null });
  const [toDelete, setToDelete] = useState<Material | null>(null);
  const remove = useAppMutation(deleteMaterial, { success: "Material removed", onSuccess: () => setToDelete(null) });
  const canWrite = can("masters:write");

  const columns = useMemo(() => [
    matCol.accessor("grade", { header: "Grade", cell: (c) => <div><p className="font-medium text-slate-900">{c.getValue()}</p><p className="text-xs text-slate-500">{c.row.original.standard}</p></div> }),
    matCol.accessor("category", { header: "Category" }),
    matCol.accessor("form", { header: "Form", cell: (c) => humanize(c.getValue()) }),
    matCol.accessor("density_kg_m3", { header: "Density", cell: (c) => <span className="tabular-nums">{c.getValue().toLocaleString("en-IN")} kg/m³</span> }),
    matCol.accessor("rate_per_kg", { header: "Rate / kg", sortingFn: (a, b) => Number(a.original.rate_per_kg) - Number(b.original.rate_per_kg), cell: (c) => <span className="tabular-nums">{formatMoney(c.getValue())}</span> }),
    matCol.accessor("scrap_rate_per_kg", { header: "Scrap / kg", cell: (c) => <span className="tabular-nums">{formatMoney(c.getValue())}</span> }),
    matCol.accessor("effective_from", { header: "Effective from", cell: (c) => formatDate(c.getValue()) }),
    ...(canWrite ? [matCol.display({ id: "actions", header: () => <span className="sr-only">Actions</span>, cell: (c) => (
      <div className="flex gap-1">
        <button type="button" onClick={() => setModal({ open: true, material: c.row.original })} className="rounded p-1.5 text-slate-500 hover:bg-slate-100" aria-label={`Edit ${c.row.original.grade}`}><Pencil className="h-4 w-4" /></button>
        <button type="button" onClick={() => setToDelete(c.row.original)} className="rounded p-1.5 text-slate-500 hover:bg-red-50 hover:text-red-600" aria-label={`Delete ${c.row.original.grade}`}><Trash2 className="h-4 w-4" /></button>
      </div>
    ) })] : []),
  ], [canWrite]);

  const rows = (materials.data ?? []).filter((m) => !q || `${m.grade} ${m.standard} ${m.category}`.toLowerCase().includes(q.toLowerCase()));

  return (
    <>
      <PageHeader title="Materials & rates" description="Raw-material buying and scrap rates used by the cost engine."
        actions={canWrite && <Button icon={<Plus className="h-4 w-4" />} onClick={() => setModal({ open: true, material: null })}>Add material</Button>} />
      <FilterBar><SearchInput value={q} onChange={setQ} placeholder="Search grade, standard, category…" label="Search materials" /></FilterBar>
      <div className="mb-4"><Alert tone="info">Demo rates are illustrative, not market prices.</Alert></div>
      <Card>{materials.isPending ? <Spinner /> : <DataTable data={rows} columns={columns} caption="Materials" emptyTitle={materials.data?.length ? "No materials match" : "No materials yet"} emptyDescription="Add the grades you buy and their current rates." />}</Card>
      <MaterialModal open={modal.open} material={modal.material} onClose={() => setModal({ open: false, material: null })} />
      <ConfirmDialog open={Boolean(toDelete)} onClose={() => setToDelete(null)} onConfirm={() => toDelete && remove.mutate(toDelete.id)} title={`Remove ${toDelete?.grade}?`} message="Saved estimates keep their rates; new estimates can no longer use this material." confirmLabel="Remove" danger loading={remove.isPending} />
    </>
  );
}
