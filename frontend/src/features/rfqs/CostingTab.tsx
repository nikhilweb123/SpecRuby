import { useQuery } from "@tanstack/react-query";
import { Calculator, CheckCircle2, GitCompare, Plus, RotateCcw, Save, Trash2 } from "lucide-react";
import { type ReactNode, useMemo, useState } from "react";

import { useAuth } from "../../app/auth";
import { Badge, EnumBadge, type Tone } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { Checkbox, Field, Input, Select } from "../../components/ui/Form";
import { Modal } from "../../components/ui/Modal";
import { Alert, EmptyState, ErrorState, Spinner } from "../../components/ui/States";
import type { Rfq } from "../../demo/types";
import { ApiError } from "../../lib/api";
import { type EstimateInputs, type EstimateRequest, type EstimateResultPayload, type QuantityResult, type SavedEstimate, analysisApi, currentDoc, engineeringApi, estimateApi, rfqApi } from "../../lib/backend";
import { formatDateTime, formatMoney, humanize } from "../../lib/format";
import { useAppMutation } from "../../lib/mutation";
import { useMasters, useOrganization } from "../../lib/queries";

const ESTIMATE_TONES: Record<string, Tone> = { draft: "warning", approved: "success", superseded: "neutral" };

type OpRow = { description: string; machine_id: string; setup_minutes: string; cycle_minutes: string; operators: string; machine_rate_per_hour: string; labour_rate_per_hour: string };
type ToolRow = { tool_id: string; description: string; tool_cost: string; parts_per_tool: string };
type OneTimeRow = { description: string; amount: string; amortise_over_qty: string };
type SecRow = { process_id: string; description: string; basis: string; rate: string; minimum_charge: string; weight_kg: string };
interface Form {
  quantities: number[];
  material_id: string;
  material_desc: string;
  rate_per_kg: string;
  scrap_rate_per_kg: string;
  gross_weight_kg: string;
  net_weight_kg: string;
  wastage_pct: string;
  operations: OpRow[];
  tooling: ToolRow[];
  one_time: OneTimeRow[];
  secondary: SecRow[];
  rejection_pct: string;
  overhead_pct: string;
  profit_pct: string;
  notes: string;
}

const blankOp = (): OpRow => ({ description: "", machine_id: "", setup_minutes: "", cycle_minutes: "", operators: "1", machine_rate_per_hour: "", labour_rate_per_hour: "" });
const blankTool = (): ToolRow => ({ tool_id: "", description: "", tool_cost: "", parts_per_tool: "" });
const blankSec = (): SecRow => ({ process_id: "", description: "", basis: "", rate: "", minimum_charge: "", weight_kg: "" });
const v = (s: string) => (s.trim() === "" ? null : s.trim());

function toRequest(f: Form): EstimateRequest {
  return {
    quantities: f.quantities,
    material: { material_id: v(f.material_id), description: v(f.material_desc), rate_per_kg: v(f.rate_per_kg), scrap_rate_per_kg: v(f.scrap_rate_per_kg), gross_weight_kg: v(f.gross_weight_kg), net_weight_kg: v(f.net_weight_kg), wastage_pct: v(f.wastage_pct) },
    operations: f.operations.map((o) => ({ description: o.description.trim() || "Operation", machine_id: v(o.machine_id), setup_minutes: v(o.setup_minutes), cycle_minutes: v(o.cycle_minutes), operators: o.operators.trim() || "1", machine_rate_per_hour: v(o.machine_rate_per_hour), labour_rate_per_hour: v(o.labour_rate_per_hour) })),
    tooling: f.tooling.map((t) => ({ tool_id: v(t.tool_id), description: v(t.description), tool_cost: v(t.tool_cost), parts_per_tool: v(t.parts_per_tool) })),
    one_time: f.one_time.map((o) => ({ description: o.description.trim() || "One-time cost", amount: v(o.amount), amortise_over_qty: o.amortise_over_qty.trim() ? Number(o.amortise_over_qty) : null })),
    secondary: f.secondary.map((s) => ({ process_id: v(s.process_id), description: v(s.description), basis: v(s.basis), rate: v(s.rate), minimum_charge: v(s.minimum_charge), weight_kg: v(s.weight_kg) })),
    rejection_pct: v(f.rejection_pct), overhead_pct: v(f.overhead_pct), profit_pct: v(f.profit_pct), notes: f.notes,
  };
}

