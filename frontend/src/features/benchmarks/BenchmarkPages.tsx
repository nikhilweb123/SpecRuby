import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Badge, type Tone } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader, PageHeader } from "../../components/ui/Card";
import { Checkbox, Field, FilterBar, Input, SearchInput, Select } from "../../components/ui/Form";
import { Alert, EmptyState, ErrorState, Spinner } from "../../components/ui/States";
import { ApiError } from "../../lib/api";
import { type BenchmarkDataset, benchmarkApi } from "../../lib/commercial";
import { formatDate, formatMoney, humanize } from "../../lib/format";
import { useAppMutation } from "../../lib/mutation";

const ROUTES = [{ value: "oem", label: "OEM" }, { value: "series", label: "Series production" }, { value: "prototype", label: "Prototype" }];
const POSITION: Record<string, { tone: Tone; label: string }> = {
  below: { tone: "info", label: "Below range" },
  within: { tone: "success", label: "Within range" },
  above: { tone: "warning", label: "Above range" },
  no_benchmark: { tone: "neutral", label: "No benchmark" },
};

function DemoWarning({ dataset }: { dataset: BenchmarkDataset }) {
  return dataset.is_demo ? <Alert tone="warning" title="Demo data">These ranges are made up for demonstration. Don't use them for pricing decisions.</Alert> : null;
}

