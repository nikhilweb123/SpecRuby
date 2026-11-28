import { useQuery } from "@tanstack/react-query";
import { createColumnHelper } from "@tanstack/react-table";
import { ArrowLeft, Copy, Printer, Send } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { useAuth } from "../../app/auth";
import { EnumBadge, QUOTE_STATUS_TONES } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, PageHeader } from "../../components/ui/Card";
import { DataTable } from "../../components/ui/DataTable";
import { Field, FilterBar, Input, SearchInput, Select, Textarea } from "../../components/ui/Form";
import { ConfirmDialog, Modal } from "../../components/ui/Modal";
import { EmptyState, ErrorState, Spinner } from "../../components/ui/States";
import { getQuotation, listQuotations, reviseQuotation, setQuotationStatus, updateDraftQuotation } from "../../demo/service";
import { rfqApi } from "../../lib/backend";
import { useCustomers, useOrganization } from "../../lib/queries";
import type { Quotation } from "../../demo/types";
import { formatDate, formatMoney, humanize } from "../../lib/format";
import { useAppMutation } from "../../lib/mutation";

type Row = Quotation & { customer: string; rfq: string };
const col = createColumnHelper<Row>();

export function QuotationListPage() {
  const navigate = useNavigate();
  const quotes = useQuery({ queryKey: ["quotations"], queryFn: listQuotations });
  const customers = useCustomers();
  const rfqs = useQuery({ queryKey: ["rfqs", "all"], queryFn: () => rfqApi.list() });
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");

  const rows = useMemo<Row[]>(() => {
    const needle = q.toLowerCase();
    return (quotes.data ?? [])
      .map((x) => ({ ...x, customer: customers.data?.find((c) => c.id === x.customer_id)?.name ?? "—", rfq: rfqs.data?.items.find((r) => r.id === x.rfq_id)?.rfq_number ?? "—" }))
      // Only quotations for RFQs in this organisation (the browser demo store may hold other workspaces' data).
      .filter((x) => !rfqs.data || rfqs.data.items.some((r) => r.id === x.rfq_id))
      .filter((x) => !status || x.status === status)
      .filter((x) => !needle || [x.quote_number, x.customer, x.rfq].some((v) => v.toLowerCase().includes(needle)));
  }, [quotes.data, customers.data, rfqs.data, q, status]);

  const columns = useMemo(
    () => [
      col.accessor("quote_number", { header: "Quotation", cell: (c) => <span className="font-medium text-navy-800">{c.getValue()} R{c.row.original.revision}</span> }),
      col.accessor("customer", { header: "Customer" }),
      col.accessor("rfq", { header: "RFQ" }),
      col.accessor("grand_total", { header: "Total (incl. GST)", sortingFn: (a, b) => Number(a.original.grand_total) - Number(b.original.grand_total), cell: (c) => <span className="tabular-nums">{formatMoney(c.getValue())}</span> }),
      col.accessor("valid_until", { header: "Valid until", cell: (c) => formatDate(c.getValue()) }),
      col.accessor("status", { header: "Status", cell: (c) => <EnumBadge value={c.getValue()} tones={QUOTE_STATUS_TONES} /> }),
    ],
    [],
  );

  return (
    <>
      <PageHeader title="Quotations" description="Created from approved estimates. Sent quotations are locked; changes create a revision." />
      <FilterBar>
        <SearchInput value={q} onChange={setQ} placeholder="Search quotation, customer, RFQ…" label="Search quotations" />
        <Select aria-label="Filter by status" className="sm:w-44" value={status} onChange={(e) => setStatus(e.target.value)} placeholder="All statuses" options={["draft", "sent", "accepted", "rejected", "expired"].map((s) => ({ value: s, label: humanize(s) }))} />
      </FilterBar>
      <Card>
        {quotes.isPending ? <Spinner /> : quotes.error ? <div className="p-4"><ErrorState error={quotes.error} /></div> : (
          <DataTable data={rows} columns={columns} caption="Quotations" onRowClick={(r) => navigate(`/quotations/${r.id}`)} emptyTitle={quotes.data.length ? "No quotations match" : "No quotations yet"} emptyDescription={quotes.data.length ? undefined : "Open an RFQ with an approved estimate and use its Quotation tab."} />
        )}
      </Card>
    </>
  );
}

