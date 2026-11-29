import { useQuery } from "@tanstack/react-query";
import { Calculator, CheckCircle2, RotateCcw, Save } from "lucide-react";
import { type FormEvent, useMemo, useState } from "react";

import { useAuth, useUser } from "../../app/auth";
import { Badge, EnumBadge, type Tone } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { Field, Input, Select } from "../../components/ui/Form";
import { Alert, EmptyState, ErrorState, Spinner } from "../../components/ui/States";
import { approveEstimate, getPlanning, listEstimates, saveEstimate } from "../../demo/service";
import type { CostInputSources, CostInputs, Estimate, PieceCostResult, Rfq } from "../../demo/types";
import { ApiError } from "../../lib/api";
import { calculatePieceCost } from "../../lib/calculations";
import { formatDateTime, formatMoney, humanize } from "../../lib/format";
import { analysisApi, rfqApi } from "../../lib/backend";
import { useAppMutation } from "../../lib/mutation";
import { useMasters, useOrganization } from "../../lib/queries";

type FormValues = Omit<CostInputs, "batch_quantity"> & { batch_quantity: string };

const FIELDS: { key: keyof FormValues; label: string; unit: string }[] = [
  { key: "material_rate_per_kg", label: "Material rate", unit: "₹/kg" },
  { key: "gross_weight_kg", label: "Gross weight", unit: "kg" },
  { key: "machine_rate_per_hour", label: "Machine rate", unit: "₹/h" },
  { key: "cycle_time_hours", label: "Cycle time", unit: "h/pc" },
  { key: "setup_time_hours", label: "Setup time", unit: "h/batch" },
  { key: "secondary_cost_per_piece", label: "Secondary operations", unit: "₹/pc" },
  { key: "overhead_pct", label: "Overhead", unit: "%" },
  { key: "margin_pct", label: "Margin", unit: "%" },
];

const ESTIMATE_TONES: Record<string, Tone> = { draft: "warning", approved: "success", superseded: "neutral" };
const EMPTY: FormValues = { material_rate_per_kg: "", gross_weight_kg: "", machine_rate_per_hour: "", cycle_time_hours: "", setup_time_hours: "", batch_quantity: "", secondary_cost_per_piece: "", overhead_pct: "", margin_pct: "" };

/** Minutes → hours as a decimal string (input preparation only, max 4 dp). */
const minutesToHours = (min: number) => String(Math.round((min / 60) * 10000) / 10000);

