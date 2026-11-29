import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, ClipboardCheck, FileText, Plus } from "lucide-react";
import { Link } from "react-router-dom";

import { useAuth, useUser } from "../../app/auth";
import { HorizontalBarChart } from "../../components/charts/HorizontalBarChart";
import { EnumBadge, RFQ_STATUS_TONES } from "../../components/ui/Badge";
import { ButtonLink } from "../../components/ui/Button";
import { Card, CardBody, CardHeader, PageHeader, StatTile } from "../../components/ui/Card";
import { EmptyState, ErrorState, Spinner } from "../../components/ui/States";
import { getDemoStats } from "../../demo/service";
import { RFQ_STATUSES } from "../../demo/types";
import { orgApi, rfqApi } from "../../lib/backend";
import { formatDate, formatDateTime, humanize } from "../../lib/format";
import { useCustomers } from "../../lib/queries";

export function DashboardPage() {
  const user = useUser();
  const { can } = useAuth();
  const dashboard = useQuery({ queryKey: ["dashboard"], queryFn: rfqApi.dashboard });
  const stats = useQuery({ queryKey: ["demo-stats"], queryFn: getDemoStats });
  const audit = useQuery({ queryKey: ["audit"], queryFn: () => orgApi.audit(), enabled: can("audit:view") });
  const customers = useCustomers();

  if (dashboard.isPending || stats.isPending) return <Spinner />;
  if (dashboard.error) return <ErrorState error={dashboard.error} onRetry={() => void dashboard.refetch()} />;
  const d = dashboard.data;
  const s = stats.data!;
  const customerName = (id: string) => customers.data?.find((c) => c.id === id)?.name ?? "—";
  const statusData = RFQ_STATUSES.filter((st) => d.by_status[st]).map((st) => ({ label: humanize(st), value: d.by_status[st] ?? 0 }));
  const today = new Date().toISOString().slice(0, 10);
  const hour = new Date().getHours();

  return (
    <>
      <PageHeader
        title={`Good ${hour < 12 ? "morning" : hour < 17 ? "afternoon" : "evening"}, ${user.full_name.split(" ")[0]}`}
        description="Here is where your RFQ desk stands today."
        actions={can("rfq:write") && <ButtonLink to="/rfqs?new=1" icon={<Plus className="h-4 w-4" />}>New RFQ</ButtonLink>}
      />

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4 lg:gap-4">
        <StatTile label="Open RFQs" value={d.open_rfqs} icon={<FileText className="h-4 w-4" />} hint="Not won, lost or cancelled" />
        <StatTile label="Awaiting review" value={d.pending_review} icon={<ClipboardCheck className="h-4 w-4" />} hint="Extracted values to confirm" />
        <StatTile label="Pending approvals" value={d.pending_approvals} icon={<AlertTriangle className="h-4 w-4" />} hint="Drafts and VA/VE proposals awaiting an engineer" />
        <StatTile
          label="Win rate"
          value={s.winRate === null ? "—" : `${s.winRate}%`}
          icon={<CheckCircle2 className="h-4 w-4" />}
          hint={s.decidedQuotes ? `${s.decidedQuotes} decided quotation${s.decidedQuotes === 1 ? "" : "s"}` : "No decided quotations yet"}
        />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-5">
        <Card className="lg:col-span-3">
          <CardHeader title="RFQs by status" description="All RFQs in this organisation" />
          <CardBody>
            {statusData.length ? (
              <HorizontalBarChart data={statusData} valueLabel="RFQs" />
            ) : (
              <EmptyState title="No RFQs yet" description="Create your first RFQ to see your pipeline here." />
            )}
          </CardBody>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader title="Due soon" description="Open RFQs by customer due date" />
          {d.due_soon.length ? (
            <ul className="divide-y divide-slate-100">
              {d.due_soon.map((r) => (
                <li key={r.id}>
                  <Link to={`/rfqs/${r.id}`} className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-slate-50 sm:px-5">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-slate-900">{r.rfq_number} · {r.part_name}</p>
                      <p className="truncate text-xs text-slate-500">{customerName(r.customer_id)}</p>
                    </div>
                    <div className="shrink-0 text-right">
                      <p className={`text-xs font-medium ${r.due_date < today ? "text-red-700" : "text-slate-700"}`}>
                        {r.due_date < today ? "Overdue · " : ""}
                        {formatDate(r.due_date)}
                      </p>
                      <EnumBadge value={r.status} tones={RFQ_STATUS_TONES} />
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState title="Nothing due" description="No open RFQs." />
          )}
        </Card>
      </div>

      {can("audit:view") && (
        <Card className="mt-6">
          <CardHeader
            title="Recent activity"
            description={d.open_findings ? `${d.open_findings} open drawing finding${d.open_findings === 1 ? "" : "s"} need customer clarification` : undefined}
            actions={<Link to="/admin/audit" className="text-xs font-medium text-navy-700 hover:underline">View audit log</Link>}
          />
          {audit.data?.length ? (
            <ul className="divide-y divide-slate-100">
              {audit.data.slice(0, 8).map((a) => (
                <li key={a.id} className="flex flex-col gap-0.5 px-4 py-2.5 text-sm sm:flex-row sm:items-center sm:gap-4 sm:px-5">
                  <span className="w-40 shrink-0 text-xs text-slate-500">{formatDateTime(a.created_at)}</span>
                  <span className="text-slate-700">
                    <span className="font-medium text-slate-900">{a.actor_name}</span> · {a.entity_label} · {a.detail}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState title={audit.isPending ? "Loading…" : "No activity yet"} />
          )}
        </Card>
      )}
    </>
  );
}
