import { useQuery } from "@tanstack/react-query";
import { createColumnHelper } from "@tanstack/react-table";
import { UserPlus } from "lucide-react";
import { type FormEvent, useEffect, useMemo, useState } from "react";

import { ROLE_LABELS, useUser } from "../../app/auth";
import { Badge, type Tone } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader, DescriptionList, PageHeader, StatTile } from "../../components/ui/Card";
import { DataTable } from "../../components/ui/DataTable";
import { Field, FilterBar, Input, SearchInput, Select, Textarea } from "../../components/ui/Form";
import { Modal } from "../../components/ui/Modal";
import { Alert, Spinner } from "../../components/ui/States";
import {
  adminAdjustCredits,
  adminSetPlan,
  getOrganization,
  getSubscription,
  inviteUser,
  listAudit,
  listUsers,
  updateOrganization,
  updateUser,
} from "../../demo/service";
import type { AuditEntry, Organization, Role, User } from "../../demo/types";
import { formatDateTime, formatMoney, humanize } from "../../lib/format";
import { useAppMutation } from "../../lib/mutation";

const ORG_ROLES: Role[] = ["org_owner", "org_admin", "engineer", "estimator", "viewer"];
const STATUS_TONES: Record<string, Tone> = { active: "success", invited: "info", disabled: "neutral" };
const ROLE_HELP: Record<string, string> = {
  org_owner: "Everything, including billing and approvals",
  org_admin: "Users, masters, settings; no engineering approval",
  engineer: "Review drawing data and approve plans, feasibility and estimates",
  estimator: "Create RFQs, estimates and quotations",
  viewer: "Read-only",
};

// ── Users ───────────────────────────────────────────────────────────────────
function InviteModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [form, setForm] = useState({ full_name: "", email: "", role: "estimator" as Role });
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => {
    if (open) {
      setForm({ full_name: "", email: "", role: "estimator" });
      setErrors({});
    }
  }, [open]);
  const mutation = useAppMutation(inviteUser, { success: (u) => `Invitation recorded for ${u.email} (demo: no email is sent)`, onSuccess: onClose });
  function submit(e: FormEvent) {
    e.preventDefault();
    const next: Record<string, string> = {};
    if (form.full_name.trim().length < 2) next.full_name = "Enter the person's name";
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email)) next.email = "Enter a valid email";
    setErrors(next);
    if (!Object.keys(next).length) mutation.mutate(form);
  }
  return (
    <Modal open={open} onClose={onClose} title="Invite user" footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="invite-form" loading={mutation.isPending}>Send invitation</Button></>}>
      <form id="invite-form" onSubmit={submit} className="space-y-4" noValidate>
        <Field label="Full name" required error={errors.full_name}><Input value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></Field>
        <Field label="Email" required error={errors.email}><Input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
        <Field label="Role" hint={ROLE_HELP[form.role]}>
          <Select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as Role })} options={ORG_ROLES.map((r) => ({ value: r, label: ROLE_LABELS[r] }))} />
        </Field>
      </form>
    </Modal>
  );
}

const uCol = createColumnHelper<User>();

