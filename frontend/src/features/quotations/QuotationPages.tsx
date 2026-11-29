import { useQuery } from "@tanstack/react-query";
import { createColumnHelper } from "@tanstack/react-table";
import { ArrowLeft, Copy, Download, LayoutTemplate, Send } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { useAuth } from "../../app/auth";
import { EnumBadge, QUOTE_STATUS_TONES } from "../../components/ui/Badge";
import { Button, ButtonLink } from "../../components/ui/Button";
import { Card, CardBody, CardHeader, PageHeader } from "../../components/ui/Card";
import { DataTable } from "../../components/ui/DataTable";
import { Field, FilterBar, Input, SearchInput, Select } from "../../components/ui/Form";
import { ConfirmDialog, Modal } from "../../components/ui/Modal";
import { Alert, EmptyState, ErrorState, Spinner } from "../../components/ui/States";
import { useToast } from "../../components/ui/Toast";
import { estimateApi, orgApi } from "../../lib/backend";
import { type Quotation, type QuotationInput, quotationApi } from "../../lib/commercial";
import { formatDate, formatDateTime, formatMoney, humanize } from "../../lib/format";
import { useAppMutation } from "../../lib/mutation";
import { PriceTable } from "./PriceTable";
import { QuotationForm } from "./QuotationForm";

const col = createColumnHelper<Quotation>();
const STATUSES = ["draft", "sent", "accepted", "rejected", "expired", "superseded"];

export function QuotationListPage() {
  const navigate = useNavigate();
  const quotes = useQuery({ queryKey: ["quotations"], queryFn: () => quotationApi.list() });
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");

  const rows = useMemo(() => {
    const needle = q.toLowerCase();
    return (quotes.data ?? [])
      .filter((x) => !status || x.status === status)
      .filter((x) => !needle || [x.quote_number, x.customer_name, x.rfq_number].some((v) => v.toLowerCase().includes(needle)));
  }, [quotes.data, q, status]);

  const columns = useMemo(
    () => [
      col.accessor("quote_number", { header: "Quotation", cell: (c) => <Link to={`/quotations/${c.row.original.id}`} className="font-medium text-navy-800">{c.getValue()} R{c.row.original.revision}</Link> }),
      col.accessor("customer_name", { header: "Customer" }),
      col.accessor("rfq_number", { header: "RFQ" }),
      col.accessor("headline_total", { header: "Value (incl. tax)", sortingFn: (a, b) => Number(a.original.headline_total) - Number(b.original.headline_total), cell: (c) => <span className="tabular-nums">{formatMoney(c.getValue())}</span> }),
      col.accessor("valid_until", { header: "Valid until", cell: (c) => formatDate(c.getValue()) }),
      col.accessor("status", { header: "Status", cell: (c) => <EnumBadge value={c.getValue()} tones={QUOTE_STATUS_TONES} /> }),
    ],
    [],
  );

  return (
    <>
      <PageHeader
        title="Quotations"
        description="Created from approved estimates. Sent quotations are locked; changes create a revision. With several price breaks, the value shown is the accepted option, or the smallest quantity."
        actions={<ButtonLink to="/quotation-templates" variant="secondary" icon={<LayoutTemplate className="h-4 w-4" />}>Templates</ButtonLink>}
      />
      <FilterBar>
        <SearchInput value={q} onChange={setQ} placeholder="Search quotation, customer, RFQ…" label="Search quotations" />
        <Select aria-label="Filter by status" className="sm:w-44" value={status} onChange={(e) => setStatus(e.target.value)} placeholder="All statuses" options={STATUSES.map((s) => ({ value: s, label: humanize(s) }))} />
      </FilterBar>
      <Card>
        {quotes.isPending ? <Spinner /> : quotes.error ? <div className="p-4"><ErrorState error={quotes.error} /></div> : (
          <DataTable data={rows} columns={columns} caption="Quotations" onRowClick={(r) => navigate(`/quotations/${r.id}`)} emptyTitle={quotes.data.length ? "No quotations match" : "No quotations yet"} emptyDescription={quotes.data.length ? undefined : "Open an RFQ with an approved estimate and use its Quotation tab."} />
        )}
      </Card>
    </>
  );
}

