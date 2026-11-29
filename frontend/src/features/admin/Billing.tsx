/** Subscription changes (owner) and renewals, requests and analytics (platform operators). */
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useAuth } from "../../app/auth";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader, StatTile } from "../../components/ui/Card";
import { Field, Input, Select } from "../../components/ui/Form";
import { Alert, ErrorState, Spinner } from "../../components/ui/States";
import { type AdminOrg, type Subscription, orgApi } from "../../lib/backend";
import { billingApi } from "../../lib/commercial";
import { formatDate, formatMoney, humanize } from "../../lib/format";
import { useAppMutation } from "../../lib/mutation";

export function PlanChangeCard({ subscription }: { subscription: Subscription }) {
  const { can } = useAuth();
  const plans = useQuery({ queryKey: ["plans"], queryFn: orgApi.plans, enabled: can("billing:manage") });
  const [plan, setPlan] = useState("");
  const [note, setNote] = useState("");
  const request = useAppMutation(() => billingApi.requestPlan(plan, note.trim()), { success: "Plan change requested", onSuccess: () => { setPlan(""); setNote(""); } });
  const cancel = useAppMutation(billingApi.cancelRequest, { success: "Request withdrawn" });
  const pending = subscription.pending_request;

  return (
    <Card>
      <CardHeader title="Change plan" />
      <CardBody className="space-y-3 text-sm">
        {!can("billing:manage") ? <p className="text-slate-600">Only the organisation owner can request a plan change.</p> : pending ? (
          <>
            <p>Waiting for SpecRuby to apply: <span className="font-medium">{humanize(pending.from_plan)} → {humanize(pending.to_plan)}</span> (requested {formatDate(pending.created_at)}).</p>
            <Button size="sm" variant="secondary" onClick={() => cancel.mutate(pending.id)} loading={cancel.isPending}>Withdraw request</Button>
          </>
        ) : (
          <>
            <Field label="New plan">
              <Select value={plan} onChange={(e) => setPlan(e.target.value)} placeholder="Choose a plan" options={(plans.data ?? []).filter((p) => p.code !== subscription.plan.code).map((p) => ({ value: p.code, label: `${p.name} · ${formatMoney(p.price_per_month)}/month · ${p.max_users} users · ${p.monthly_credits} credits` }))} />
            </Field>
            <Field label="Note to SpecRuby"><Input value={note} onChange={(e) => setNote(e.target.value)} /></Field>
            <Button size="sm" onClick={() => request.mutate(undefined)} disabled={!plan} loading={request.isPending}>Request change</Button>
          </>
        )}
        <p className="text-xs text-slate-500">Upgrades and downgrades are applied by SpecRuby after payment is arranged. Online payment is not connected yet.</p>
      </CardBody>
    </Card>
  );
}

export function PlanRequests() {
  const requests = useQuery({ queryKey: ["admin-plan-requests"], queryFn: billingApi.adminRequests });
  const decide = useAppMutation(({ id, approve }: { id: string; approve: boolean }) => billingApi.adminDecide(id, approve, ""), { success: (r) => `Request ${r.status}` });
  if (requests.error) return <ErrorState error={requests.error} />;
  if (!requests.data?.length) return null;
  return (
    <Card>
      <CardHeader title="Plan change requests" />
      <ul className="divide-y divide-slate-100">
        {requests.data.map((r) => (
          <li key={r.id} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm sm:px-5">
            <p className="min-w-0 flex-1"><span className="font-medium">{r.organization_name}</span>: {humanize(r.from_plan)} → {humanize(r.to_plan)}{r.note && <span className="text-slate-500"> · {r.note}</span>}</p>
            <Button size="sm" onClick={() => decide.mutate({ id: r.id, approve: true })}>Approve change</Button>
            <Button size="sm" variant="ghost" onClick={() => decide.mutate({ id: r.id, approve: false })}>Decline</Button>
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function RenewalControls({ org }: { org: AdminOrg }) {
  const [reference, setReference] = useState("");
  const [error, setError] = useState<string>();
  const renew = useAppMutation(() => billingApi.adminRenew(org.id, org.period_end, reference.trim()), { success: `Renewed ${org.name}`, onSuccess: () => setReference("") });
  const status = useAppMutation((next: string) => billingApi.adminStatus(org.id, next, reference.trim()), { success: "Subscription status changed", onSuccess: () => setReference("") });
  const guard = (run: () => void) => {
    if (reference.trim().length < 3) return setError("Enter a payment reference or reason");
    setError(undefined);
    run();
  };
  return (
    <div className="space-y-2 lg:col-span-2">
      <p className="text-sm text-slate-700">Subscription: <span className="font-medium">{humanize(org.effective_status)}</span> · period ends {formatDate(org.period_end)}</p>
      <div className="flex flex-wrap items-end gap-2">
        <Field label={`Payment reference or reason for ${org.name}`} error={error} className="min-w-64 flex-1"><Input value={reference} onChange={(e) => setReference(e.target.value)} /></Field>
        <Button variant="secondary" onClick={() => guard(() => renew.mutate(undefined))} loading={renew.isPending}>Renew period</Button>
        {org.subscription_status !== "past_due" && <Button variant="ghost" onClick={() => guard(() => status.mutate("past_due"))}>Mark past due</Button>}
        {org.subscription_status !== "cancelled" ? <Button variant="ghost" onClick={() => guard(() => status.mutate("cancelled"))}>Cancel subscription</Button> : <Button variant="ghost" onClick={() => guard(() => status.mutate("active"))}>Reactivate</Button>}
      </div>
    </div>
  );
}

export function PlatformStats() {
  const stats = useQuery({ queryKey: ["admin-analytics"], queryFn: billingApi.adminAnalytics });
  if (stats.isPending) return <Spinner />;
  if (stats.error) return <ErrorState error={stats.error} />;
  const d = stats.data;
  const list = (r: Record<string, number>) => Object.entries(r).map(([k, v]) => `${humanize(k)} ${v}`).join(" · ") || "None";
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile label="RFQs, last 30 days" value={d.rfqs_last_30_days} />
        <StatTile label="Quotations issued, 30 days" value={d.quotations_sent_last_30_days} />
        <StatTile label="Credits used, 30 days" value={d.credits_used_last_30_days} />
        <StatTile label="Failed analyses, 30 days" value={d.analysis_jobs_last_30_days.failed ?? 0} />
      </div>
      <Alert tone="info">Organisations: {list(d.organizations_by_status)}. Plans: {list(d.subscriptions_by_plan)}. Subscriptions: {list(d.subscriptions_by_status)}.</Alert>
    </div>
  );
}