export function UsersPage() {
  const me = useUser();
  const users = useQuery({ queryKey: ["users"], queryFn: listUsers });
  const [inviteOpen, setInviteOpen] = useState(false);
  const update = useAppMutation(({ id, patch }: { id: string; patch: Parameters<typeof updateUser>[1] }) => updateUser(id, patch), { success: "User updated" });

  const columns = useMemo(() => [
    uCol.accessor("full_name", { header: "Name", cell: (c) => <div><p className="font-medium text-slate-900">{c.getValue()}{c.row.original.id === me.id && <span className="ml-1 text-xs text-slate-500">(you)</span>}</p><p className="text-xs text-slate-500">{c.row.original.email}</p></div> }),
    uCol.accessor("role", { header: "Role", cell: (c) => {
      const u = c.row.original;
      if (u.id === me.id) return ROLE_LABELS[u.role];
      return <Select aria-label={`Role for ${u.full_name}`} className="w-36 py-1" value={u.role} onChange={(e) => update.mutate({ id: u.id, patch: { role: e.target.value as Role } })} options={ORG_ROLES.map((r) => ({ value: r, label: ROLE_LABELS[r] }))} />;
    } }),
    uCol.accessor("status", { header: "Status", cell: (c) => <Badge tone={STATUS_TONES[c.getValue()]}>{humanize(c.getValue())}</Badge> }),
    uCol.accessor("last_login_at", { header: "Last sign-in", cell: (c) => formatDateTime(c.getValue()) }),
    uCol.display({ id: "actions", header: () => <span className="sr-only">Actions</span>, cell: (c) => {
      const u = c.row.original;
      if (u.id === me.id || u.status === "invited") return null;
      return u.status === "active"
        ? <Button size="sm" variant="ghost" onClick={() => update.mutate({ id: u.id, patch: { status: "disabled" } })}>Disable</Button>
        : <Button size="sm" variant="ghost" onClick={() => update.mutate({ id: u.id, patch: { status: "active" } })}>Enable</Button>;
    } }),
  ], [me.id, update]);

  return (
    <>
      <PageHeader title="Users & roles" description="Who can access this workspace and what they can do." actions={<Button icon={<UserPlus className="h-4 w-4" />} onClick={() => setInviteOpen(true)}>Invite user</Button>} />
      <Card>{users.isPending ? <Spinner /> : <DataTable data={users.data ?? []} columns={columns} caption="Users" />}</Card>
      <Card className="mt-6">
        <CardHeader title="Role permissions" />
        <CardBody><DescriptionList items={ORG_ROLES.map((r) => ({ label: ROLE_LABELS[r], value: ROLE_HELP[r] }))} /></CardBody>
      </Card>
      <InviteModal open={inviteOpen} onClose={() => setInviteOpen(false)} />
    </>
  );
}

// ── Organisation & plan ─────────────────────────────────────────────────────
type OrgForm = Pick<Organization, "name" | "legal_name" | "gstin" | "address" | "city" | "gst_pct" | "quote_terms" | "default_overhead_pct" | "default_margin_pct"> & { quote_validity_days: string };