function EditDraft({ quote, onDone }: { quote: Quotation; onDone: () => void }) {
  const estimates = useQuery({ queryKey: ["estimates", quote.rfq_id], queryFn: () => estimateApi.list(quote.rfq_id) });
  const save = useAppMutation((input: QuotationInput) => quotationApi.update(quote.id, input), { success: "Draft updated", onSuccess: onDone });
  if (estimates.isPending) return <Spinner />;
  const approved = estimates.data?.find((e) => e.status === "approved");
  if (!approved) return <Alert tone="warning">This RFQ has no approved estimate. Approve one in Costing, then edit the draft.</Alert>;
  return <QuotationForm rfqId={quote.rfq_id} customerId={quote.customer_id} estimate={approved} quote={quote} submitLabel="Save draft" submitting={save.isPending} onSubmit={(input) => save.mutate(input)} />;
}

function OutcomeDialog({ quote, outcome, onClose }: { quote: Quotation; outcome: "accepted" | "rejected" | "expired"; onClose: () => void }) {
  const options = quote.totals.options;
  const [quantity, setQuantity] = useState(options.length === 1 ? String(options[0]!.quantity) : "");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string>();
  const save = useAppMutation(
    () => quotationApi.outcome(quote.id, { outcome, note: note.trim(), ...(outcome === "accepted" ? { accepted_quantity: Number(quantity) } : {}) }),
    { success: `Quotation marked ${outcome}`, onSuccess: onClose },
  );
  const submit = () => {
    if (outcome === "accepted" && !quantity) return setError("Choose the quantity the customer ordered");
    save.mutate(undefined);
  };
  return (
    <Modal open onClose={onClose} title={`Mark quotation as ${outcome}?`} footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={submit} loading={save.isPending}>Confirm</Button></>}>
      <div className="space-y-4">
        <p className="text-sm text-slate-600">
          {outcome === "accepted" ? "The RFQ is marked as won." : outcome === "rejected" ? "The RFQ is marked as lost if no other quotation is open on it." : "The validity period has passed."}
        </p>
        {outcome === "accepted" && (
          <Field label="Accepted quantity" required error={error}>
            <Select value={quantity} onChange={(e) => { setQuantity(e.target.value); setError(undefined); }} placeholder="Choose…" options={options.map((o) => ({ value: String(o.quantity), label: `${o.quantity.toLocaleString("en-IN")} pcs · ${formatMoney(o.total)}` }))} />
          </Field>
        )}
        <Field label="Note"><Input value={note} onChange={(e) => setNote(e.target.value)} placeholder="PO number, reason…" /></Field>
      </div>
    </Modal>
  );
}