/** "operations[0].cycle_minutes" → "Operation 1: cycle minutes" */
function fieldLabel(path: string): string {
  return path.replace(/^(\w+)\[(\d+)\]\./, (_m, group: string, i: string) => `${humanize(group).replace(/s$/, "")} ${Number(i) + 1}: `).replace(/^material\./, "Material: ").replace(/_/g, " ");
}

function Breakdown({ q, warnings }: { q: QuantityResult; warnings?: string[] }) {
  return (
    <div>
      <div className="relative overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-slate-500"><tr><th className="py-1.5 font-medium">Cost element</th><th className="py-1.5 font-medium">Basis</th><th className="py-1.5 text-right font-medium">₹ / pc</th></tr></thead>
          <tbody className="divide-y divide-slate-100">
            {q.lines.map((l, i) => (
              <tr key={i}>
                <td className="py-1.5 pr-3 text-slate-700">{l.description}</td>
                <td className="py-1.5 pr-3 font-mono text-xs text-slate-500">{l.basis}</td>
                <td className={`py-1.5 text-right tabular-nums ${Number(l.amount) < 0 ? "text-emerald-700" : "text-slate-900"}`}>{formatMoney(l.amount)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot className="border-t-2 border-slate-200 text-sm">
            <tr><td colSpan={2} className="pt-2 text-slate-600">Direct cost</td><td className="pt-2 text-right tabular-nums">{formatMoney(q.direct_cost)}</td></tr>
            <tr><td colSpan={2} className="text-slate-600">Rejection allowance</td><td className="text-right tabular-nums">{formatMoney(q.rejection)}</td></tr>
            <tr><td colSpan={2} className="text-slate-600">Overhead</td><td className="text-right tabular-nums">{formatMoney(q.overhead)}</td></tr>
            <tr><td colSpan={2} className="font-medium text-slate-900">Cost per piece</td><td className="text-right font-medium tabular-nums">{formatMoney(q.cost_per_piece)}</td></tr>
            <tr><td colSpan={2} className="text-slate-600">Profit</td><td className="text-right tabular-nums">{formatMoney(q.profit)}</td></tr>
            <tr><td colSpan={2} className="pt-1 font-semibold text-slate-900">Price per piece</td><td className="pt-1 text-right text-lg font-semibold text-navy-800 tabular-nums">{formatMoney(q.price_per_piece)}</td></tr>
            <tr><td colSpan={2} className="text-slate-600">Batch of {q.quantity.toLocaleString("en-IN")}</td><td className="text-right font-medium tabular-nums">{formatMoney(q.batch_price)}</td></tr>
          </tfoot>
        </table>
      </div>
      {warnings?.map((w) => <p key={w} className="mt-2 text-xs text-amber-800">⚠ {w}</p>)}
    </div>
  );
}

function ResultView({ result, inputs }: { result: EstimateResultPayload; inputs?: EstimateInputs }) {
  const [qty, setQty] = useState(result.results[0]?.quantity ?? 0);
  const q = result.results.find((r) => r.quantity === qty) ?? result.results[0];
  if (!q) return null;
  return (
    <div className="space-y-3">
      {result.results.length > 1 && (
        <div className="flex flex-wrap gap-2" role="group" aria-label="Quantity">
          {result.results.map((r) => (
            <button key={r.quantity} type="button" onClick={() => setQty(r.quantity)} aria-pressed={r.quantity === q.quantity} className={`rounded-md px-3 py-1 text-xs font-medium ring-1 ${r.quantity === q.quantity ? "bg-navy-700 text-white ring-navy-700" : "ring-slate-300 hover:bg-slate-50"}`}>
              {r.quantity.toLocaleString("en-IN")} pcs · {formatMoney(r.price_per_piece)}
            </button>
          ))}
        </div>
      )}
      <Breakdown q={q} warnings={result.warnings} />
      {inputs && (
        <details className="text-xs">
          <summary className="cursor-pointer text-navy-700">Where each input came from</summary>
          <ul className="mt-2 space-y-0.5 text-slate-600">
            {Object.entries(inputs.sources).map(([k, s]) => <li key={k}><span className="font-mono">{fieldLabel(k)}</span>: {s}</li>)}
          </ul>
          <p className="mt-1 text-slate-500">Rates as of {inputs.rates_as_of} · {result.engine_version}</p>
        </details>
      )}
    </div>
  );
}

function Section({ title, onAdd, addLabel, children }: { title: string; onAdd?: () => void; addLabel?: string; children: ReactNode }) {
  return (
    <fieldset className="space-y-2 border-t border-slate-100 pt-4">
      <div className="flex items-center justify-between">
        <legend className="text-sm font-semibold text-slate-900">{title}</legend>
        {onAdd && <Button size="sm" variant="ghost" icon={<Plus className="h-3.5 w-3.5" />} onClick={onAdd}>{addLabel}</Button>}
      </div>
      {children}
    </fieldset>
  );
}

function RemoveRow({ onClick, label }: { onClick: () => void; label: string }) {
  return <button type="button" onClick={onClick} className="self-end rounded p-2 text-slate-400 hover:bg-red-50 hover:text-red-600" aria-label={label}><Trash2 className="h-4 w-4" /></button>;
}

export function CostingTab({ rfq }: { rfq: Rfq }) {
  const { can } = useAuth();
  const organization = useOrganization();
  const masters = useMasters();
  const analysis = useQuery({ queryKey: ["analysis", rfq.id], queryFn: () => analysisApi.get(rfq.id) });
  const planning = useQuery({ queryKey: ["plans", rfq.id], queryFn: () => engineeringApi.plans(rfq.id), select: (plans) => ({ plan: currentDoc(plans) }) });
  const estimates = useQuery({ queryKey: ["estimates", rfq.id], queryFn: () => estimateApi.list(rfq.id) });

  const empty: Form = { quantities: rfq.quantities, material_id: "", material_desc: "", rate_per_kg: "", scrap_rate_per_kg: "", gross_weight_kg: "", net_weight_kg: "", wastage_pct: "", operations: [blankOp()], tooling: [], one_time: [], secondary: [], rejection_pct: "", overhead_pct: "", profit_pct: "", notes: "" };
  const [form, setForm] = useState<Form>(empty);
  const [preview, setPreview] = useState<{ inputs: EstimateInputs; result: EstimateResultPayload } | null>(null);
  const [missing, setMissing] = useState<string[]>([]);
  const [calcError, setCalcError] = useState<unknown>(null);
  const [calculating, setCalculating] = useState(false);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [compareSel, setCompareSel] = useState<string[]>([]);
  const [comparing, setComparing] = useState(false);

  const update = (patch: Partial<Form>) => {
    setForm((f) => ({ ...f, ...patch }));
    setPreview(null); // a shown result always matches the inputs on screen
    setMissing([]);
  };
  const setRow = <K extends "operations" | "tooling" | "one_time" | "secondary">(key: K, i: number, patch: Partial<Form[K][number]>) =>
    update({ [key]: form[key].map((r, idx) => (idx === i ? { ...r, ...patch } : r)) } as Partial<Form>);

  const save = useAppMutation(
    async () => {
      const estimate = await estimateApi.save(rfq.id, toRequest(form));
      if (rfq.status === "in_review") await rfqApi.changeStatus(rfq.id, "costed", `Estimate v${estimate.version} saved`);
      return estimate;
    },
    { success: (e) => `Estimate v${e.version} saved. An engineer must approve it before quoting.`, onSuccess: () => setPreview(null) },
  );
  const approve = useAppMutation(
    async (e: SavedEstimate) => {
      const done = await estimateApi.approve(e.id);
      if (rfq.status === "costed") await rfqApi.changeStatus(rfq.id, "approved", `Estimate v${done.version} approved`);
      return done;
    },
    { success: (e) => `Estimate v${e.version} approved` },
  );
  const comparison = useQuery({ queryKey: ["compare", ...compareSel], queryFn: () => estimateApi.compare(compareSel[0]!, compareSel[1]!), enabled: comparing && compareSel.length === 2 });

  const outsourced = useMemo(() => (planning.data?.plan?.operations ?? []).filter((o) => o.is_outsourced), [planning.data]);

  function prefill() {
    if (!masters.data) return;
    const confirmed = (analysis.data?.characteristics ?? []).filter((c) => c.review_status === "confirmed");
    // Whole-grade match ignoring case and punctuation ("EN8 (080M40)" ≠ "EN AW-6082-T6"); ambiguous → leave blank
    const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, "");
    const materialText = norm(confirmed.find((c) => c.characteristic_type === "material")?.text_value ?? "");
    const matches = materialText ? masters.data.materials.filter((m) => norm(m.grade) && materialText.includes(norm(m.grade))) : [];
    const material = matches.length === 1 ? matches[0] : undefined;
    const mass = confirmed.find((c) => c.characteristic_type === "mass" && c.nominal_value);
    const plan = planning.data?.plan;
    const ops = (plan?.operations ?? []).filter((o) => o.machine_id && !o.is_outsourced);
    const toolIds = [...new Set((plan?.operations ?? []).flatMap((o) => o.tools.map((t) => t.tool_id)).filter((id): id is string => Boolean(id)))];
    const tools = toolIds.map((id) => masters.data!.tools.find((t) => t.id === id)).filter(Boolean);
    const secondary = outsourced.map((o) => {
      const process = masters.data!.processes.find((p) => p.id === o.process_id);
      return { ...blankSec(), process_id: process?.id ?? "", description: process ? "" : o.description };
    });
    update({
      quantities: rfq.quantities,
      material_id: material?.id ?? "", material_desc: "", rate_per_kg: "", scrap_rate_per_kg: "",
      gross_weight_kg: mass?.nominal_value ?? "", net_weight_kg: "", wastage_pct: "",
      operations: ops.length ? ops.map((o) => ({ ...blankOp(), description: `${o.sequence} ${o.description}`, machine_id: o.machine_id ?? "", setup_minutes: o.setup_minutes ?? "", cycle_minutes: o.cycle_minutes && Number(o.cycle_minutes) > 0 ? o.cycle_minutes : "" })) : [blankOp()],
      tooling: tools.map((t) => ({ ...blankTool(), tool_id: t!.id })),
      secondary,
      one_time: [], rejection_pct: "", overhead_pct: "", profit_pct: "",
    });
  }

  async function calculate() {
    setCalculating(true);
    setCalcError(null);
    setMissing([]);
    try {
      setPreview(await estimateApi.preview(rfq.id, toRequest(form)));
    } catch (err) {
      if (err instanceof ApiError && err.code === "MISSING_INPUTS") setMissing((err.details as { missing: string[] }).missing);
      else setCalcError(err);
    } finally {
      setCalculating(false);
    }
  }

  if (masters.isPending || analysis.isPending || planning.isPending || estimates.isPending) return <Spinner />;
  if (masters.error) return <ErrorState error={masters.error} />;
  const m = masters.data!;
  const pendingReview = analysis.data?.characteristics.some((c) => c.review_status === "pending");
  const settings = organization.settings;
  const machineRate = (id: string) => m.machines.find((x) => x.id === id)?.current_rate;
  const list = estimates.data ?? [];
  const closed = ["won", "lost", "cancelled"].includes(rfq.status);
  const isMissing = (path: string) => missing.includes(path);
  const err = (path: string) => (isMissing(path) ? "Required" : undefined);
  const selectedMaterialRate = m.materials.find((x) => x.id === form.material_id)?.current_rate;

  return (
    <div className="space-y-6">
      {pendingReview && <Alert tone="warning" title="Some drawing values are still awaiting review">Only engineer-confirmed values are used to pre-fill the estimate.</Alert>}

      {can("rfq:write") && !closed && (
        <div className="grid gap-6 xl:grid-cols-5">
          <Card className="xl:col-span-3">
            <CardHeader
              title="New estimate"
              description="Leave a rate blank to use the master rate in force today; type a value to override it (overrides are recorded)."
              actions={<Button size="sm" variant="secondary" icon={<RotateCcw className="h-3.5 w-3.5" />} onClick={prefill}>Pre-fill from RFQ data</Button>}
            />
            <CardBody className="space-y-4">
              <div>
                <p className="mb-1 text-sm font-medium text-slate-700">Quantities (price breaks)</p>
                <div className="flex flex-wrap gap-4">
                  {rfq.quantities.map((q) => (
                    <Checkbox key={q} label={`${q.toLocaleString("en-IN")} pcs`} checked={form.quantities.includes(q)} onChange={(e) => update({ quantities: e.target.checked ? [...form.quantities, q].sort((a, b) => a - b) : form.quantities.filter((x) => x !== q) })} />
                  ))}
                </div>
                {isMissing("quantities") && <p className="mt-1 text-xs text-red-600">Choose at least one quantity</p>}
              </div>

              <Section title="Material">
                <div className="grid gap-3 sm:grid-cols-3">
                  <Field label="Material" className="sm:col-span-3"><Select value={form.material_id} onChange={(e) => update({ material_id: e.target.value })} placeholder="Not in master: enter rates below" options={m.materials.map((x) => ({ value: x.id, label: `${x.grade} · ${humanize(x.form)}${x.current_rate ? ` · ${formatMoney(x.current_rate.rate_per_kg)}/kg` : " · no rate"}` }))} /></Field>
                  {!form.material_id && <Field label="Description" className="sm:col-span-3"><Input value={form.material_desc} onChange={(e) => update({ material_desc: e.target.value })} placeholder="e.g. Customer-supplied bar" /></Field>}
                  <Field label="Gross (stock) weight, kg" required error={err("material.gross_weight_kg")} hint="Per piece, before machining"><Input value={form.gross_weight_kg} onChange={(e) => update({ gross_weight_kg: e.target.value })} inputMode="decimal" /></Field>
                  <Field label="Finished (net) weight, kg" hint="Enables scrap credit"><Input value={form.net_weight_kg} onChange={(e) => update({ net_weight_kg: e.target.value })} inputMode="decimal" /></Field>
                  <Field label="Wastage %" error={err("material.wastage_pct")} hint="Cutting/handling loss"><Input value={form.wastage_pct} onChange={(e) => update({ wastage_pct: e.target.value })} placeholder={settings.default_wastage_pct ? `Org default ${settings.default_wastage_pct}` : "Required"} inputMode="decimal" /></Field>
                  <Field label="Rate ₹/kg" error={err("material.rate_per_kg")}><Input value={form.rate_per_kg} onChange={(e) => update({ rate_per_kg: e.target.value })} placeholder={selectedMaterialRate ? `Master ${Number(selectedMaterialRate.rate_per_kg)}` : "Required"} inputMode="decimal" /></Field>
                  <Field label="Scrap ₹/kg" error={err("material.scrap_rate_per_kg")}><Input value={form.scrap_rate_per_kg} onChange={(e) => update({ scrap_rate_per_kg: e.target.value })} placeholder={selectedMaterialRate ? `Master ${Number(selectedMaterialRate.scrap_rate_per_kg)}` : form.net_weight_kg ? "Required" : "—"} inputMode="decimal" /></Field>
                </div>
              </Section>

              <Section title="Operations" onAdd={() => update({ operations: [...form.operations, blankOp()] })} addLabel="Add operation">
                {form.operations.map((o, i) => {
                  const rate = machineRate(o.machine_id);
                  const p = `operations[${i}].`;
                  return (
                    <div key={i} className="grid gap-2 rounded-md border border-slate-200 p-3 sm:grid-cols-12">
                      <Field label="Operation" className="sm:col-span-5"><Input value={o.description} onChange={(e) => setRow("operations", i, { description: e.target.value })} /></Field>
                      <Field label="Machine" className="sm:col-span-6"><Select value={o.machine_id} onChange={(e) => setRow("operations", i, { machine_id: e.target.value })} placeholder="None: enter rates" options={m.machines.map((x) => ({ value: x.id, label: `${x.name}${x.is_available ? "" : " (unavailable)"}` }))} /></Field>
                      {form.operations.length > 1 && <RemoveRow onClick={() => update({ operations: form.operations.filter((_, idx) => idx !== i) })} label={`Remove operation ${i + 1}`} />}
                      <Field label="Setup min" error={err(p + "setup_minutes")} className="sm:col-span-2"><Input value={o.setup_minutes} onChange={(e) => setRow("operations", i, { setup_minutes: e.target.value })} inputMode="decimal" /></Field>
                      <Field label="Cycle min/pc" error={err(p + "cycle_minutes")} className="sm:col-span-2"><Input value={o.cycle_minutes} onChange={(e) => setRow("operations", i, { cycle_minutes: e.target.value })} inputMode="decimal" /></Field>
                      <Field label="Operators" className="sm:col-span-2"><Input value={o.operators} onChange={(e) => setRow("operations", i, { operators: e.target.value })} inputMode="decimal" /></Field>
                      <Field label="Machine ₹/h" error={err(p + "machine_rate_per_hour")} className="sm:col-span-3"><Input value={o.machine_rate_per_hour} onChange={(e) => setRow("operations", i, { machine_rate_per_hour: e.target.value })} placeholder={rate ? `Master ${Number(rate.hourly_rate)}` : "Required"} inputMode="decimal" /></Field>
                      <Field label="Operator ₹/h" error={err(p + "labour_rate_per_hour")} className="sm:col-span-3"><Input value={o.labour_rate_per_hour} onChange={(e) => setRow("operations", i, { labour_rate_per_hour: e.target.value })} placeholder={rate ? `Master ${Number(rate.labour_rate_per_hour)}` : "Required"} inputMode="decimal" /></Field>
                    </div>
                  );
                })}
              </Section>

              <Section title="Tooling (perishable)" onAdd={() => update({ tooling: [...form.tooling, blankTool()] })} addLabel="Add tool">
                {form.tooling.length === 0 && <p className="text-xs text-slate-500">No tooling lines.</p>}
                {form.tooling.map((t, i) => {
                  const tool = m.tools.find((x) => x.id === t.tool_id);
                  return (
                    <div key={i} className="grid gap-2 sm:grid-cols-12">
                      <Field label="Tool" className="sm:col-span-5"><Select value={t.tool_id} onChange={(e) => setRow("tooling", i, { tool_id: e.target.value })} placeholder="Not in master" options={m.tools.map((x) => ({ value: x.id, label: x.name }))} /></Field>
                      <Field label="₹ per tool" error={err(`tooling[${i}].tool_cost`)} className="sm:col-span-3"><Input value={t.tool_cost} onChange={(e) => setRow("tooling", i, { tool_cost: e.target.value })} placeholder={tool ? `Master ${Number(tool.unit_cost)}` : "Required"} inputMode="decimal" /></Field>
                      <Field label="Parts / tool" error={err(`tooling[${i}].parts_per_tool`)} className="sm:col-span-3"><Input value={t.parts_per_tool} onChange={(e) => setRow("tooling", i, { parts_per_tool: e.target.value })} placeholder={tool ? `Master ${tool.parts_per_tool}` : "Required"} inputMode="decimal" /></Field>
                      <RemoveRow onClick={() => update({ tooling: form.tooling.filter((_, idx) => idx !== i) })} label={`Remove tool ${i + 1}`} />
                    </div>
                  );
                })}
              </Section>

              <Section title="One-time costs (fixtures, programming)" onAdd={() => update({ one_time: [...form.one_time, { description: "", amount: "", amortise_over_qty: "" }] })} addLabel="Add one-time cost">
                {form.one_time.length === 0 && <p className="text-xs text-slate-500">None.</p>}
                {form.one_time.map((o, i) => (
                  <div key={i} className="grid gap-2 sm:grid-cols-12">
                    <Field label="Description" className="sm:col-span-5"><Input value={o.description} onChange={(e) => setRow("one_time", i, { description: e.target.value })} /></Field>
                    <Field label="Amount ₹" error={err(`one_time[${i}].amount`)} className="sm:col-span-3"><Input value={o.amount} onChange={(e) => setRow("one_time", i, { amount: e.target.value })} inputMode="decimal" /></Field>
                    <Field label="Amortise over pcs" error={err(`one_time[${i}].amortise_over_qty`)} className="sm:col-span-3"><Input value={o.amortise_over_qty} onChange={(e) => setRow("one_time", i, { amortise_over_qty: e.target.value })} inputMode="numeric" /></Field>
                    <RemoveRow onClick={() => update({ one_time: form.one_time.filter((_, idx) => idx !== i) })} label={`Remove one-time cost ${i + 1}`} />
                  </div>
                ))}
              </Section>

              <Section title="Secondary operations" onAdd={() => update({ secondary: [...form.secondary, blankSec()] })} addLabel="Add secondary operation">
                {form.secondary.length === 0 && <p className="text-xs text-slate-500">None{outsourced.length ? `, but the plan outsources ${outsourced.map((o) => humanize(o.operation_type).toLowerCase()).join(", ")}` : ""}.</p>}
                {form.secondary.map((s, i) => {
                  const process = m.processes.find((x) => x.id === s.process_id);
                  const basis = s.basis || process?.rate_basis || "";
                  return (
                    <div key={i} className="grid gap-2 sm:grid-cols-12">
                      <Field label="Process" className="sm:col-span-4"><Select value={s.process_id} onChange={(e) => setRow("secondary", i, { process_id: e.target.value })} placeholder={s.description ? `Not in master: ${s.description}` : "Not in master"} options={m.processes.map((x) => ({ value: x.id, label: x.name }))} /></Field>
                      {!process && <Field label="Basis" className="sm:col-span-2"><Select value={s.basis} onChange={(e) => setRow("secondary", i, { basis: e.target.value })} placeholder="Choose…" options={[{ value: "per_piece", label: "Per piece" }, { value: "per_kg", label: "Per kg" }, { value: "per_batch", label: "Per batch" }]} /></Field>}
                      <Field label={`Rate ₹${basis ? ` (${humanize(basis).toLowerCase()})` : ""}`} error={err(`secondary[${i}].rate`)} className="sm:col-span-2"><Input value={s.rate} onChange={(e) => setRow("secondary", i, { rate: e.target.value })} placeholder={process?.current_rate ? `Master ${Number(process.current_rate.rate)}` : "Required"} inputMode="decimal" /></Field>
                      {basis === "per_kg" && <Field label="Weight kg" error={err(`secondary[${i}].weight_kg`)} className="sm:col-span-2"><Input value={s.weight_kg} onChange={(e) => setRow("secondary", i, { weight_kg: e.target.value })} inputMode="decimal" /></Field>}
                      <RemoveRow onClick={() => update({ secondary: form.secondary.filter((_, idx) => idx !== i) })} label={`Remove secondary operation ${i + 1}`} />
                    </div>
                  );
                })}
              </Section>

              <Section title="Allowances and margin">
                <div className="grid gap-3 sm:grid-cols-3">
                  <Field label="Rejection %" error={err("rejection_pct")}><Input value={form.rejection_pct} onChange={(e) => update({ rejection_pct: e.target.value })} placeholder={settings.default_rejection_pct ? `Org default ${settings.default_rejection_pct}` : "Required"} inputMode="decimal" /></Field>
                  <Field label="Overhead %" error={err("overhead_pct")}><Input value={form.overhead_pct} onChange={(e) => update({ overhead_pct: e.target.value })} placeholder={settings.default_overhead_pct ? `Org default ${settings.default_overhead_pct}` : "Required"} inputMode="decimal" /></Field>
                  <Field label="Profit %" error={err("profit_pct")}><Input value={form.profit_pct} onChange={(e) => update({ profit_pct: e.target.value })} placeholder={settings.default_margin_pct ? `Org default ${settings.default_margin_pct}` : "Required"} inputMode="decimal" /></Field>
                  <Field label="Notes" className="sm:col-span-3"><Input value={form.notes} onChange={(e) => update({ notes: e.target.value })} /></Field>
                </div>
              </Section>

              <div className="flex flex-wrap gap-2">
                <Button icon={<Calculator className="h-4 w-4" />} onClick={() => void calculate()} loading={calculating}>Calculate</Button>
                {preview && <Button variant="secondary" icon={<Save className="h-4 w-4" />} onClick={() => save.mutate(undefined)} loading={save.isPending}>Save as estimate v{(list[0]?.version ?? 0) + 1}</Button>}
              </div>
            </CardBody>
          </Card>

          <Card className="xl:col-span-2">
            <CardHeader title="Result" description="Calculated on the server; every line shows its formula." />
            <CardBody>
              {missing.length > 0 ? (
                <Alert tone="warning" title="Missing inputs">The engine needs: {missing.map(fieldLabel).join(", ")}. Nothing is assumed.</Alert>
              ) : calcError ? (
                <ErrorState error={calcError} />
              ) : preview ? (
                <ResultView result={preview.result} inputs={preview.inputs} />
              ) : (
                <EmptyState title="No calculation yet" description="Pre-fill or enter the inputs, then calculate." icon={<Calculator className="h-5 w-5" />} />
              )}
            </CardBody>
          </Card>
        </div>
      )}

      <Card>
        <CardHeader
          title="Estimate history"
          description="Every version keeps its resolved inputs, their sources and the result. Later rate changes don't alter saved versions."
          actions={list.length > 1 && <Button size="sm" variant="secondary" icon={<GitCompare className="h-3.5 w-3.5" />} disabled={compareSel.length !== 2} onClick={() => setComparing(true)}>Compare selected</Button>}
        />
        {estimates.error ? <div className="p-4"><ErrorState error={estimates.error} /></div> : list.length === 0 ? <EmptyState title="No estimates saved yet" /> : (
          <ul className="divide-y divide-slate-100">
            {list.map((e) => {
              const first = e.result.results[0];
              return (
                <li key={e.id} className="px-4 py-3 sm:px-5">
                  <div className="flex flex-wrap items-center gap-3">
                    {list.length > 1 && (
                      <input type="checkbox" aria-label={`Select version ${e.version} to compare`} className="rounded border-slate-300" checked={compareSel.includes(e.id)} onChange={(ev) => setCompareSel(ev.target.checked ? [...compareSel, e.id].slice(-2) : compareSel.filter((x) => x !== e.id))} />
                    )}
                    <button type="button" onClick={() => setExpanded(expanded === e.id ? null : e.id)} className="text-sm font-medium text-navy-800 hover:underline" aria-expanded={expanded === e.id}>Version {e.version}</button>
                    <EnumBadge value={e.status} tones={ESTIMATE_TONES} />
                    {first && <span className="text-sm text-slate-900 tabular-nums">{formatMoney(first.price_per_piece)} / pc at {first.quantity.toLocaleString("en-IN")}</span>}
                    <span className="text-xs text-slate-500">{e.created_by_name ?? "—"} · {formatDateTime(e.created_at)}</span>
                    {e.approved_by_name && <Badge tone="success"><CheckCircle2 className="h-3 w-3" /> {e.approved_by_name}</Badge>}
                    {e.status === "draft" && can("engineering:approve") && <Button size="sm" className="ml-auto" onClick={() => approve.mutate(e)} loading={approve.isPending}>Approve</Button>}
                  </div>
                  {expanded === e.id && <div className="mt-4 max-w-3xl">{e.notes && <p className="mb-2 text-sm text-slate-600">{e.notes}</p>}<ResultView result={e.result} inputs={e.inputs} /></div>}
                </li>
              );
            })}
          </ul>
        )}
      </Card>

      <Modal open={comparing} onClose={() => setComparing(false)} size="lg" title="Compare estimate versions">
        {comparison.isPending ? <Spinner /> : comparison.error ? <ErrorState error={comparison.error} /> : comparison.data && (
          comparison.data.by_quantity.length === 0 ? <p className="text-sm text-slate-600">The versions share no quantity to compare.</p> :
          comparison.data.by_quantity.map((q) => (
            <div key={q.quantity} className="mb-4">
              <p className="mb-1 text-sm font-medium">At {q.quantity.toLocaleString("en-IN")} pcs (v{comparison.data!.a.version} → v{comparison.data!.b.version})</p>
              {q.changes.length === 0 ? <p className="text-sm text-slate-500">No differences.</p> : (
                <table className="w-full text-sm">
                  <thead className="text-left text-xs text-slate-500"><tr><th className="py-1">Line</th><th className="py-1 text-right">v{comparison.data!.a.version}</th><th className="py-1 text-right">v{comparison.data!.b.version}</th><th className="py-1 text-right">Δ</th></tr></thead>
                  <tbody className="divide-y divide-slate-100">
                    {q.changes.map((c) => (
                      <tr key={c.description}><td className="py-1 pr-2">{humanize(c.description)}</td><td className="py-1 text-right tabular-nums">{formatMoney(c.a)}</td><td className="py-1 text-right tabular-nums">{formatMoney(c.b)}</td><td className={`py-1 text-right tabular-nums ${Number(c.difference) > 0 ? "text-red-700" : "text-emerald-700"}`}>{Number(c.difference) > 0 ? "+" : ""}{formatMoney(c.difference)}</td></tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          ))
        )}
      </Modal>
    </div>
  );
}