export function OrganizationPage() {
  const org = useQuery({ queryKey: ["organization"], queryFn: getOrganization });
  const sub = useQuery({ queryKey: ["subscription"], queryFn: getSubscription });
  const [form, setForm] = useState<OrgForm | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => {
    if (org.data) setForm({ ...org.data, quote_validity_days: String(org.data.quote_validity_days) });
  }, [org.data]);
  const save = useAppMutation(updateOrganization, { success: "Organisation settings saved" });

  if (!form || sub.isPending) return <Spinner />;
  const set = (k: keyof OrgForm) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setForm({ ...form, [k]: e.target.value });
  const pct = (v: string) => v.trim() !== "" && Number.isFinite(Number(v)) && Number(v) >= 0 && Number(v) <= 100;

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!form) return;
    const next: Record<string, string> = {};
    if (form.name.trim().length < 2) next.name = "Enter the display name";
    if (form.gstin && !/^[0-9A-Z]{15}$/.test(form.gstin)) next.gstin = "GSTIN has 15 letters/digits";
    for (const k of ["gst_pct", "default_overhead_pct", "default_margin_pct"] as const) if (!pct(form[k])) next[k] = "0–100";
    if (!/^\d+$/.test(form.quote_validity_days) || Number(form.quote_validity_days) < 1) next.quote_validity_days = "Whole number of days";
    setErrors(next);
    if (!Object.keys(next).length) save.mutate({ ...form, quote_validity_days: Number(form.quote_validity_days) });
  }

  const s = sub.data!;
  return (
    <>
      <PageHeader title="Organisation & plan" description="Company details on quotations, cost defaults, subscription and credits." />
      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader title="Organisation settings" />
          <CardBody>
            <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2" noValidate>
              <Field label="Display name" required error={errors.name}><Input value={form.name} onChange={set("name")} /></Field>
              <Field label="Legal name (on quotations)"><Input value={form.legal_name} onChange={set("legal_name")} /></Field>
              <Field label="GSTIN" error={errors.gstin}><Input value={form.gstin} onChange={(e) => setForm({ ...form, gstin: e.target.value.toUpperCase() })} /></Field>
              <Field label="City"><Input value={form.city} onChange={set("city")} /></Field>
              <Field label="Address" className="sm:col-span-2"><Input value={form.address} onChange={set("address")} /></Field>
              <Field label="GST on quotations (%)" error={errors.gst_pct}><Input value={form.gst_pct} onChange={set("gst_pct")} inputMode="decimal" /></Field>
              <Field label="Quotation validity (days)" error={errors.quote_validity_days}><Input value={form.quote_validity_days} onChange={set("quote_validity_days")} inputMode="numeric" /></Field>
              <Field label="Default overhead (%)" hint="Offered on new estimates" error={errors.default_overhead_pct}><Input value={form.default_overhead_pct} onChange={set("default_overhead_pct")} inputMode="decimal" /></Field>
              <Field label="Default margin (%)" hint="Offered on new estimates" error={errors.default_margin_pct}><Input value={form.default_margin_pct} onChange={set("default_margin_pct")} inputMode="decimal" /></Field>
              <Field label="Standard quotation terms" className="sm:col-span-2"><Textarea value={form.quote_terms} onChange={set("quote_terms")} className="min-h-24" /></Field>
              <div className="sm:col-span-2"><Button type="submit" loading={save.isPending}>Save settings</Button></div>
            </form>
          </CardBody>
        </Card>
        <div className="space-y-6">
          <StatTile label="Credit balance" value={s.balance} hint="1 drawing analysis = 10 credits" />
          <Card>
            <CardHeader title="Subscription" />
            <CardBody>
              {s.plan ? (
                <DescriptionList items={[
                  { label: "Plan", value: s.plan.name },
                  { label: "Price", value: `${formatMoney(s.plan.price_per_month)} / month` },
                  { label: "Monthly credits", value: s.plan.monthly_credits },
                  { label: "User seats", value: s.plan.max_users },
                ]} />
              ) : <p className="text-sm text-slate-500">No plan assigned.</p>}
              <p className="mt-4 text-xs text-slate-500">Plan changes and credit purchases are handled by SpecRuby support (demo: platform admin account). Online payment is not connected.</p>
            </CardBody>
          </Card>
        </div>
      </div>
      <Card className="mt-6">
        <CardHeader title="Credit ledger" description="Balance is the sum of all entries; entries are never edited." />
        <div className="relative overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold tracking-wide text-slate-600 uppercase"><tr><th className="px-4 py-2.5">Date</th><th className="px-4 py-2.5">Reason</th><th className="px-4 py-2.5">Note</th><th className="px-4 py-2.5 text-right">Credits</th></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {s.ledger.map((c) => (
                <tr key={c.id}><td className="px-4 py-2.5 whitespace-nowrap text-slate-600">{formatDateTime(c.created_at)}</td><td className="px-4 py-2.5"><Badge>{humanize(c.reason)}</Badge></td><td className="px-4 py-2.5 text-slate-700">{c.note}</td><td className={`px-4 py-2.5 text-right font-medium tabular-nums ${c.delta > 0 ? "text-emerald-700" : "text-slate-900"}`}>{c.delta > 0 ? "+" : ""}{c.delta}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  );
}

// ── Audit log ───────────────────────────────────────────────────────────────
const aCol = createColumnHelper<AuditEntry>();

export function AuditPage() {
  const audit = useQuery({ queryKey: ["audit"], queryFn: listAudit });
  const [q, setQ] = useState("");
  const [entity, setEntity] = useState("");
  const columns = useMemo(() => [
    aCol.accessor("at", { header: "When", cell: (c) => <span className="text-xs">{formatDateTime(c.getValue())}</span> }),
    aCol.accessor("actor", { header: "Who" }),
    aCol.accessor("action", { header: "Action", cell: (c) => <Badge>{humanize(c.getValue())}</Badge> }),
    aCol.accessor("entity_label", { header: "Record", cell: (c) => <div><p className="text-slate-900">{c.getValue()}</p><p className="text-xs text-slate-500">{humanize(c.row.original.entity)}</p></div> }),
    aCol.accessor("detail", { header: "Detail", enableSorting: false, cell: (c) => <span className="text-xs whitespace-normal text-slate-600">{c.getValue()}</span> }),
  ], []);
  const entities = [...new Set((audit.data ?? []).map((a) => a.entity))].sort();
  const rows = (audit.data ?? []).filter((a) => (!entity || a.entity === entity) && (!q || `${a.actor} ${a.entity_label} ${a.detail}`.toLowerCase().includes(q.toLowerCase())));
  return (
    <>
      <PageHeader title="Audit log" description="Append-only record of who changed what, and when." />
      <FilterBar>
        <SearchInput value={q} onChange={setQ} placeholder="Search person, record, detail…" label="Search audit log" />
        <Select aria-label="Filter by record type" className="sm:w-48" value={entity} onChange={(e) => setEntity(e.target.value)} placeholder="All record types" options={entities.map((e) => ({ value: e, label: humanize(e) }))} />
      </FilterBar>
      <Card>{audit.isPending ? <Spinner /> : <DataTable data={rows} columns={columns} pageSize={15} caption="Audit log" emptyTitle="No audit entries" initialSorting={[{ id: "at", desc: true }]} />}</Card>
    </>
  );
}

// ── Platform admin ──────────────────────────────────────────────────────────
export function PlatformAdminPage() {
  const org = useQuery({ queryKey: ["organization"], queryFn: getOrganization });
  const sub = useQuery({ queryKey: ["subscription"], queryFn: getSubscription });
  const users = useQuery({ queryKey: ["users"], queryFn: listUsers });
  const [plan, setPlan] = useState("");
  const [delta, setDelta] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (org.data) setPlan(org.data.plan_code);
  }, [org.data]);
  const setPlanM = useAppMutation(adminSetPlan, { success: "Plan updated" });
  const adjust = useAppMutation(({ d, n }: { d: number; n: string }) => adminAdjustCredits(d, n), { success: "Credits adjusted", onSuccess: () => { setDelta(""); setNote(""); } });

  if (org.isPending || sub.isPending || users.isPending) return <Spinner />;
  const s = sub.data!;

  return (
    <>
      <PageHeader title="Platform admin" description="SpecRuby operator tools: organisations, plans and credits." />
      <Alert tone="info">The demo has one organisation. In production this page lists every tenant.</Alert>
      <Card className="mt-6">
        <CardHeader title={org.data!.name} description={`${org.data!.city} · ${users.data!.filter((u) => u.status === "active").length} active users · ${s.balance} credits`} />
        <CardBody className="grid gap-6 lg:grid-cols-2">
          <div>
            <p className="mb-3 text-sm font-medium text-slate-900">Subscription plan</p>
            <div className="flex gap-2">
              <Select aria-label="Plan" value={plan} onChange={(e) => setPlan(e.target.value)} options={s.plans.map((p) => ({ value: p.code, label: `${p.name} · ${p.monthly_credits} credits · ${p.max_users} users` }))} />
              <Button variant="secondary" disabled={plan === org.data!.plan_code} onClick={() => setPlanM.mutate(plan)} loading={setPlanM.isPending}>Apply</Button>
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
            <p className="mb-3 text-sm font-medium text-slate-900">Adjust credits</p>
            {error && <p role="alert" className="mb-2 text-xs text-red-600">{error}</p>}
            <div className="grid gap-2 sm:grid-cols-[8rem_1fr_auto]">
              <Input aria-label="Credits" value={delta} onChange={(e) => setDelta(e.target.value)} placeholder="+100" inputMode="numeric" />
              <Input aria-label="Reason" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Reason (recorded in ledger)" />
              <Button type="submit" variant="secondary" loading={adjust.isPending}>Adjust</Button>
            </div>
          </form>
        </CardBody>
      </Card>
    </>
  );
}