function Breakdown({ result }: { result: PieceCostResult }) {
  return (
    <div>
      <table className="w-full text-sm">
        <tbody className="divide-y divide-slate-100">
          {result.lines.map((l) => (
            <tr key={l.category}>
              <td className="py-2 text-slate-600">{l.description}</td>
              <td className="py-2 text-right text-slate-900 tabular-nums">{formatMoney(l.amount)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot className="border-t-2 border-slate-200">
          <tr><td className="pt-3 text-slate-600">Cost per piece</td><td className="pt-3 text-right font-medium tabular-nums">{formatMoney(result.cost_per_piece)}</td></tr>
          <tr><td className="py-1 font-semibold text-slate-900">Price per piece</td><td className="py-1 text-right text-lg font-semibold text-navy-800 tabular-nums">{formatMoney(result.price_per_piece)}</td></tr>
          <tr><td className="text-slate-600">Batch of {result.batch_quantity.toLocaleString("en-IN")}</td><td className="text-right font-medium tabular-nums">{formatMoney(result.batch_price)}</td></tr>
        </tfoot>
      </table>
      <p className="mt-3 text-xs text-slate-500">Calculated by backend engine {result.engine_version} (Decimal arithmetic, half-up rounding).</p>
    </div>
  );
}

export function CostingTab({ rfq }: { rfq: Rfq }) {
  const { can } = useAuth();
  const user = useUser();
  const lookups = useMasters();
  const organization = useOrganization();
  const analysis = useQuery({ queryKey: ["analysis", rfq.id], queryFn: () => analysisApi.get(rfq.id) });
  const planning = useQuery({ queryKey: ["planning", rfq.id], queryFn: () => getPlanning(rfq.id) });
  const estimates = useQuery({ queryKey: ["estimates", rfq.id], queryFn: () => listEstimates(rfq.id) });

  const [form, setForm] = useState<FormValues>(EMPTY);
  const [sources, setSources] = useState<CostInputSources>({});
  const [result, setResult] = useState<PieceCostResult | null>(null);
  const [calcError, setCalcError] = useState<unknown>(null);
  const [missing, setMissing] = useState<string[]>([]);
  const [calculating, setCalculating] = useState(false);
  const [expanded, setExpanded] = useState<string | null>(null);

  /** Pull each input from confirmed data and masters, naming the source. Anything not found stays blank. */
  const prefill = useMemo(() => {
    if (!lookups.data || !analysis.data || !planning.data) return null;
    const usable = analysis.data.characteristics.filter((c) => c.review_status === "confirmed");
    const values: FormValues = { ...EMPTY, batch_quantity: String(rfq.quantities[0] ?? "") };
    const src: CostInputSources = { batch_quantity: "RFQ quantity" };

    const materialText = usable.find((c) => c.characteristic_type === "material")?.text_value?.toLowerCase() ?? "";
    const material = lookups.data.materials.find((m) => materialText && materialText.includes(m.grade.split(" ")[0]!.toLowerCase()));
    if (material) {
      values.material_rate_per_kg = material.rate_per_kg;
      src.material_rate_per_kg = `Material master · ${material.grade} ${material.form}`;
    }
    const mass = usable.find((c) => c.characteristic_type === "mass" && c.nominal_value);
    if (mass) {
      values.gross_weight_kg = mass.nominal_value!;
      src.gross_weight_kg = `${humanize(mass.provenance)} · ${mass.label}`;
    }
    const plan = planning.data.plan;
    if (plan) {
      const machined = plan.operations.filter((o) => o.machine_id);
      const byMachine = new Map<string, number>();
      for (const o of machined) byMachine.set(o.machine_id!, (byMachine.get(o.machine_id!) ?? 0) + o.cycle_time_min);
      const main = [...byMachine.entries()].sort((a, b) => b[1] - a[1])[0];
      const machine = main && lookups.data.machines.find((m) => m.id === main[0]);
      if (machine) {
        values.machine_rate_per_hour = machine.hourly_rate;
        src.machine_rate_per_hour = `Machine master · ${machine.name} (most cycle time)`;
      }
      const cycle = plan.operations.reduce((s, o) => s + o.cycle_time_min, 0);
      const setup = plan.operations.reduce((s, o) => s + o.setup_time_min, 0);
      if (cycle > 0) {
        values.cycle_time_hours = minutesToHours(cycle);
        src.cycle_time_hours = `Process plan v${plan.version} · Σ cycle ${cycle} min`;
      }
      if (setup > 0) {
        values.setup_time_hours = minutesToHours(setup);
        src.setup_time_hours = `Process plan v${plan.version} · Σ setup ${setup} min`;
      }
    }
    // Defaults come from organisation settings; if none are set they stay blank (never assumed).
    if (organization.settings.default_overhead_pct) {
      values.overhead_pct = organization.settings.default_overhead_pct;
      src.overhead_pct = "Organisation cost settings";
    }
    if (organization.settings.default_margin_pct) {
      values.margin_pct = organization.settings.default_margin_pct;
      src.margin_pct = "Organisation cost settings";
    }
    return { values, src };
  }, [lookups.data, analysis.data, planning.data, rfq.quantities, organization.settings]);

  const save = useAppMutation(
    async () => {
      const inputs: CostInputs = { ...form, batch_quantity: Number(form.batch_quantity) };
      const estimate = await saveEstimate(rfq.id, inputs, sources, result!, user.full_name);
      if (rfq.status === "in_review") await rfqApi.changeStatus(rfq.id, "costed", `Estimate v${estimate.version} saved`);
      return estimate;
    },
    { success: (e) => `Estimate v${e.version} saved. An engineer must approve it before quoting.`, onSuccess: () => setResult(null) },
  );
  const approve = useAppMutation(
    async (id: string) => {
      const estimate = await approveEstimate(id, user.full_name);
      if (rfq.status === "costed") await rfqApi.changeStatus(rfq.id, "approved", `Estimate v${estimate.version} approved`);
      return estimate;
    },
    { success: (e) => `Estimate v${e.version} approved` },
  );

  if (lookups.isPending || analysis.isPending || planning.isPending || estimates.isPending) return <Spinner />;

  const pendingReview = analysis.data?.characteristics.some((c) => c.review_status === "pending");
  const outsourcedOps = (planning.data?.plan?.operations ?? []).filter((o) => o.is_outsourced);
  const secondaryHint = outsourcedOps.length
    ? `Required: cost per piece of ${outsourcedOps.map((o) => `${humanize(o.operation_type).toLowerCase()} (op ${o.sequence})`).join(", ")}`
    : undefined;
  const canWrite = can("rfq:write");

  function update(key: keyof FormValues, value: string, source = "Entered manually") {
    setForm((f) => ({ ...f, [key]: value }));
    setSources((s) => ({ ...s, [key]: source }));
    setResult(null); // a result must always match the inputs shown
    setMissing([]);
  }

  async function calculate(e: FormEvent) {
    e.preventDefault();
    setCalculating(true);
    setCalcError(null);
    setMissing([]);
    try {
      // Blank secondary cost is only "none" when the plan has no outsourced operations; otherwise it's missing.
      let secondary = form.secondary_cost_per_piece;
      if (secondary === "") {
        if (outsourcedOps.length) {
          setMissing(["secondary_cost_per_piece"]);
          return;
        }
        secondary = "0";
        update("secondary_cost_per_piece", "0", "No outsourced operations in the plan");
      }
      setResult(await calculatePieceCost({ ...form, secondary_cost_per_piece: secondary, batch_quantity: form.batch_quantity === "" ? undefined : Number(form.batch_quantity) } as Partial<CostInputs>));
    } catch (err) {
      if (err instanceof ApiError && err.code === "MISSING_INPUTS") setMissing((err.details as { missing: string[] }).missing);
      else setCalcError(err);
    } finally {
      setCalculating(false);
    }
  }

  const list = estimates.data ?? [];

  return (
    <div className="space-y-6">
      {pendingReview && <Alert tone="warning" title="Some drawing values are still awaiting review">Only confirmed values are used to pre-fill the estimate.</Alert>}

      {canWrite && (
        <div className="grid gap-6 lg:grid-cols-5">
          <Card className="lg:col-span-3">
            <CardHeader
              title="New estimate"
              description="Each input shows its source. Change any value to override it; overrides are recorded."
              actions={prefill && <Button size="sm" variant="secondary" icon={<RotateCcw className="h-3.5 w-3.5" />} onClick={() => { setForm(prefill.values); setSources(prefill.src); setResult(null); setMissing([]); }}>Pre-fill from RFQ data</Button>}
            />
            <CardBody>
              <form onSubmit={calculate} className="grid gap-4 sm:grid-cols-2" noValidate>
                <Field label="Batch quantity" hint={sources.batch_quantity}>
                  <Select
                    value={form.batch_quantity}
                    onChange={(e) => update("batch_quantity", e.target.value, "RFQ quantity")}
                    placeholder="Choose…"
                    options={rfq.quantities.map((q) => ({ value: String(q), label: q.toLocaleString("en-IN") }))}
                  />
                </Field>
                {FIELDS.map((f) => (
                  <Field
                    key={f.key}
                    label={`${f.label} (${f.unit})`}
                    hint={sources[f.key as keyof CostInputs] ?? (f.key === "secondary_cost_per_piece" ? secondaryHint : undefined) ?? "Not set"}
                    error={missing.includes(f.key) ? (f.key === "secondary_cost_per_piece" && secondaryHint) || "Required" : undefined}
                  >
                    <Input value={form[f.key]} onChange={(e) => update(f.key, e.target.value)} inputMode="decimal" />
                  </Field>
                ))}
                <div className="flex flex-wrap gap-2 sm:col-span-2">
                  <Button type="submit" icon={<Calculator className="h-4 w-4" />} loading={calculating}>Calculate</Button>
                  {result && <Button variant="secondary" icon={<Save className="h-4 w-4" />} onClick={() => save.mutate(undefined)} loading={save.isPending}>Save as estimate v{list.length + 1}</Button>}
                </div>
              </form>
            </CardBody>
          </Card>
          <Card className="lg:col-span-2">
            <CardHeader title="Result" />
            <CardBody>
              {missing.length > 0 ? (
                <Alert tone="warning" title="Missing inputs">The engine needs: {missing.map((m) => humanize(m)).join(", ")}. Nothing is assumed.</Alert>
              ) : calcError ? (
                <ErrorState error={calcError} />
              ) : result ? (
                <Breakdown result={result} />
              ) : (
                <EmptyState title="No calculation yet" description="Pre-fill or enter the inputs, then calculate." icon={<Calculator className="h-5 w-5" />} />
              )}
            </CardBody>
          </Card>
        </div>
      )}

      <Card>
        <CardHeader title="Estimate history" description="Every saved estimate keeps its inputs, their sources and the engine result." />
        {list.length === 0 ? (
          <EmptyState title="No estimates saved yet" />
        ) : (
          <ul className="divide-y divide-slate-100">
            {list.map((e: Estimate) => (
              <li key={e.id} className="px-4 py-3 sm:px-5">
                <div className="flex flex-wrap items-center gap-3">
                  <button type="button" onClick={() => setExpanded(expanded === e.id ? null : e.id)} className="text-sm font-medium text-navy-800 hover:underline" aria-expanded={expanded === e.id}>
                    Version {e.version}
                  </button>
                  <EnumBadge value={e.status} tones={ESTIMATE_TONES} />
                  <span className="text-sm text-slate-900 tabular-nums">{formatMoney(e.result.price_per_piece)} / pc</span>
                  <span className="text-xs text-slate-500">qty {e.inputs.batch_quantity.toLocaleString("en-IN")} · {e.created_by} · {formatDateTime(e.created_at)}</span>
                  {e.approved_by && <Badge tone="success"><CheckCircle2 className="h-3 w-3" /> {e.approved_by}</Badge>}
                  {e.status === "draft" && can("engineering:approve") && (
                    <Button size="sm" className="ml-auto" onClick={() => approve.mutate(e.id)} loading={approve.isPending}>Approve</Button>
                  )}
                </div>
                {expanded === e.id && (
                  <div className="mt-4 grid gap-6 lg:grid-cols-2">
                    <div>
                      <p className="mb-2 text-xs font-semibold tracking-wide text-slate-500 uppercase">Inputs and sources</p>
                      <table className="w-full text-sm">
                        <tbody className="divide-y divide-slate-100">
                          {[{ key: "batch_quantity", label: "Batch quantity", unit: "pcs" }, ...FIELDS].map((f) => (
                            <tr key={f.key}>
                              <td className="py-1.5 text-slate-600">{f.label}</td>
                              <td className="py-1.5 text-right font-mono text-xs">{String(e.inputs[f.key as keyof CostInputs])} {f.unit}</td>
                              <td className="py-1.5 pl-3 text-xs text-slate-500">{e.input_sources[f.key as keyof CostInputs] ?? "—"}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <div>
                      <p className="mb-2 text-xs font-semibold tracking-wide text-slate-500 uppercase">Breakdown</p>
                      <Breakdown result={e.result} />
                    </div>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