/** Compare a saved estimate's rates with a published dataset (shown in the Costing tab). */
export function EstimateBenchmark({ estimates }: { estimates: { id: string; version: number }[] }) {
  const datasets = useQuery({ queryKey: ["benchmark-datasets"], queryFn: benchmarkApi.datasets });
  const [estimateId, setEstimateId] = useState("");
  const [datasetId, setDatasetId] = useState("");
  const [city, setCity] = useState("");
  const [route, setRoute] = useState("series");
  const dataset = datasets.data?.find((d) => d.id === datasetId) ?? datasets.data?.[0];
  const cities = useQuery({ queryKey: ["benchmark-cities", dataset?.id], queryFn: () => benchmarkApi.cities(dataset!.id), enabled: Boolean(dataset) });
  const chosen = estimates.find((e) => e.id === estimateId) ?? estimates[0];
  const comparison = useQuery({
    queryKey: ["benchmark-compare", chosen?.id, dataset?.id, city, route],
    queryFn: () => benchmarkApi.compare(chosen!.id, { city, route, dataset_id: dataset!.id }),
    enabled: Boolean(chosen && dataset && city),
  });
  if (!estimates.length || datasets.isPending) return null;

  return (
    <Card>
      <CardHeader title="Benchmark comparison" description="Rates used by a saved estimate against city-wise ranges. Only exact matches of machine type, material grade or process name are compared." />
      <CardBody className="space-y-4">
        {datasets.error ? <ErrorState error={datasets.error} /> : !dataset ? <p className="text-sm text-slate-500">No benchmark data has been published yet.</p> : (
          <>
            <DemoWarning dataset={dataset} />
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <Field label="Estimate version"><Select value={chosen?.id ?? ""} onChange={(e) => setEstimateId(e.target.value)} options={estimates.map((e) => ({ value: e.id, label: `v${e.version}` }))} /></Field>
              <Field label="Benchmark dataset"><Select value={dataset.id} onChange={(e) => { setDatasetId(e.target.value); setCity(""); }} options={(datasets.data ?? []).map((d) => ({ value: d.id, label: d.name }))} /></Field>
              <Field label="City"><Select value={city} onChange={(e) => setCity(e.target.value)} placeholder="Choose a city" options={(cities.data ?? []).map((c) => ({ value: c, label: c }))} /></Field>
              <Field label="Route (machine rates)"><Select value={route} onChange={(e) => setRoute(e.target.value)} options={ROUTES} /></Field>
            </div>
            <p className="text-xs text-slate-500">Source: {dataset.source} · collected {formatDate(dataset.collected_on)}</p>
            {comparison.error ? <ErrorState error={comparison.error} /> : comparison.data && (
              <div className="relative overflow-x-auto">
                <table className="min-w-full text-sm">
                  <caption className="sr-only">Estimate rates against benchmark</caption>
                  <thead className="text-left text-xs text-slate-500 uppercase"><tr><th className="py-1 pr-3">Item</th><th className="px-2 py-1 text-right">Estimate</th><th className="px-2 py-1 text-right">Low / typical / high</th><th className="px-2 py-1 text-right">vs typical</th><th className="px-2 py-1">Position</th></tr></thead>
                  <tbody className="divide-y divide-slate-100">
                    {comparison.data.lines.map((l, i) => (
                      <tr key={i}>
                        <td className="py-1.5 pr-3">{l.label}<span className="block text-xs text-slate-500">{l.item ?? "No master record to match"} · {humanize(l.unit)}</span></td>
                        <td className="px-2 text-right whitespace-nowrap tabular-nums">{formatMoney(l.value)}</td>
                        <td className="px-2 text-right whitespace-nowrap tabular-nums">{l.typical === null ? "—" : `${formatMoney(l.low)} / ${formatMoney(l.typical)} / ${formatMoney(l.high)}`}</td>
                        <td className="px-2 text-right tabular-nums">{l.difference_pct === null ? "—" : `${Number(l.difference_pct) > 0 ? "+" : ""}${l.difference_pct}%`}</td>
                        <td className="px-2"><Badge tone={POSITION[l.position]!.tone}>{POSITION[l.position]!.label}</Badge></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </CardBody>
    </Card>
  );
}

export function BenchmarksPage() {
  const datasets = useQuery({ queryKey: ["benchmark-datasets"], queryFn: benchmarkApi.datasets });
  const [datasetId, setDatasetId] = useState("");
  const [city, setCity] = useState("");
  const [category, setCategory] = useState("");
  const [q, setQ] = useState("");
  const dataset = datasets.data?.find((d) => d.id === datasetId) ?? datasets.data?.[0];
  const cities = useQuery({ queryKey: ["benchmark-cities", dataset?.id], queryFn: () => benchmarkApi.cities(dataset!.id), enabled: Boolean(dataset) });
  const rates = useQuery({ queryKey: ["benchmark-rates", dataset?.id, city, category, q], queryFn: () => benchmarkApi.rates(dataset!.id, { city, category, q }), enabled: Boolean(dataset) });

  return (
    <>
      <PageHeader title="Benchmarks" description="City-wise ranges for machine-hour rates, raw materials and secondary operations." />
      {datasets.isPending ? <Spinner /> : datasets.error ? <ErrorState error={datasets.error} /> : !dataset ? <Card><EmptyState title="No benchmark data published yet" description="SpecRuby operators publish benchmark datasets." /></Card> : (
        <div className="space-y-4">
          <DemoWarning dataset={dataset} />
          <FilterBar>
            <Select aria-label="Dataset" className="sm:w-64" value={dataset.id} onChange={(e) => { setDatasetId(e.target.value); setCity(""); }} options={datasets.data.map((d) => ({ value: d.id, label: d.name }))} />
            <Select aria-label="City" className="sm:w-40" value={city} onChange={(e) => setCity(e.target.value)} placeholder="All cities" options={(cities.data ?? []).map((c) => ({ value: c, label: c }))} />
            <Select aria-label="Category" className="sm:w-44" value={category} onChange={(e) => setCategory(e.target.value)} placeholder="All categories" options={[{ value: "machine", label: "Machine rates" }, { value: "material", label: "Materials" }, { value: "process", label: "Secondary processes" }]} />
            <SearchInput value={q} onChange={setQ} placeholder="Search item…" label="Search benchmark items" />
          </FilterBar>
          <p className="text-xs text-slate-500">Source: {dataset.source} · collected {formatDate(dataset.collected_on)} · {dataset.row_count} rows (up to 1,000 shown)</p>
          <Card>
            {rates.isPending ? <Spinner /> : rates.error ? <div className="p-4"><ErrorState error={rates.error} /></div> : rates.data.length === 0 ? <EmptyState title="No rows match" /> : (
              <div className="relative overflow-x-auto">
                <table className="min-w-full divide-y divide-slate-200 text-sm">
                  <caption className="sr-only">Benchmark rates</caption>
                  <thead className="bg-slate-50 text-left text-xs font-semibold text-slate-600 uppercase"><tr><th className="px-4 py-2">Item</th><th className="px-4 py-2">City</th><th className="px-4 py-2">Route</th><th className="px-4 py-2">Unit</th><th className="px-4 py-2 text-right">Low</th><th className="px-4 py-2 text-right">Typical</th><th className="px-4 py-2 text-right">High</th></tr></thead>
                  <tbody className="divide-y divide-slate-100">
                    {rates.data.map((r, i) => (
                      <tr key={i}>
                        <td className="px-4 py-2">{r.item}<span className="block text-xs text-slate-500">{humanize(r.category)}</span></td>
                        <td className="px-4 py-2">{r.city}</td>
                        <td className="px-4 py-2">{ROUTES.find((x) => x.value === r.route)?.label ?? "—"}</td>
                        <td className="px-4 py-2 whitespace-nowrap">{humanize(r.unit)}</td>
                        {[r.low, r.typical, r.high].map((v, n) => <td key={n} className="px-4 py-2 text-right whitespace-nowrap tabular-nums">{formatMoney(v)}</td>)}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      )}
    </>
  );
}

/** Platform operators: create, load (CSV), publish and retire datasets. */
export function BenchmarkAdmin() {
  const datasets = useQuery({ queryKey: ["admin-benchmarks"], queryFn: benchmarkApi.adminList });
  const [form, setForm] = useState({ name: "", source: "", collected_on: "", is_demo: false });
  const [invalid, setInvalid] = useState(false);
  const create = useAppMutation(() => benchmarkApi.adminCreate(form), { success: "Dataset created", onSuccess: () => setForm({ name: "", source: "", collected_on: "", is_demo: false }) });
  const load = useAppMutation(({ id, file }: { id: string; file: File }) => benchmarkApi.adminImport(id, file), { success: (d) => `${d.row_count} rows loaded` });
  const publish = useAppMutation(benchmarkApi.adminPublish, { success: "Dataset published" });
  const retire = useAppMutation(benchmarkApi.adminRetire, { success: "Dataset retired" });
  const remove = useAppMutation(benchmarkApi.adminDelete, { success: "Draft deleted" });
  const problems = load.error instanceof ApiError ? (load.error.details as { problems?: string[] } | null)?.problems : undefined;

  return (
    <Card>
      <CardHeader title="Benchmark datasets" description="CSV columns: category, city, item, route, unit, low, typical, high. Published datasets can't be edited; publish a new one to correct data." />
      <CardBody className="space-y-4">
        <form
          className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 lg:items-end"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            const bad = !form.name.trim() || form.source.trim().length < 3 || !form.collected_on;
            setInvalid(bad);
            if (!bad) create.mutate(undefined);
          }}
        >
          <Field label="Dataset name"><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
          <Field label="Data source"><Input value={form.source} onChange={(e) => setForm({ ...form, source: e.target.value })} /></Field>
          <Field label="Collected on"><Input type="date" value={form.collected_on} onChange={(e) => setForm({ ...form, collected_on: e.target.value })} /></Field>
          <div className="space-y-2"><Checkbox label="Demo (not real data)" checked={form.is_demo} onChange={(e) => setForm({ ...form, is_demo: e.target.checked })} /><Button type="submit" variant="secondary" loading={create.isPending}>Create dataset</Button></div>
        </form>
        {invalid && <p role="alert" className="text-sm text-red-700">Name, source and collection date are required.</p>}
        {load.error ? <><ErrorState error={load.error} />{problems && <p className="text-sm text-red-700">{problems.slice(0, 10).join("; ")}</p>}</> : null}
        {datasets.isPending ? <Spinner /> : datasets.error ? <ErrorState error={datasets.error} /> : (
          <ul className="divide-y divide-slate-100">
            {datasets.data.map((d) => (
              <li key={d.id} className="flex flex-wrap items-center gap-3 py-2.5 text-sm">
                <div className="min-w-0 flex-1"><p className="font-medium text-slate-900">{d.name}</p><p className="text-xs text-slate-500">{d.source} · {d.row_count} rows{d.is_demo ? " · demo" : ""}</p></div>
                <Badge tone={d.status === "published" ? "success" : d.status === "draft" ? "warning" : "neutral"}>{humanize(d.status)}</Badge>
                {d.status === "draft" && (
                  <>
                    <label className="text-xs text-slate-600">Load CSV<input type="file" accept=".csv" aria-label={`Load CSV into ${d.name}`} className="ml-2 max-w-48 text-xs" onChange={(e) => { const file = e.target.files?.[0]; if (file) load.mutate({ id: d.id, file }); e.target.value = ""; }} /></label>
                    {d.row_count > 0 && <Button size="sm" onClick={() => publish.mutate(d.id)}>Publish</Button>}
                    <Button size="sm" variant="ghost" onClick={() => remove.mutate(d.id)}>Delete draft</Button>
                  </>
                )}
                {d.status === "published" && <Button size="sm" variant="ghost" onClick={() => retire.mutate(d.id)}>Retire</Button>}
              </li>
            ))}
          </ul>
        )}
      </CardBody>
    </Card>
  );
}
