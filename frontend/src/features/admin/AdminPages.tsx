import { useQuery } from "@tanstack/react-query";
import { createColumnHelper } from "@tanstack/react-table";
import { Copy, UserPlus } from "lucide-react";
import { type FormEvent, useEffect, useMemo, useState } from "react";

import { ROLE_LABELS, useAuth, useUser } from "../../app/auth";
import { Badge, type Tone } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader, DescriptionList, PageHeader, StatTile } from "../../components/ui/Card";
import { DataTable } from "../../components/ui/DataTable";
import { Field, FilterBar, Input, SearchInput, Select, Textarea } from "../../components/ui/Form";
import { Modal } from "../../components/ui/Modal";
import { Alert, EmptyState, ErrorState, Spinner } from "../../components/ui/States";
import { useToast } from "../../components/ui/Toast";
import { ApiError } from "../../lib/api";
import { type AdminOrg, type AuditEntry, type Invitation, type Member, type OrgRole, adminApi, orgApi } from "../../lib/backend";
import { formatDate, formatDateTime, formatMoney, humanize } from "../../lib/format";
import { useAppMutation } from "../../lib/mutation";
import { BenchmarkAdmin } from "../benchmarks/BenchmarkPages";
import { PlanChangeCard, PlanRequests, PlatformStats, RenewalControls } from "./Billing";

const ORG_ROLES: OrgRole[] = ["org_owner", "org_admin", "engineer", "estimator", "viewer"];
const STATUS_TONES: Record<string, Tone> = { active: "success", invited: "info", disabled: "neutral" };
const ROLE_HELP: Record<OrgRole, string> = {
  org_owner: "Everything, including billing and engineering approvals",
  org_admin: "Users, masters, settings; no engineering approval",
  engineer: "Review drawing data and approve plans, feasibility and estimates",
  estimator: "Create RFQs, estimates and quotations",
  viewer: "Read-only",
};

function fieldErrors(e: unknown): Record<string, string> {
  if (!(e instanceof ApiError) || e.code !== "VALIDATION_ERROR" || !Array.isArray(e.details)) return {};
  return Object.fromEntries((e.details as { field: string; message: string }[]).map((d) => [d.field, d.message.replace(/^Value error, /, "")]));
}

// ── Users ───────────────────────────────────────────────────────────────────
function InviteModal({ open, onClose, canInviteOwner }: { open: boolean; onClose: () => void; canInviteOwner: boolean }) {
  const [form, setForm] = useState({ full_name: "", email: "", role: "estimator" as OrgRole });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [created, setCreated] = useState<Invitation | null>(null);
  const toast = useToast();
  useEffect(() => {
    if (open) {
      setForm({ full_name: "", email: "", role: "estimator" });
      setErrors({});
      setCreated(null);
    }
  }, [open]);
  const mutation = useAppMutation(orgApi.invite, { success: (i) => `Invitation created for ${i.email}`, onSuccess: setCreated });

  function submit(e: FormEvent) {
    e.preventDefault();
    const next: Record<string, string> = {};
    if (form.full_name.trim().length < 2) next.full_name = "Enter the person's name";
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email)) next.email = "Enter a valid email";
    setErrors(next);
    if (!Object.keys(next).length) mutation.mutate({ ...form, email: form.email.trim(), full_name: form.full_name.trim() }, { onError: (err) => setErrors(fieldErrors(err)) });
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={created ? "Invitation created" : "Invite user"}
      footer={created ? <Button onClick={onClose}>Done</Button> : <><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="invite-form" loading={mutation.isPending}>Create invitation</Button></>}
    >
      {created ? (
        <div className="space-y-3 text-sm">
          <p className="text-slate-600">
            Email delivery isn't configured yet. The invitation for <span className="font-medium text-slate-900">{created.email}</span> expires on{" "}
            {formatDate(created.expires_at)} and works once.{created.invite_url ? " Send them the link below." : ""}
          </p>
          {created.invite_url ? (
            <div className="flex gap-2">
              <Input readOnly value={created.invite_url} aria-label="Invitation link" onFocus={(e) => e.target.select()} />
              <Button variant="secondary" icon={<Copy className="h-4 w-4" />} onClick={() => void navigator.clipboard.writeText(created.invite_url!).then(() => toast("Link copied"))}>Copy</Button>
            </div>
          ) : (
            <Alert tone="warning" title="This invitation can't be delivered">Email delivery isn't set up on this server, so no message was sent. Contact SpecRuby support.</Alert>
          )}
        </div>
      ) : (
        <form id="invite-form" onSubmit={submit} className="space-y-4" noValidate>
          <Field label="Full name" required error={errors.full_name}><Input value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></Field>
          <Field label="Email" required error={errors.email}><Input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
          <Field label="Role" hint={ROLE_HELP[form.role]}>
            <Select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as OrgRole })} options={ORG_ROLES.filter((r) => canInviteOwner || r !== "org_owner").map((r) => ({ value: r, label: ROLE_LABELS[r] }))} />
          </Field>
        </form>
      )}
    </Modal>
  );
}

