import { useQuery } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { useAuth } from "../../app/auth";
import { EnumBadge, QUOTE_STATUS_TONES } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { Field, Input, Textarea } from "../../components/ui/Form";
import { Alert, EmptyState, ErrorState, Spinner } from "../../components/ui/States";
import { createQuotation, listQuotations } from "../../demo/service";
import type { Rfq } from "../../demo/types";
import { estimateApi } from "../../lib/backend";
import { type QuoteTotals, calculateQuoteTotals } from "../../lib/calculations";
import { formatDate, formatMoney } from "../../lib/format";
import { useAppMutation } from "../../lib/mutation";
import { useCustomers, useOrganization } from "../../lib/queries";

interface LineDraft {
  description: string;
  quantity: string;
  unit_price: string;
}

export function QuotationTab({ rfq }: { rfq: Rfq }) {
  const { can } = useAuth();
  const navigate = useNavigate();
  const quotes = useQuery({ queryKey: ["quotations"], queryFn: listQuotations });
  const estimates = useQuery({ queryKey: ["estimates", rfq.id], queryFn: () => estimateApi.list(rfq.id) });
  const customers = useCustomers();
  const approved = estimates.data?.find((e) => e.status === "approved");
  const org = useOrganization();

  const [lines, setLines] = useState<LineDraft[]>([]);
  const [taxPct, setTaxPct] = useState("");
  const [terms, setTerms] = useState("");
  const [validUntil, setValidUntil] = useState("");
  const [totals, setTotals] = useState<QuoteTotals | null>(null);
  const [totalsError, setTotalsError] = useState<unknown>(null);
  const [calculating, setCalculating] = useState(false);

  useEffect(() => {
    if (!approved) return;
    setLines(approved.result.results.map((r) => ({ description: `${rfq.part_name} ${rfq.part_number} Rev ${rfq.part_revision}`, quantity: String(r.quantity), unit_price: r.price_per_piece })));
    setTaxPct(org.settings.gst_pct ?? "");
    setTerms(org.settings.quote_terms);
    const d = new Date();
    d.setDate(d.getDate() + (org.settings.quote_validity_days ?? 30));
    setValidUntil(d.toISOString().slice(0, 10));
    setTotals(null);
  }, [approved, org, rfq]);

  const create = useAppMutation(
    () =>
      createQuotation({
        rfq_id: rfq.id,
        estimate_id: approved!.id,
        lines: lines.map((l, i) => ({ description: l.description, quantity: Number(l.quantity), unit_price: l.unit_price, line_total: totals!.line_totals[i]! })),
        tax_pct: taxPct,
        subtotal: totals!.subtotal,
        tax_amount: totals!.tax_amount,
        grand_total: totals!.grand_total,
        terms,
        valid_until: validUntil,
      }),
    { success: (q) => `${q.quote_number} created as draft`, onSuccess: (q) => navigate(`/quotations/${q.id}`) },
  );

  async function calculate() {
    setCalculating(true);
    setTotalsError(null);
    try {
      setTotals(await calculateQuoteTotals(lines.map((l) => ({ description: l.description || "Line", quantity: Number(l.quantity), unit_price: l.unit_price })), taxPct));
    } catch (e) {
      setTotalsError(e);
      setTotals(null);
    } finally {
      setCalculating(false);
    }
  }

  const editLine = (i: number, patch: Partial<LineDraft>) => {
    setLines((ls) => ls.map((l, idx) => (idx === i ? { ...l, ...patch } : l)));
    setTotals(null);
  };

  if (quotes.isPending || estimates.isPending || customers.isPending) return <Spinner />;
  const rfqQuotes = (quotes.data ?? []).filter((q) => q.rfq_id === rfq.id);
  const linesValid = lines.length > 0 && lines.every((l) => l.description.trim() && Number.isInteger(Number(l.quantity)) && Number(l.quantity) > 0 && l.unit_price !== "" && Number(l.unit_price) >= 0);

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader title="Quotations for this RFQ" />
        {rfqQuotes.length === 0 ? (
          <EmptyState title="No quotations yet" />
        ) : (
          <ul className="divide-y divide-slate-100">
            {rfqQuotes.map((q) => (
              <li key={q.id}>
                <Link to={`/quotations/${q.id}`} className="flex flex-wrap items-center gap-3 px-4 py-3 hover:bg-slate-50 sm:px-5">
                  <span className="text-sm font-medium text-navy-800">{q.quote_number} R{q.revision}</span>
                  <EnumBadge value={q.status} tones={QUOTE_STATUS_TONES} />
                  <span className="text-sm tabular-nums">{formatMoney(q.grand_total)}</span>
                  <span className="text-xs text-slate-500">valid until {formatDate(q.valid_until)}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>

      {can("quote:write") && (
        <Card>
          <CardHeader title="Create quotation" description="Lines start from the approved estimate. Totals and tax are calculated by the backend engine." />
          <CardBody>
            {!approved ? (
              <Alert tone="info" title="Approved estimate required">
                An engineer must approve a cost estimate before a quotation can be prepared. <Link to="?tab=costing" className="font-medium underline">Go to Costing</Link>
              </Alert>
            ) : (
              <div className="space-y-4">
                <p className="text-sm text-slate-600">
                  Based on estimate v{approved.version} (approved by {approved.approved_by_name}): {approved.result.results.map((r) => `${formatMoney(r.price_per_piece)}/pc at ${r.quantity.toLocaleString("en-IN")}`).join(" · ")}.
                </p>
                <div className="space-y-3">
                  {lines.map((l, i) => (
                    <div key={i} className="grid gap-3 rounded-md border border-slate-200 p-3 sm:grid-cols-12 sm:items-end">
                      <Field label="Description" className="sm:col-span-6"><Input value={l.description} onChange={(e) => editLine(i, { description: e.target.value })} /></Field>
                      <Field label="Quantity" className="sm:col-span-2"><Input value={l.quantity} onChange={(e) => editLine(i, { quantity: e.target.value })} inputMode="numeric" /></Field>
                      <Field label="Unit price (₹)" className="sm:col-span-3"><Input value={l.unit_price} onChange={(e) => editLine(i, { unit_price: e.target.value })} inputMode="decimal" /></Field>
                      <div className="sm:col-span-1">
                        {lines.length > 1 && (
                          <button type="button" onClick={() => { setLines(lines.filter((_, idx) => idx !== i)); setTotals(null); }} className="rounded p-2 text-slate-400 hover:bg-red-50 hover:text-red-600" aria-label={`Remove line ${i + 1}`}><Trash2 className="h-4 w-4" /></button>
                        )}
                      </div>
                    </div>
                  ))}
                  <Button size="sm" variant="ghost" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => { setLines([...lines, { description: "", quantity: "1", unit_price: "" }]); setTotals(null); }}>
                    Add line (e.g. tooling, fixtures)
                  </Button>
                </div>
                <div className="grid gap-4 sm:grid-cols-3">
                  <Field label="GST (%)" hint="From organisation settings"><Input value={taxPct} onChange={(e) => { setTaxPct(e.target.value); setTotals(null); }} inputMode="decimal" /></Field>
                  <Field label="Valid until"><Input type="date" value={validUntil} onChange={(e) => setValidUntil(e.target.value)} /></Field>
                  <div className="text-sm">
                    <p className="mb-1 font-medium text-slate-700">Format</p>
                    <p className="text-slate-600">
                      Company format
                      {customers.data?.find((c) => c.id === rfq.customer_id)?.is_premium && " (customer-specific templates arrive with Phase 11)"}
                    </p>
                  </div>
                </div>
                <Field label="Terms"><Textarea value={terms} onChange={(e) => setTerms(e.target.value)} /></Field>
                {totalsError ? <ErrorState error={totalsError} /> : null}
                {totals && (
                  <div className="ml-auto max-w-xs space-y-1 rounded-md bg-slate-50 p-3 text-sm">
                    <div className="flex justify-between"><span className="text-slate-600">Subtotal</span><span className="tabular-nums">{formatMoney(totals.subtotal)}</span></div>
                    <div className="flex justify-between"><span className="text-slate-600">GST {taxPct}%</span><span className="tabular-nums">{formatMoney(totals.tax_amount)}</span></div>
                    <div className="flex justify-between border-t border-slate-200 pt-1 font-semibold"><span>Total</span><span className="tabular-nums">{formatMoney(totals.grand_total)}</span></div>
                  </div>
                )}
                <div className="flex flex-wrap justify-end gap-2">
                  <Button variant="secondary" onClick={() => void calculate()} loading={calculating} disabled={!linesValid}>Calculate totals</Button>
                  <Button onClick={() => create.mutate(undefined)} disabled={!totals || !validUntil} loading={create.isPending}>Create draft quotation</Button>
                </div>
              </div>
            )}
          </CardBody>
        </Card>
      )}
    </div>
  );
}
