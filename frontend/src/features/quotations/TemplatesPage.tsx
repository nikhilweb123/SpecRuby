import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Plus } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Link } from "react-router-dom";

import { useAuth } from "../../app/auth";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, PageHeader } from "../../components/ui/Card";
import { Checkbox, Field, Input, Select, Textarea } from "../../components/ui/Form";
import { ConfirmDialog, Modal } from "../../components/ui/Modal";
import { EmptyState, ErrorState, Spinner } from "../../components/ui/States";
import { ApiError } from "../../lib/api";
import { type QuoteTemplate, type TemplateInput, templateApi } from "../../lib/commercial";
import { useAppMutation } from "../../lib/mutation";
import { useCustomers } from "../../lib/queries";

const BLANK: TemplateInput = {
  name: "",
  customer_id: null,
  is_default: false,
  content: { heading: "QUOTATION", intro: "", terms: "", footer: "", signature_label: "", tax_label: "GST", validity_days: null, accent_color: "#1f3a66", show_rfq_reference: true },
};

function TemplateModal({ template, onClose }: { template: QuoteTemplate | null; onClose: () => void }) {
  const customers = useCustomers();
  const placeholders = useQuery({ queryKey: ["template-placeholders"], queryFn: templateApi.placeholders });
  const [form, setForm] = useState<TemplateInput>(() => (template ? { name: template.name, customer_id: template.customer_id, is_default: template.is_default, content: template.content } : BLANK));
  const [error, setError] = useState<string>();
  const save = useAppMutation((body: TemplateInput) => (template ? templateApi.update(template.id, body) : templateApi.create(body)), { success: "Template saved", onSuccess: onClose });
  const content = (patch: Partial<TemplateInput["content"]>) => setForm({ ...form, content: { ...form.content, ...patch } });

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!form.name.trim()) return setError("Give the template a name");
    setError(undefined);
    save.mutate({ ...form, name: form.name.trim() });
  }
  const serverDetail = save.error instanceof ApiError && Array.isArray(save.error.details) ? (save.error.details as { field: string; message: string }[]).map((d) => `${d.field}: ${d.message}`).join("; ") : null;

  return (
    <Modal open onClose={onClose} size="lg" title={template ? `Edit template (v${template.version})` : "New template"} footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="template-form" loading={save.isPending}>Save template</Button></>}>
      <form id="template-form" onSubmit={submit} className="grid gap-4 sm:grid-cols-2" noValidate>
        <Field label="Name" required error={error}><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
        <Field label="Customer" hint="Blank = usable for every customer">
          <Select value={form.customer_id ?? ""} onChange={(e) => setForm({ ...form, customer_id: e.target.value || null })} placeholder="All customers" options={(customers.data ?? []).map((c) => ({ value: c.id, label: c.is_premium ? `${c.name} (premium)` : c.name }))} />
        </Field>
        <div className="sm:col-span-2"><Checkbox label="Use by default (for this customer, or for the company)" checked={form.is_default} onChange={(e) => setForm({ ...form, is_default: e.target.checked })} /></div>
        <p className="text-xs text-slate-500 sm:col-span-2">Placeholders: {(placeholders.data ?? []).map((p) => `{{${p}}}`).join(" ")}</p>
        <Field label="Heading"><Input value={form.content.heading} onChange={(e) => content({ heading: e.target.value })} /></Field>
        <Field label="Tax label"><Input value={form.content.tax_label} onChange={(e) => content({ tax_label: e.target.value })} /></Field>
        <Field label="Introduction" className="sm:col-span-2"><Textarea value={form.content.intro} onChange={(e) => content({ intro: e.target.value })} /></Field>
        <Field label="Terms" hint="Blank = organisation's standard terms" className="sm:col-span-2"><Textarea value={form.content.terms} onChange={(e) => content({ terms: e.target.value })} /></Field>
        <Field label="Signature line"><Input value={form.content.signature_label} onChange={(e) => content({ signature_label: e.target.value })} /></Field>
        <Field label="Footer"><Input value={form.content.footer} onChange={(e) => content({ footer: e.target.value })} /></Field>
        <Field label="Validity (days)" hint="Blank = organisation setting"><Input inputMode="numeric" value={form.content.validity_days ?? ""} onChange={(e) => content({ validity_days: e.target.value ? Number(e.target.value.replace(/\D/g, "")) || null : null })} /></Field>
        <Field label="Accent colour"><Input type="color" value={form.content.accent_color} onChange={(e) => content({ accent_color: e.target.value })} className="h-9 p-1" /></Field>
        <div className="sm:col-span-2"><Checkbox label="Show the RFQ number as the customer's enquiry reference" checked={form.content.show_rfq_reference} onChange={(e) => content({ show_rfq_reference: e.target.checked })} /></div>
        {serverDetail && <p role="alert" className="text-sm text-red-700 sm:col-span-2">{serverDetail}</p>}
      </form>
    </Modal>
  );
}

export function TemplatesPage() {
  const { can } = useAuth();
  const templates = useQuery({ queryKey: ["quotation-templates"], queryFn: templateApi.list });
  const customers = useCustomers();
  const [editing, setEditing] = useState<QuoteTemplate | "new" | null>(null);
  const [removing, setRemoving] = useState<QuoteTemplate | null>(null);
  const remove = useAppMutation((id: string) => templateApi.remove(id), { success: "Template removed", onSuccess: () => setRemoving(null) });
  const canWrite = can("templates:write");

  return (
    <>
      <PageHeader
        breadcrumb={<Link to="/quotations" className="inline-flex items-center gap-1 hover:text-slate-700"><ArrowLeft className="h-3 w-3" /> Quotations</Link>}
        title="Quotation templates"
        description="A quotation uses the customer's default template, then the company default, then the built-in layout. Each quotation keeps its own copy, so editing a template never changes existing quotations."
        actions={canWrite && <Button icon={<Plus className="h-4 w-4" />} onClick={() => setEditing("new")}>New template</Button>}
      />
      <Card>
        {templates.isPending ? <Spinner /> : templates.error ? <div className="p-4"><ErrorState error={templates.error} /></div> : templates.data.length === 0 ? (
          <EmptyState title="No templates yet" description="Quotations use the built-in layout until you add one." />
        ) : (
          <ul className="divide-y divide-slate-100">
            {templates.data.map((t) => (
              <li key={t.id} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm sm:px-5">
                <div className="min-w-0 flex-1">
                  <p className="font-medium text-slate-900">{t.name} <span className="font-normal text-slate-500">v{t.version}</span></p>
                  <p className="text-xs text-slate-500">{t.customer_id ? (customers.data?.find((c) => c.id === t.customer_id)?.name ?? "A customer") : "All customers"}</p>
                </div>
                {t.is_default && <Badge tone="navy">Default</Badge>}
                {canWrite && <Button size="sm" variant="secondary" onClick={() => setEditing(t)}>Edit</Button>}
                {canWrite && <Button size="sm" variant="ghost" onClick={() => setRemoving(t)}>Remove</Button>}
              </li>
            ))}
          </ul>
        )}
      </Card>
      {editing && <TemplateModal template={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
      <ConfirmDialog open={Boolean(removing)} onClose={() => setRemoving(null)} onConfirm={() => removing && remove.mutate(removing.id)} title="Remove template?" message={`${removing?.name ?? ""} will no longer be offered. Existing quotations keep their copy.`} confirmLabel="Remove" danger loading={remove.isPending} />
    </>
  );
}
