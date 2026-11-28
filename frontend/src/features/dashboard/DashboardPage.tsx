import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, ClipboardCheck, FileText, Plus } from "lucide-react";
import { Link } from "react-router-dom";

import { useAuth, useUser } from "../../app/auth";
import { HorizontalBarChart } from "../../components/charts/HorizontalBarChart";
import { EnumBadge, RFQ_STATUS_TONES } from "../../components/ui/Badge";
import { ButtonLink } from "../../components/ui/Button";
import { Card, CardBody, CardHeader, PageHeader, StatTile } from "../../components/ui/Card";
import { EmptyState, ErrorState, Spinner } from "../../components/ui/States";
import { getDashboard, listCustomers } from "../../demo/service";
import { RFQ_STATUSES } from "../../demo/types";
import { formatDate, formatDateTime, humanize } from "../../lib/format";

export function DashboardPage() {
  const user = useUser();
  const { can } = useAuth();
  const dashboard = useQuery({ queryKey: ["dashboard"], queryFn: getDashboard });
  const customers = useQuery({ queryKey: ["customers"], queryFn: listCustomers });

  if (dashboard.isPending) return <Spinner />;
  if (dashboard.error) return <ErrorState error={dashboard.error} onRetry={() => void dashboard.refetch()} />;
  const d = dashboard.data;
  const customerName = (id: string) => customers.data?.find((c) => c.id === id)?.name ?? "—";
  const statusData = RFQ_STATUSES.filter((s) => d.byStatus[s]).map((s) => ({ label: humanize(s), value: d.byStatus[s] ?? 0 }));
  const today = new Date().toISOString().slice(0, 10);

  return (
    <>
      <PageHeader
        title={`Good ${new Date().getHours() < 12 ? "morning" : new Date().getHours() < 17 ? "afternoon" : "evening"}, ${user.full_name.split(" ")[0]}`}
        description="Here is where your RFQ desk stands today."
        actions={can("rfq:write") && <ButtonLink to="/rfqs?new=1" icon={<Plus className="h-4 w-4" />}>New RFQ</ButtonLink>}
      />

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4 lg:gap-4">
        <StatTile label="Open RFQs" value={d.openRfqs} icon={<FileText className="h-4 w-4" />} hint="Not won, lost or cancelled" />
        <StatTile label="Awaiting review" value={d.pendingReview} icon={<ClipboardCheck className="h-4 w-4" />} hint="Extracted values to confirm" />
        <StatTile label="Pending approvals" value={d.pendingApprovals} icon={<AlertTriangle className="h-4 w-4" />} hint="Plans, feasibility, estimates" />
        <StatTile
          label="Win rate"
          value={d.winRate === null ? "—" : `${d.winRate}%`}
          icon={<CheckCircle2 className="h-4 w-4" />}
          hint={d.decidedQuotes ? `${d.decidedQuotes} decided quotation${d.decidedQuotes === 1 ? "" : "s"}` : "No decided quotations yet"}
        />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-5">
        <Card className="lg:col-span-3">
          <CardHeader title="RFQs by status" description="All RFQs in this workspace" />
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
          {d.dueSoon.length ? (
            <ul className="divide-y divide-slate-100">
              {d.dueSoon.map((r) => (
                <li key={r.id}>
                  <Link to={`/rfqs/${r.id}`} className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-slate-50 sm:px-5">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-slate-900">
                        {r.rfq_number} · {r.part_name}
                      </p>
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

      <Card className="mt-6">
        <CardHeader
          title="Recent activity"
          description={d.openFindings ? `${d.openFindings} open drawing finding${d.openFindings === 1 ? "" : "s"} need customer clarification` : undefined}
          actions={can("audit:view") && <Link to="/admin/audit" className="text-xs font-medium text-navy-700 hover:underline">View audit log</Link>}
        />
        {d.recentActivity.length ? (
          <ul className="divide-y divide-slate-100">
            {d.recentActivity.map((a) => (
              <li key={a.id} className="flex flex-col gap-0.5 px-4 py-2.5 text-sm sm:flex-row sm:items-center sm:gap-4 sm:px-5">
                <span className="w-40 shrink-0 text-xs text-slate-500">{formatDateTime(a.at)}</span>
                <span className="text-slate-700">
                  <span className="font-medium text-slate-900">{a.actor}</span> · {a.entity_label} · {a.detail}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState title="No activity yet" />
        )}
      </Card>
    </>
  );
}
