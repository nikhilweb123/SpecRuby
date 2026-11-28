import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Pencil } from "lucide-react";
import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { useAuth } from "../../app/auth";
import { EnumBadge, RFQ_STATUS_TONES } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader, DescriptionList, PageHeader } from "../../components/ui/Card";
import { Select } from "../../components/ui/Form";
import { Tabs } from "../../components/ui/Tabs";
import { EmptyState, ErrorState, Spinner } from "../../components/ui/States";
import { STATUS_TRANSITIONS } from "../../demo/rules";
import { changeRfqStatus, getAnalysis, getLookups, getRfq, listDocuments, listEstimates } from "../../demo/service";
import type { Rfq, RfqStatus } from "../../demo/types";
import { formatDate, formatDateTime, humanize } from "../../lib/format";
import { useAppMutation } from "../../lib/mutation";
import { QuotationTab } from "../quotations/QuotationTab";
import { AnalysisTab } from "./AnalysisTab";
import { CostingTab } from "./CostingTab";
import { DocumentsTab } from "./DocumentsTab";
import { FeasibilityTab } from "./FeasibilityTab";
import { PlanningTab } from "./PlanningTab";
import { PART_FAMILIES, RfqFormModal } from "./RfqForms";

function StatusControl({ rfq }: { rfq: Rfq }) {
  const [target, setTarget] = useState<RfqStatus | "">("");
  const mutation = useAppMutation((to: RfqStatus) => changeRfqStatus(rfq.id, to), {
    success: (r) => `Status changed to ${humanize(r.status)}`,
    onSuccess: () => setTarget(""),
  });
  const options = STATUS_TRANSITIONS[rfq.status];
  if (options.length === 0) return null;
  return (
    <div className="flex items-center gap-2">
      <Select
        aria-label="Change status"
        className="w-44"
        value={target}
        onChange={(e) => setTarget(e.target.value as RfqStatus)}
        placeholder="Move to…"
        options={options.map((s) => ({ value: s, label: humanize(s) }))}
      />
      <Button variant="secondary" disabled={!target} loading={mutation.isPending} onClick={() => target && mutation.mutate(target)}>
        Update
      </Button>
    </div>
  );
}

function OverviewTab({ rfq, customerName, assignee }: { rfq: Rfq; customerName: string; assignee: string }) {
  const docs = useQuery({ queryKey: ["documents", rfq.id], queryFn: () => listDocuments(rfq.id) });
  const analysis = useQuery({ queryKey: ["analysis", rfq.id], queryFn: () => getAnalysis(rfq.id) });
  const estimates = useQuery({ queryKey: ["estimates", rfq.id], queryFn: () => listEstimates(rfq.id) });
  const pending = analysis.data?.characteristics.filter((c) => c.review_status === "pending").length ?? 0;
  const openFindings = analysis.data?.findings.filter((f) => f.status === "open").length ?? 0;
  const approved = estimates.data?.find((e) => e.status === "approved");

  const steps = [
    { label: "Drawings uploaded", done: (docs.data?.length ?? 0) > 0, tab: "documents" },
    { label: "Extracted data reviewed", done: (analysis.data?.characteristics.length ?? 0) > 0 && pending === 0, tab: "analysis" },
    { label: "Drawing gaps closed", done: (analysis.data?.findings.length ?? 0) === 0 || openFindings === 0, tab: "analysis" },
    { label: "Estimate approved", done: Boolean(approved), tab: "costing" },
    { label: "Quotation sent", done: ["quoted", "won", "lost"].includes(rfq.status), tab: "quotation" },
  ];

  return (
    <div className="grid gap-6 lg:grid-cols-3">
      <Card className="lg:col-span-2">
        <CardHeader title="RFQ details" />
        <CardBody>
          <DescriptionList
            items={[
              { label: "Customer", value: customerName },
              { label: "Part number", value: `${rfq.part_number} · Rev ${rfq.part_revision}` },
              { label: "Part family", value: PART_FAMILIES.find((f) => f.value === rfq.part_family)?.label ?? rfq.part_family },
              { label: "Quantities", value: rfq.quantities.map((q) => q.toLocaleString("en-IN")).join(" / ") },
              { label: "Due date", value: formatDate(rfq.due_date) },
              { label: "Assigned to", value: assignee },
              { label: "Created", value: formatDateTime(rfq.created_at) },
              { label: "Last updated", value: formatDateTime(rfq.updated_at) },
            ]}
          />
          {rfq.notes && (
            <div className="mt-4 border-t border-slate-100 pt-4">
              <p className="text-xs font-medium text-slate-500">Notes</p>
              <p className="mt-1 text-sm whitespace-pre-line text-slate-700">{rfq.notes}</p>
            </div>
          )}
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Progress" />
        <ol className="divide-y divide-slate-100">
          {steps.map((s) => (
            <li key={s.label}>
              <Link to={`?tab=${s.tab}`} className="flex items-center gap-3 px-4 py-3 text-sm hover:bg-slate-50 sm:px-5">
                <span className={`grid h-5 w-5 shrink-0 place-items-center rounded-full text-[11px] font-bold ${s.done ? "bg-emerald-600 text-white" : "border border-slate-300 text-slate-400"}`} aria-hidden>
                  {s.done ? "✓" : ""}
                </span>
                <span className={s.done ? "text-slate-900" : "text-slate-500"}>{s.label}</span>
                <span className="sr-only">{s.done ? "(done)" : "(to do)"}</span>
              </Link>
            </li>
          ))}
        </ol>
      </Card>
    </div>
  );
}