export function QuotationDetailPage() {
  const { id = "" } = useParams();
  const { can } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const quote = useQuery({ queryKey: ["quotation", id], queryFn: () => quotationApi.get(id) });
  const history = useQuery({ queryKey: ["quotation-history", quote.data?.rfq_id], queryFn: () => quotationApi.list({ rfq_id: quote.data!.rfq_id }), enabled: Boolean(quote.data) });
  const activity = useQuery({ queryKey: ["audit", "quotation", id], queryFn: () => orgApi.audit({ entity_type: "quotation", entity_id: id }), enabled: can("audit:view") });
  const [confirmSend, setConfirmSend] = useState(false);
  const [outcome, setOutcome] = useState<"accepted" | "rejected" | "expired" | null>(null);
  const [editing, setEditing] = useState(false);
  const send = useAppMutation(() => quotationApi.send(id), { success: "Quotation issued and locked", onSuccess: () => setConfirmSend(false) });
  const revise = useAppMutation(() => quotationApi.revise(id), { success: (q) => `Revision R${q.revision} created`, onSuccess: (q) => navigate(`/quotations/${q.id}`) });

  if (quote.isPending) return <Spinner />;
  if (quote.error) return <EmptyState title="Quotation not found" action={<Link to="/quotations" className="text-sm font-medium text-navy-700 hover:underline">Back to quotations</Link>} />;
  const q = quote.data;
  const d = q.document;
  const canWrite = can("quote:write");
  const revisions = (history.data ?? []).filter((x) => x.quote_number === q.quote_number).sort((a, b) => b.revision - a.revision);
  const hasDraft = revisions.some((r) => r.status === "draft");
  const accepted = revisions.some((r) => r.status === "accepted");
  const today = new Date().toISOString().slice(0, 10);
  const expired = q.valid_until < today;
  const download = (format: "pdf" | "xlsx") => void quotationApi.download(q, format).catch((e: Error) => toast(e.message, "error"));
  const overrides = q.pricing.options.filter((o) => o.override_reason);

  return (
    <>
      <PageHeader
        breadcrumb={<Link to="/quotations" className="inline-flex items-center gap-1 hover:text-slate-700"><ArrowLeft className="h-3 w-3" /> Quotations</Link>}
        title={`${q.quote_number} R${q.revision}`}
        description={<span className="inline-flex flex-wrap items-center gap-2">{q.customer_name} <EnumBadge value={q.status} tones={QUOTE_STATUS_TONES} /> <Link to={`/rfqs/${q.rfq_id}?tab=quotation`} className="underline">{q.rfq_number}</Link></span>}
        actions={
          <>
            <Button variant="secondary" icon={<Download className="h-4 w-4" />} onClick={() => download("pdf")}>PDF</Button>
            <Button variant="secondary" icon={<Download className="h-4 w-4" />} onClick={() => download("xlsx")}>Excel</Button>
            {canWrite && q.status === "draft" && <Button variant="secondary" onClick={() => setEditing((v) => !v)}>{editing ? "Close editor" : "Edit draft"}</Button>}
            {can("quote:approve") && q.status === "draft" && <Button icon={<Send className="h-4 w-4" />} onClick={() => setConfirmSend(true)}>Issue to customer</Button>}
            {canWrite && q.status === "sent" && (
              <>
                {expired ? <Button variant="secondary" onClick={() => setOutcome("expired")}>Mark expired</Button> : <Button onClick={() => setOutcome("accepted")}>Accepted</Button>}
                <Button variant="secondary" onClick={() => setOutcome("rejected")}>Rejected</Button>
              </>
            )}
            {canWrite && q.status !== "draft" && !hasDraft && !accepted && history.data && <Button variant="secondary" icon={<Copy className="h-4 w-4" />} onClick={() => revise.mutate(undefined)} loading={revise.isPending}>New revision</Button>}
          </>
        }
      />

      <div className="space-y-6">
        {q.status === "draft" && !q.estimate_is_current && <Alert tone="warning" title="The estimate behind this draft has been replaced">Edit and save the draft to price it from the current approved estimate before issuing it.</Alert>}
        {q.status === "draft" && !can("quote:approve") && <Alert tone="info">An owner or admin issues quotations to customers.</Alert>}
        {editing && q.status === "draft" && (
          <Card>
            <CardHeader title="Edit draft" description="Uses the currently approved estimate." />
            <CardBody><EditDraft quote={q} onDone={() => setEditing(false)} /></CardBody>
          </Card>
        )}

        <article className="rounded-lg border border-slate-200 bg-white p-6 shadow-xs sm:p-8">
          <header className="flex flex-col gap-6 border-b border-slate-200 pb-6 sm:flex-row sm:justify-between">
            <div>
              <p className="text-lg font-semibold text-navy-900">{d.company.legal_name || d.company.name}</p>
              <p className="text-sm text-slate-600">{[d.company.address, d.company.city].filter(Boolean).join(", ")}</p>
              {d.company.gstin && <p className="text-sm text-slate-600">GSTIN {d.company.gstin}</p>}
            </div>
            <div className="sm:text-right">
              <p className="text-2xl font-semibold tracking-tight text-slate-900">{d.heading}</p>
              {d.is_draft && <p className="text-sm font-semibold text-red-700">DRAFT - not issued</p>}
              <p className="text-sm text-slate-600">{d.quote_number} · Revision {d.revision}</p>
              <p className="text-sm text-slate-600">Date {formatDate(d.quote_date)}</p>
              <p className="text-sm text-slate-600">Valid until {formatDate(d.valid_until)}</p>
              {d.show_rfq_reference && <p className="text-sm text-slate-600">Enquiry {d.rfq_number}</p>}
            </div>
          </header>
          <section className="py-5">
            <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">To</p>
            <p className="mt-1 font-medium text-slate-900">{d.customer.name}</p>
            {d.customer.contact_name && <p className="text-sm text-slate-600">Attn: {d.customer.contact_name}</p>}
            {d.customer.city && <p className="text-sm text-slate-600">{d.customer.city}</p>}
            {d.intro && <p className="mt-3 text-sm whitespace-pre-line text-slate-700">{d.intro}</p>}
            <p className="mt-3 text-sm font-medium text-slate-900">{d.part.name} · {d.part.number} Rev {d.part.revision}</p>
          </section>
          <PriceTable totals={d.totals} discountPct={d.discount_pct} taxPct={d.tax_pct} taxLabel={d.tax_label} />
          <section className="mt-6 border-t border-slate-200 pt-4">
            <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">Terms</p>
            <p className="mt-1 text-sm whitespace-pre-line text-slate-700">{d.terms || "—"}</p>
            {d.signature_label && <p className="mt-8 text-sm text-slate-700">{d.signature_label}</p>}
            {d.footer && <p className="mt-4 text-xs whitespace-pre-line text-slate-500">{d.footer}</p>}
          </section>
        </article>

        <Card>
          <CardHeader title="Internal record" description="Not printed on the quotation." />
          <CardBody className="space-y-1 text-sm text-slate-700">
            <p>Estimate v{q.estimate_version} · Template: {q.template_name} · Prepared by {q.created_by_name ?? "—"}</p>
            {q.sent_at && <p>Issued {formatDateTime(q.sent_at)} by {q.sent_by_name}</p>}
            {q.decided_at && <p>Outcome recorded {formatDateTime(q.decided_at)}{q.accepted_quantity ? ` at ${q.accepted_quantity} pcs` : ""}{q.outcome_note ? ` · ${q.outcome_note}` : ""}</p>}
            {overrides.map((o) => <p key={o.quantity} className="text-amber-800">Price override at {o.quantity} pcs: {formatMoney(o.unit_price)} instead of {formatMoney(o.estimate_price)} · {o.override_reason}</p>)}
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Revision history" />
          <ul className="divide-y divide-slate-100">
            {revisions.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-3 px-4 py-2.5 text-sm sm:px-5">
                {r.id === q.id ? <span className="font-semibold text-slate-900">R{r.revision} (this one)</span> : <Link to={`/quotations/${r.id}`} className="font-medium text-navy-700 hover:underline">R{r.revision}</Link>}
                <EnumBadge value={r.status} tones={QUOTE_STATUS_TONES} />
                <span className="tabular-nums">{formatMoney(r.headline_total)}</span>
                <span className="text-xs text-slate-500">estimate v{r.estimate_version}</span>
              </li>
            ))}
          </ul>
        </Card>

        {can("audit:view") && Boolean(activity.data?.length) && (
          <Card>
            <CardHeader title="Audit history of this revision" />
            <ul className="divide-y divide-slate-100">
              {activity.data!.map((a) => (
                <li key={a.id} className="px-4 py-2.5 text-sm text-slate-700 sm:px-5"><span className="text-xs text-slate-500">{formatDateTime(a.created_at)}</span> · <span className="font-medium">{a.actor_name}</span> · {a.detail}</li>
              ))}
            </ul>
          </Card>
        )}
      </div>

      <ConfirmDialog open={confirmSend} onClose={() => setConfirmSend(false)} onConfirm={() => send.mutate(undefined)} title="Issue this quotation?" message="It is locked and its PDF and Excel files are stored as issued. The RFQ is marked as quoted. SpecRuby does not email it: download the file and send it yourself." confirmLabel="Issue and lock" loading={send.isPending} />
      {outcome && <OutcomeDialog quote={q} outcome={outcome} onClose={() => setOutcome(null)} />}
    </>
  );
}
