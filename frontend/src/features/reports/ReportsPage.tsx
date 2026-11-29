import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { useState } from "react";

import { Button } from "../../components/ui/Button";
import { Card, PageHeader, StatTile } from "../../components/ui/Card";
import { Field, FilterBar, Input, Select } from "../../components/ui/Form";
import { Tabs } from "../../components/ui/Tabs";
import { EmptyState, ErrorState, Spinner } from "../../components/ui/States";
import { useToast } from "../../components/ui/Toast";
import { type ReportName, reportApi } from "../../lib/commercial";
import { formatDate, formatMoney, humanize } from "../../lib/format";

type Kind = "money" | "pct" | "date" | "days" | "text";
interface ReportDef {
  label: string;
  help: string;
  tiles: [string, string, Kind?][];
  columns: [string, string, Kind?][];
}

const OUTCOME_COLUMNS: ReportDef["columns"] = [["quoted", "Quotations"], ["won", "Won"], ["lost", "Lost"], ["open", "Open"], ["expired", "Expired"], ["win_rate_pct", "Win rate", "pct"], ["quoted_value", "Quoted value", "money"], ["won_value", "Won value", "money"]];

const REPORTS: Record<ReportName, ReportDef> = {
  "win-loss": {
    label: "Win / loss",
    help: "Each quotation counts once, using its latest issued revision. Win rate = won ÷ (won + lost). Values include tax; with price breaks, the accepted option (or the smallest quantity) is used.",
    tiles: [["quoted", "Quotations"], ["win_rate_pct", "Win rate", "pct"], ["quoted_value", "Quoted value", "money"], ["won_value", "Won value", "money"]],
    columns: [["customer", "Customer"], ...OUTCOME_COLUMNS],
  },
  "quoted-value": {
    label: "Quoted value",
    help: "By the month (UTC) the latest revision of each quotation was issued. Values include tax.",
    tiles: [["quoted", "Quotations"], ["quoted_value", "Quoted value", "money"], ["won_value", "Won value", "money"], ["open", "Still open"]],
    columns: [["month", "Month"], ...OUTCOME_COLUMNS],
  },
  turnaround: {
    label: "Turnaround",
    help: "Days from RFQ creation to the first quotation issued for it. On time = issued on or before the RFQ due date.",
    tiles: [["count", "RFQs quoted"], ["median", "Median days", "days"], ["average", "Average days", "days"], ["on_time_pct", "On time", "pct"]],
    columns: [["rfq_number", "RFQ"], ["customer", "Customer"], ["part_number", "Part"], ["created_at", "Created", "date"], ["first_sent_at", "First issued", "date"], ["days", "Days", "days"], ["on_time", "On time"]],
  },
  "part-history": {
    label: "Part price history",
    help: "Every issued price for a part number, one row per quantity.",
    tiles: [["entries", "Price entries"]],
    columns: [["sent_at", "Issued", "date"], ["quote_number", "Quotation"], ["revision", "Rev"], ["status", "Status"], ["customer", "Customer"], ["part_revision", "Part rev"], ["quantity", "Quantity"], ["unit_price", "Unit price", "money"], ["total", "Total", "money"], ["accepted", "Accepted"]],
  },
};

function show(value: unknown, kind?: Kind): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (kind === "money") return formatMoney(String(value));
  if (kind === "pct") return `${value}%`;
  if (kind === "date") return formatDate(String(value));
  return String(value);
}

export function ReportsPage() {
  const toast = useToast();
  const [name, setName] = useState<ReportName>("win-loss");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [part, setPart] = useState("");
  const isHistory = name === "part-history";
  const parts = useQuery({ queryKey: ["report-parts"], queryFn: reportApi.partNumbers, enabled: isHistory });
  const params: Record<string, string> = isHistory ? { part_number: part } : { from, to };
  const ready = !isHistory || Boolean(part);
  const report = useQuery({ queryKey: ["report", name, from, to, part], queryFn: () => reportApi.get(name, params), enabled: ready });
  const def = REPORTS[name];

  return (
    <>
      <PageHeader title="Reports" description={def.help} actions={ready && Boolean(report.data?.rows.length) && <Button variant="secondary" icon={<Download className="h-4 w-4" />} onClick={() => void reportApi.download(name, params).catch((e: Error) => toast(e.message, "error"))}>Export CSV</Button>} />
      <Tabs tabs={(Object.keys(REPORTS) as ReportName[]).map((id) => ({ id, label: REPORTS[id].label }))} active={name} onChange={(id) => setName(id as ReportName)} />
      <div className="mt-4">
        <FilterBar>
          {isHistory ? (
            <Field label="Part number" className="sm:w-72"><Select value={part} onChange={(e) => setPart(e.target.value)} placeholder="Choose a quoted part" options={(parts.data ?? []).map((p) => ({ value: p, label: p }))} /></Field>
          ) : (
            <>
              <Field label="From"><Input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></Field>
              <Field label="To"><Input type="date" value={to} onChange={(e) => setTo(e.target.value)} /></Field>
            </>
          )}
        </FilterBar>
        {!ready ? <Card><EmptyState title="Choose a part number" description="Only parts with an issued quotation are listed." /></Card> : report.isPending ? <Spinner /> : report.error ? <ErrorState error={report.error} /> : (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              {def.tiles.map(([key, label, kind]) => <StatTile key={key} label={label} value={show(report.data.summary[key], kind)} />)}
            </div>
            <Card>
              {report.data.rows.length === 0 ? <EmptyState title="Nothing to report" description="No issued quotations in this period." /> : (
                <div className="relative overflow-x-auto">
                  <table className="min-w-full divide-y divide-slate-200 text-sm">
                    <caption className="sr-only">{def.label}</caption>
                    <thead className="bg-slate-50 text-left text-xs font-semibold text-slate-600 uppercase"><tr>{def.columns.map(([key, label]) => <th key={key} className="px-4 py-2 whitespace-nowrap">{label}</th>)}</tr></thead>
                    <tbody className="divide-y divide-slate-100">
                      {report.data.rows.map((row, i) => (
                        <tr key={i}>{def.columns.map(([key, , kind]) => <td key={key} className="px-4 py-2 whitespace-nowrap tabular-nums">{key === "status" ? humanize(String(row[key])) : show(row[key], kind)}</td>)}</tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          </div>
        )}
      </div>
    </>
  );
}