function EditDraftModal({ quote, open, onClose }: { quote: Quotation; open: boolean; onClose: () => void }) {
  const [terms, setTerms] = useState(quote.terms);
  const [validUntil, setValidUntil] = useState(quote.valid_until);
  const mutation = useAppMutation(() => updateDraftQuotation(quote.id, { terms, valid_until: validUntil }), { success: "Draft updated", onSuccess: onClose });
  return (
    <Modal open={open} onClose={onClose} title="Edit draft" footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={() => mutation.mutate(undefined)} loading={mutation.isPending}>Save</Button></>}>
      <div className="space-y-4">
        <Field label="Valid until"><Input type="date" value={validUntil} onChange={(e) => setValidUntil(e.target.value)} /></Field>
        <Field label="Terms"><Textarea value={terms} onChange={(e) => setTerms(e.target.value)} className="min-h-28" /></Field>
      </div>
    </Modal>
  );
}

export function QuotationDetailPage() {
  const { id = "" } = useParams();
  const { can } = useAuth();
  const navigate = useNavigate();
  const quote = useQuery({ queryKey: ["quotation", id], queryFn: () => getQuotation(id) });
  const customers = useCustomers();
  const org = useOrganization();
  const [confirm, setConfirm] = useState<Quotation["status"] | null>(null);
  const [editOpen, setEditOpen] = useState(false);
  const status = useAppMutation(
    async (s: Quotation["status"]) => {
      const q = await setQuotationStatus(id, s);
      // Mirror the outcome on the live RFQ where the workflow allows it.
      const rfq = await rfqApi.get(q.rfq_id);
      const next = s === "sent" && rfq.status === "approved" ? "quoted" : s === "accepted" && rfq.status === "quoted" ? "won" : s === "rejected" && rfq.status === "quoted" ? "lost" : null;
      if (next) await rfqApi.changeStatus(rfq.id, next, `Quotation ${q.quote_number} R${q.revision} ${s}`);
      return q;
    },
    { success: (q) => `Quotation ${q.status}`, onSuccess: () => setConfirm(null) },
  );
  const revise = useAppMutation(() => reviseQuotation(id), { success: (q) => `Revision R${q.revision} created`, onSuccess: (q) => navigate(`/quotations/${q.id}`) });

  if (quote.isPending || customers.isPending) return <Spinner />;
  if (quote.error) return <EmptyState title="Quotation not found" action={<Link to="/quotations" className="text-sm font-medium text-navy-700 hover:underline">Back to quotations</Link>} />;
  const qt = quote.data;
  const customer = customers.data?.find((c) => c.id === qt.customer_id);
  const canWrite = can("quote:write");

  const CONFIRM_TEXT: Partial<Record<Quotation["status"], string>> = {
    sent: "Once sent, this quotation is locked. Later changes require a new revision.",
    accepted: "Record that the customer accepted this quotation. The RFQ is marked as won.",
    rejected: "Record that the customer rejected this quotation. The RFQ is marked as lost.",
    expired: "Mark this quotation as expired.",
  };

  return (
    <>
      <div className="print:hidden">
        <PageHeader
          breadcrumb={<Link to="/quotations" className="inline-flex items-center gap-1 hover:text-slate-700"><ArrowLeft className="h-3 w-3" /> Quotations</Link>}
          title={`${qt.quote_number} R${qt.revision}`}
          description={<span className="inline-flex items-center gap-2">{customer?.name} <EnumBadge value={qt.status} tones={QUOTE_STATUS_TONES} /></span>}
          actions={
            <>
              <Button variant="secondary" icon={<Printer className="h-4 w-4" />} onClick={() => window.print()}>Print / PDF</Button>
              {canWrite && qt.status === "draft" && <Button variant="secondary" onClick={() => setEditOpen(true)}>Edit draft</Button>}
              {canWrite && qt.status === "draft" && <Button icon={<Send className="h-4 w-4" />} onClick={() => setConfirm("sent")}>Mark as sent</Button>}
              {canWrite && qt.status === "sent" && (
                <>
                  <Button variant="secondary" onClick={() => setConfirm("rejected")}>Rejected</Button>
                  <Button onClick={() => setConfirm("accepted")}>Accepted</Button>
                </>
              )}
              {canWrite && qt.status !== "draft" && <Button variant="secondary" icon={<Copy className="h-4 w-4" />} onClick={() => revise.mutate(undefined)} loading={revise.isPending}>New revision</Button>}
            </>
          }
        />
      </div>

      <article className="mx-auto max-w-4xl rounded-lg border border-slate-200 bg-white p-6 shadow-xs sm:p-10 print:max-w-none print:border-0 print:p-0 print:shadow-none">
        <header className="flex flex-col gap-6 border-b border-slate-200 pb-6 sm:flex-row sm:justify-between">
          <div>
            <p className="text-lg font-semibold text-navy-900">{org.legal_name}</p>
            <p className="text-sm text-slate-600">{org.address}{org.address && ", "}{org.city}</p>
            {org.gstin && <p className="text-sm text-slate-600">GSTIN {org.gstin}</p>}
          </div>
          <div className="sm:text-right">
            <p className="text-2xl font-semibold tracking-tight text-slate-900">QUOTATION</p>
            <p className="text-sm text-slate-600">{qt.quote_number} · Revision {qt.revision}</p>
            <p className="text-sm text-slate-600">Date {formatDate(qt.sent_at ?? qt.created_at)}</p>
            <p className="text-sm text-slate-600">Valid until {formatDate(qt.valid_until)}</p>
          </div>
        </header>
        <section className="py-6">
          <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">To</p>
          <p className="mt-1 font-medium text-slate-900">{customer?.name}</p>
          {customer?.contact_name && <p className="text-sm text-slate-600">Attn: {customer.contact_name}</p>}
          {customer?.city && <p className="text-sm text-slate-600">{customer.city}</p>}
        </section>
        <div className="relative overflow-x-auto">
          <table className="min-w-full text-sm">
            <thead className="border-y border-slate-200 bg-slate-50 text-left text-xs font-semibold tracking-wide text-slate-600 uppercase print:bg-white">
              <tr><th className="px-3 py-2">#</th><th className="px-3 py-2">Description</th><th className="px-3 py-2 text-right">Qty</th><th className="px-3 py-2 text-right">Unit price</th><th className="px-3 py-2 text-right">Amount</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {qt.lines.map((l, i) => (
                <tr key={i}>
                  <td className="px-3 py-2.5 text-slate-500">{i + 1}</td>
                  <td className="px-3 py-2.5 text-slate-900">{l.description}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{l.quantity.toLocaleString("en-IN")}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{formatMoney(l.unit_price)}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{formatMoney(l.line_total)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="mt-4 ml-auto max-w-xs space-y-1 text-sm">
          <div className="flex justify-between"><span className="text-slate-600">Subtotal</span><span className="tabular-nums">{formatMoney(qt.subtotal)}</span></div>
          <div className="flex justify-between"><span className="text-slate-600">GST {qt.tax_pct}%</span><span className="tabular-nums">{formatMoney(qt.tax_amount)}</span></div>
          <div className="flex justify-between border-t border-slate-300 pt-2 text-base font-semibold"><span>Total</span><span className="tabular-nums">{formatMoney(qt.grand_total)}</span></div>
        </div>
        <section className="mt-8 border-t border-slate-200 pt-4">
          <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">Terms</p>
          <p className="mt-1 text-sm whitespace-pre-line text-slate-700">{qt.terms}</p>
        </section>
        <p className="mt-8 text-xs text-slate-400">Demo document · fictional company and customer</p>
      </article>

      <ConfirmDialog
        open={Boolean(confirm)}
        onClose={() => setConfirm(null)}
        onConfirm={() => confirm && status.mutate(confirm)}
        title={confirm === "sent" ? "Mark quotation as sent?" : `Mark quotation as ${confirm}?`}
        message={confirm ? CONFIRM_TEXT[confirm] : ""}
        confirmLabel="Confirm"
        loading={status.isPending}
      />
      <EditDraftModal key={qt.id + qt.terms} quote={qt} open={editOpen} onClose={() => setEditOpen(false)} />
    </>
  );
}