const uCol = createColumnHelper<Member>();

export function UsersPage() {
  const me = useUser();
  const members = useQuery({ queryKey: ["members"], queryFn: orgApi.members });
  const invitations = useQuery({ queryKey: ["invitations"], queryFn: orgApi.invitations });
  const [inviteOpen, setInviteOpen] = useState(false);
  const update = useAppMutation(({ id, patch }: { id: string; patch: Parameters<typeof orgApi.updateMember>[1] }) => orgApi.updateMember(id, patch), { success: "User updated" });
  const revoke = useAppMutation(orgApi.revokeInvitation, { success: "Invitation revoked" });
  const isOwner = me.role === "org_owner";

  const columns = useMemo(() => [
    uCol.accessor("full_name", { header: "Name", cell: (c) => <div><p className="font-medium text-slate-900">{c.getValue()}{c.row.original.user_id === me.id && <span className="ml-1 text-xs text-slate-500">(you)</span>}</p><p className="text-xs text-slate-500">{c.row.original.email}</p></div> }),
    uCol.accessor("role", { header: "Role", cell: (c) => {
      const u = c.row.original;
      const locked = u.user_id === me.id || (u.role === "org_owner" && !isOwner);
      if (locked) return ROLE_LABELS[u.role];
      return <Select aria-label={`Role for ${u.full_name}`} className="w-36 py-1" value={u.role} onChange={(e) => update.mutate({ id: u.user_id, patch: { role: e.target.value as OrgRole } })} options={ORG_ROLES.filter((r) => isOwner || r !== "org_owner").map((r) => ({ value: r, label: ROLE_LABELS[r] }))} />;
    } }),
    uCol.accessor("status", { header: "Status", cell: (c) => <Badge tone={STATUS_TONES[c.getValue()]}>{humanize(c.getValue())}</Badge> }),
    uCol.accessor("last_login_at", { header: "Last sign-in", cell: (c) => formatDateTime(c.getValue()) }),
    uCol.display({ id: "actions", header: () => <span className="sr-only">Actions</span>, cell: (c) => {
      const u = c.row.original;
      if (u.user_id === me.id || (u.role === "org_owner" && !isOwner)) return null;
      return u.status === "active"
        ? <Button size="sm" variant="ghost" onClick={() => update.mutate({ id: u.user_id, patch: { status: "disabled" } })}>Disable</Button>
        : <Button size="sm" variant="ghost" onClick={() => update.mutate({ id: u.user_id, patch: { status: "active" } })}>Enable</Button>;
    } }),
  ], [me.id, isOwner, update]);

  return (
    <>
      <PageHeader title="Users & roles" description="Who can access this organisation and what they can do." actions={<Button icon={<UserPlus className="h-4 w-4" />} onClick={() => setInviteOpen(true)}>Invite user</Button>} />
      <Card>{members.isPending ? <Spinner /> : members.error ? <div className="p-4"><ErrorState error={members.error} /></div> : <DataTable data={members.data} columns={columns} caption="Users" />}</Card>
      <Card className="mt-6">
        <CardHeader title="Pending invitations" description="Invitations count towards your plan's user seats until accepted, revoked or expired." />
        {invitations.data?.length ? (
          <ul className="divide-y divide-slate-100">
            {invitations.data.map((i) => (
              <li key={i.id} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm sm:px-5">
                <div className="min-w-0 flex-1">
                  <p className="font-medium text-slate-900">{i.full_name} <span className="font-normal text-slate-500">· {i.email}</span></p>
                  <p className="text-xs text-slate-500">{ROLE_LABELS[i.role]} · expires {formatDate(i.expires_at)}</p>
                </div>
                <Button size="sm" variant="ghost" onClick={() => revoke.mutate(i.id)}>Revoke</Button>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState title={invitations.isPending ? "Loading…" : "No pending invitations"} />
        )}
      </Card>
      <Card className="mt-6">
        <CardHeader title="Role permissions" />
        <CardBody><DescriptionList items={ORG_ROLES.map((r) => ({ label: ROLE_LABELS[r], value: ROLE_HELP[r] }))} /></CardBody>
      </Card>
      <InviteModal open={inviteOpen} onClose={() => setInviteOpen(false)} canInviteOwner={isOwner} />
    </>
  );
}

// ── Organisation & plan ─────────────────────────────────────────────────────
type OrgForm = { name: string; legal_name: string; gstin: string; address: string; city: string; gst_pct: string; quote_validity_days: string; quote_terms: string; default_overhead_pct: string; default_margin_pct: string; default_rejection_pct: string; default_wastage_pct: string };

export function OrganizationPage() {
  const { organization, reload, can } = useAuth();
  const sub = useQuery({ queryKey: ["subscription"], queryFn: orgApi.subscription });
  const [form, setForm] = useState<OrgForm | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => {
    if (!organization) return;
    const st = organization.settings;
    setForm({ name: organization.name, legal_name: organization.legal_name, gstin: organization.gstin, address: organization.address, city: organization.city,
      gst_pct: st.gst_pct ?? "", quote_validity_days: st.quote_validity_days ? String(st.quote_validity_days) : "", quote_terms: st.quote_terms,
      default_overhead_pct: st.default_overhead_pct ?? "", default_margin_pct: st.default_margin_pct ?? "", default_rejection_pct: st.default_rejection_pct ?? "", default_wastage_pct: st.default_wastage_pct ?? "" });
  }, [organization]);
  const save = useAppMutation(orgApi.update, { success: "Organisation settings saved", onSuccess: () => void reload() });

  if (!form || !organization) return <Spinner />;
  const set = (k: keyof OrgForm) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setForm({ ...form, [k]: e.target.value });
  const pct = (v: string) => v.trim() === "" || (Number.isFinite(Number(v)) && Number(v) >= 0 && Number(v) <= 100);
  const blank = (v: string) => (v.trim() === "" ? null : v.trim());

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!form) return;
    const next: Record<string, string> = {};
    if (form.name.trim().length < 2) next.name = "Enter the display name";
    if (form.gstin && !/^[0-9A-Z]{15}$/.test(form.gstin)) next.gstin = "GSTIN has 15 letters/digits";
    for (const k of ["gst_pct", "default_overhead_pct", "default_margin_pct", "default_rejection_pct", "default_wastage_pct"] as const) if (!pct(form[k])) next[k] = "0–100";
    if (form.quote_validity_days && (!/^\d+$/.test(form.quote_validity_days) || Number(form.quote_validity_days) < 1)) next.quote_validity_days = "Whole number of days";
    setErrors(next);
    if (Object.keys(next).length) return;
    save.mutate(
      { name: form.name.trim(), legal_name: form.legal_name.trim(), gstin: form.gstin, address: form.address.trim(), city: form.city.trim(),
        settings: { gst_pct: blank(form.gst_pct), quote_validity_days: form.quote_validity_days ? Number(form.quote_validity_days) : null, quote_terms: form.quote_terms,
          default_overhead_pct: blank(form.default_overhead_pct), default_margin_pct: blank(form.default_margin_pct), default_rejection_pct: blank(form.default_rejection_pct), default_wastage_pct: blank(form.default_wastage_pct) } },
      { onError: (err) => setErrors(Object.fromEntries(Object.entries(fieldErrors(err)).map(([k, v]) => [k.replace("settings.", ""), v]))) },
    );
  }

  return (
    <>
      <PageHeader title="Organisation & plan" description="Company details on quotations, cost defaults, subscription and credits." />
      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader title="Organisation settings" />
          <CardBody>
            <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2" noValidate>
              <Field label="Display name" required error={errors.name}><Input value={form.name} onChange={set("name")} /></Field>
              <Field label="Legal name (on quotations)" error={errors.legal_name}><Input value={form.legal_name} onChange={set("legal_name")} /></Field>
              <Field label="GSTIN" error={errors.gstin}><Input value={form.gstin} onChange={(e) => setForm({ ...form, gstin: e.target.value.toUpperCase() })} /></Field>
              <Field label="City"><Input value={form.city} onChange={set("city")} /></Field>
              <Field label="Address" className="sm:col-span-2"><Input value={form.address} onChange={set("address")} /></Field>
              <Field label="GST on quotations (%)" error={errors.gst_pct}><Input value={form.gst_pct} onChange={set("gst_pct")} inputMode="decimal" /></Field>
              <Field label="Quotation validity (days)" error={errors.quote_validity_days}><Input value={form.quote_validity_days} onChange={set("quote_validity_days")} inputMode="numeric" /></Field>
              <Field label="Default overhead (%)" hint="Offered on new estimates; blank = enter per estimate" error={errors.default_overhead_pct}><Input value={form.default_overhead_pct} onChange={set("default_overhead_pct")} inputMode="decimal" /></Field>
              <Field label="Default profit (%)" hint="Offered on new estimates; blank = enter per estimate" error={errors.default_margin_pct}><Input value={form.default_margin_pct} onChange={set("default_margin_pct")} inputMode="decimal" /></Field>
              <Field label="Default rejection allowance (%)" hint="Offered on new estimates" error={errors.default_rejection_pct}><Input value={form.default_rejection_pct} onChange={set("default_rejection_pct")} inputMode="decimal" /></Field>
              <Field label="Default material wastage (%)" hint="Cutting/handling loss on stock" error={errors.default_wastage_pct}><Input value={form.default_wastage_pct} onChange={set("default_wastage_pct")} inputMode="decimal" /></Field>
              <Field label="Standard quotation terms" className="sm:col-span-2"><Textarea value={form.quote_terms} onChange={set("quote_terms")} className="min-h-24" /></Field>
              <div className="sm:col-span-2"><Button type="submit" loading={save.isPending}>Save settings</Button></div>
            </form>
          </CardBody>
        </Card>
        <div className="space-y-6">
          {sub.data && <StatTile label="Credit balance" value={sub.data.balance} hint="Drawing analysis consumes credits" />}
          <Card>
            <CardHeader title="Subscription" />
            <CardBody>
              {sub.isPending ? <Spinner /> : sub.error ? <ErrorState error={sub.error} /> : (
                <DescriptionList items={[
                  { label: "Plan", value: `${sub.data.plan.name} (${humanize(sub.data.effective_status)})` },
                  { label: "Price", value: `${formatMoney(sub.data.plan.price_per_month)} / month` },
                  { label: "Monthly credits", value: sub.data.plan.monthly_credits },
                  { label: "User seats", value: `${sub.data.seats_used} of ${sub.data.plan.max_users} used` },
                  { label: "RFQs per month", value: sub.data.plan.max_rfqs_per_month },
                  { label: "Period ends", value: formatDate(sub.data.period_end) },
                ]} />
              )}
              {sub.data && ["expired", "cancelled"].includes(sub.data.effective_status) && (
                <div className="mt-3"><Alert tone="warning" title={`Subscription ${sub.data.effective_status}`}>New RFQs, drawing analyses and invitations are blocked. Existing work stays available.</Alert></div>
              )}
              <p className="mt-4 text-xs text-slate-500">Credit purchases are handled by SpecRuby support.</p>
            </CardBody>
          </Card>
          {sub.data && <PlanChangeCard subscription={sub.data} />}
          {can("org:manage") && organization.referral_code && (
            <Card>
              <CardHeader title="Refer a manufacturer" />
              <CardBody>
                <p className="text-sm text-slate-600">When a company registers with your code, you receive bonus credits.</p>
                <p className="mt-2 font-mono text-lg font-semibold tracking-wider text-navy-800">{organization.referral_code}</p>
                {sub.data && <p className="mt-2 text-xs text-slate-500">{sub.data.referrals.referred_organizations} referred · {sub.data.referrals.credits_earned} credits earned</p>}
              </CardBody>
            </Card>
          )}
        </div>
      </div>
      {sub.data && (
        <Card className="mt-6">
          <CardHeader title="Credit ledger" description="Balance is the sum of all entries; entries are never edited." />
          <div className="relative overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-left text-xs font-semibold tracking-wide text-slate-600 uppercase"><tr><th className="px-4 py-2.5">Date</th><th className="px-4 py-2.5">Reason</th><th className="px-4 py-2.5">Note</th><th className="px-4 py-2.5 text-right">Credits</th></tr></thead>
              <tbody className="divide-y divide-slate-100">
                {sub.data.ledger.map((c) => (
                  <tr key={c.id}><td className="px-4 py-2.5 whitespace-nowrap text-slate-600">{formatDateTime(c.created_at)}</td><td className="px-4 py-2.5"><Badge>{humanize(c.reason)}</Badge></td><td className="px-4 py-2.5 text-slate-700">{c.note}</td><td className={`px-4 py-2.5 text-right font-medium tabular-nums ${c.delta > 0 ? "text-emerald-700" : "text-slate-900"}`}>{c.delta > 0 ? "+" : ""}{c.delta}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </>
  );
}

// ── Audit log ───────────────────────────────────────────────────────────────
const aCol = createColumnHelper<AuditEntry>();

export function AuditPage() {
  const audit = useQuery({ queryKey: ["audit", "page"], queryFn: () => orgApi.audit() });
  const [q, setQ] = useState("");
  const [entity, setEntity] = useState("");
  const columns = useMemo(() => [
    aCol.accessor("created_at", { header: "When", cell: (c) => <span className="text-xs">{formatDateTime(c.getValue())}</span> }),
    aCol.accessor("actor_name", { header: "Who" }),
    aCol.accessor("action", { header: "Action", cell: (c) => <Badge>{humanize(c.getValue())}</Badge> }),
    aCol.accessor("entity_label", { header: "Record", cell: (c) => <div><p className="text-slate-900">{c.getValue()}</p><p className="text-xs text-slate-500">{humanize(c.row.original.entity_type)}</p></div> }),
    aCol.accessor("detail", { header: "Detail", enableSorting: false, cell: (c) => <span className="text-xs whitespace-normal text-slate-600">{c.getValue()}</span> }),
  ], []);
  const entities = [...new Set((audit.data ?? []).map((a) => a.entity_type))].sort();
  const rows = (audit.data ?? []).filter((a) => (!entity || a.entity_type === entity) && (!q || `${a.actor_name} ${a.entity_label} ${a.detail}`.toLowerCase().includes(q.toLowerCase())));
  return (
    <>
      <PageHeader title="Audit log" description="Append-only, server-side record of who changed what, and when (latest 200 entries)." />
      <FilterBar>
        <SearchInput value={q} onChange={setQ} placeholder="Search person, record, detail…" label="Search audit log" />
        <Select aria-label="Filter by record type" className="sm:w-48" value={entity} onChange={(e) => setEntity(e.target.value)} placeholder="All record types" options={entities.map((e) => ({ value: e, label: humanize(e) }))} />
      </FilterBar>
      <Card>{audit.isPending ? <Spinner /> : audit.error ? <div className="p-4"><ErrorState error={audit.error} /></div> : <DataTable data={rows} columns={columns} pageSize={15} caption="Audit log" emptyTitle="No audit entries" initialSorting={[{ id: "created_at", desc: true }]} />}</Card>
    </>
  );
}

// ── Platform admin ──────────────────────────────────────────────────────────
function OrgAdminRow({ org, plans }: { org: AdminOrg; plans: string[] }) {
  const [plan, setPlan] = useState(org.plan_code);
  const [delta, setDelta] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const setPlanM = useAppMutation((code: string) => adminApi.setPlan(org.id, code), { success: `Plan updated for ${org.name}` });
  const adjust = useAppMutation(({ d, n }: { d: number; n: string }) => adminApi.adjustCredits(org.id, d, n), { success: "Credits adjusted", onSuccess: () => { setDelta(""); setNote(""); } });
  return (
    <Card>
      <CardHeader title={org.name} description={`${org.city || "—"} · ${org.active_users} active user${org.active_users === 1 ? "" : "s"} · ${org.balance} credits · ${humanize(org.status)}`} />
      <CardBody className="grid gap-6 lg:grid-cols-2">
        <div>
          <p className="mb-2 text-sm font-medium text-slate-900">Subscription plan</p>
          <div className="flex gap-2">
            <Select aria-label={`Plan for ${org.name}`} value={plan} onChange={(e) => setPlan(e.target.value)} options={plans.map((p) => ({ value: p, label: humanize(p) }))} />
            <Button variant="secondary" disabled={plan === org.plan_code} onClick={() => setPlanM.mutate(plan)} loading={setPlanM.isPending}>Apply</Button>
          </div>
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const d = Number(delta);
            if (!Number.isInteger(d) || d === 0) return setError("Whole, non-zero number (negative to deduct)");
            if (note.trim().length < 3) return setError("Give a reason for the adjustment");
            setError(null);
            adjust.mutate({ d, n: note.trim() });
          }}
          noValidate
        >
          <p className="mb-2 text-sm font-medium text-slate-900">Adjust credits</p>
          {error && <p role="alert" className="mb-2 text-xs text-red-600">{error}</p>}
          <div className="grid gap-2 sm:grid-cols-[8rem_1fr_auto]">
            <Input aria-label={`Credits for ${org.name}`} value={delta} onChange={(e) => setDelta(e.target.value)} placeholder="+100" inputMode="numeric" />
            <Input aria-label={`Reason for ${org.name}`} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Reason (recorded in ledger)" />
            <Button type="submit" variant="secondary" loading={adjust.isPending}>Adjust</Button>
          </div>
        </form>
        <RenewalControls org={org} />
      </CardBody>
    </Card>
  );
}

export function PlatformAdminPage() {
  const orgs = useQuery({ queryKey: ["admin-orgs"], queryFn: adminApi.organizations });
  const [q, setQ] = useState("");
  if (orgs.isPending) return <Spinner />;
  if (orgs.error) return <ErrorState error={orgs.error} />;
  const rows = orgs.data.filter((o) => !q || o.name.toLowerCase().includes(q.toLowerCase()));
  return (
    <>
      <PageHeader title="Platform admin" description="SpecRuby operator tools: organisations, plans and credits. Every change is written to that organisation's audit log." />
      <div className="mb-6 space-y-4">
        <PlatformStats />
        <PlanRequests />
        <BenchmarkAdmin />
      </div>
      <FilterBar><SearchInput value={q} onChange={setQ} placeholder="Search organisations…" label="Search organisations" /></FilterBar>
      <div className="space-y-4">
        {rows.length ? rows.map((o) => <OrgAdminRow key={o.id} org={o} plans={["starter", "growth", "enterprise"]} />) : <EmptyState title="No organisations match" />}
      </div>
    </>
  );
}