const TABS = [
  { id: "overview", label: "Overview" },
  { id: "documents", label: "Documents" },
  { id: "analysis", label: "Drawing analysis" },
  { id: "planning", label: "Process & quality" },
  { id: "feasibility", label: "Feasibility" },
  { id: "costing", label: "Costing" },
  { id: "quotation", label: "Quotation" },
];

export function RfqDetailPage() {
  const { id = "" } = useParams();
  const { can } = useAuth();
  const [params, setParams] = useSearchParams();
  const [editOpen, setEditOpen] = useState(false);
  const rfq = useQuery({ queryKey: ["rfq", id], queryFn: () => getRfq(id) });
  const lookups = useQuery({ queryKey: ["lookups"], queryFn: getLookups });
  const tab = TABS.some((t) => t.id === params.get("tab")) ? (params.get("tab") as string) : "overview";

  if (rfq.isPending) return <Spinner />;
  if (rfq.error) {
    return (
      <EmptyState
        title="RFQ not found"
        description="It may have been removed, or the link is wrong."
        action={<Link to="/rfqs" className="text-sm font-medium text-navy-700 hover:underline">Back to RFQs</Link>}
      />
    );
  }
  const r = rfq.data;
  const customerName = lookups.data?.customers.find((c) => c.id === r.customer_id)?.name ?? "—";
  const assignee = lookups.data?.users.find((u) => u.id === r.assigned_to)?.full_name ?? "Unassigned";

  return (
    <>
      <PageHeader
        breadcrumb={
          <Link to="/rfqs" className="inline-flex items-center gap-1 hover:text-slate-700">
            <ArrowLeft className="h-3 w-3" /> RFQs
          </Link>
        }
        title={`${r.rfq_number} · ${r.part_name}`}
        description={
          <span className="inline-flex flex-wrap items-center gap-2">
            {customerName} <EnumBadge value={r.status} tones={RFQ_STATUS_TONES} />
          </span>
        }
        actions={
          can("rfq:write") && (
            <>
              <StatusControl rfq={r} />
              <Button variant="secondary" icon={<Pencil className="h-4 w-4" />} onClick={() => setEditOpen(true)}>
                Edit
              </Button>
            </>
          )
        }
      />
      <Tabs tabs={TABS} active={tab} onChange={(t) => setParams({ tab: t }, { replace: true })} />
      <div className="mt-6">
        {lookups.error && <ErrorState error={lookups.error} />}
        {tab === "overview" && <OverviewTab rfq={r} customerName={customerName} assignee={assignee} />}
        {tab === "documents" && <DocumentsTab rfq={r} />}
        {tab === "analysis" && <AnalysisTab rfq={r} />}
        {tab === "planning" && <PlanningTab rfq={r} />}
        {tab === "feasibility" && <FeasibilityTab rfq={r} />}
        {tab === "costing" && <CostingTab rfq={r} />}
        {tab === "quotation" && <QuotationTab rfq={r} />}
      </div>
      <RfqFormModal open={editOpen} onClose={() => setEditOpen(false)} rfq={r} />
    </>
  );
}
