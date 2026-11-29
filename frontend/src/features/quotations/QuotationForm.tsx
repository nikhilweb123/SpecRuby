/** Shared draft editor: used to create a quotation and to edit a draft. All prices and totals come from the server. */
import { useQuery } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { Button } from "../../components/ui/Button";
import { Checkbox, Field, Input, Select, Textarea } from "../../components/ui/Form";
import { Alert, ErrorState } from "../../components/ui/States";
import type { SavedEstimate } from "../../lib/backend";
import { type Quotation, type QuotationInput, type QuotationPreview, quotationApi, templateApi } from "../../lib/commercial";
import { formatMoney } from "../../lib/format";
import { PriceTable } from "./PriceTable";

interface PriceRow {
  quantity: number;
  estimate_price: string;
  included: boolean;
  override: string;
  reason: string;
}

function initialRows(estimate: SavedEstimate, quote?: Quotation): PriceRow[] {
  return estimate.result.results.map((r) => {
    const saved = quote?.pricing.options.find((o) => o.quantity === r.quantity);
    return {
      quantity: r.quantity,
      estimate_price: r.price_per_piece,
      included: quote ? Boolean(saved) : true,
      override: saved?.override_reason ? saved.unit_price : "",
      reason: saved?.override_reason ?? "",
    };
  });
}

const isAmount = (v: string) => /^\d+(\.\d{1,2})?$/.test(v.trim());

export function QuotationForm({ rfqId, customerId, estimate, quote, submitLabel, submitting, onSubmit }: {
  rfqId: string;
  customerId: string;
  estimate: SavedEstimate;
  quote?: Quotation;
  submitLabel: string;
  submitting: boolean;
  onSubmit: (input: QuotationInput) => void;
}) {
  const templates = useQuery({ queryKey: ["quotation-templates"], queryFn: templateApi.list });
  const [rows, setRows] = useState(() => initialRows(estimate, quote));
  const [templateId, setTemplateId] = useState(quote?.template_id ?? "");
  const [charges, setCharges] = useState(quote?.pricing.charges ?? []);
  const [discount, setDiscount] = useState(quote?.pricing.discount_pct ?? "0");
  const [freight, setFreight] = useState(quote?.pricing.freight ?? "0");
  const [tax, setTax] = useState(quote?.pricing.tax_pct ?? "");
  const [validUntil, setValidUntil] = useState(quote?.valid_until ?? "");
  const [terms, setTerms] = useState(quote?.terms ?? "");
  const [preview, setPreview] = useState<{ input: QuotationInput; result: QuotationPreview } | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [calculating, setCalculating] = useState(false);

  const stale = () => {
    setPreview(null);
    setError(null);
  };
  const editRow = (i: number, patch: Partial<PriceRow>) => {
    setRows((rs) => rs.map((r, n) => (n === i ? { ...r, ...patch } : r)));
    stale();
  };

  const problem = !rows.some((r) => r.included)
    ? "Choose at least one quantity."
    : rows.some((r) => r.included && r.override.trim() && (!isAmount(r.override) || r.reason.trim().length < 3))
      ? "A price override needs an amount (up to 2 decimals) and a reason."
      : charges.some((c) => !c.description.trim() || !isAmount(c.amount))
        ? "Each one-time charge needs a description and an amount."
        : !isAmount(discount) || !isAmount(freight) || (tax.trim() !== "" && !isAmount(tax))
          ? "Discount, freight and tax must be numbers with up to 2 decimals."
          : null;

  function toInput(): QuotationInput {
    const included = rows.filter((r) => r.included);
    return {
      estimate_id: estimate.id,
      template_id: templateId || null,
      quantities: included.map((r) => r.quantity),
      price_overrides: included.filter((r) => r.override.trim()).map((r) => ({ quantity: r.quantity, unit_price: r.override.trim(), reason: r.reason.trim() })),
      charges: charges.map((c) => ({ description: c.description.trim(), amount: c.amount.trim() })),
      discount_pct: discount.trim(),
      freight: freight.trim(),
      tax_pct: tax.trim() || null,
      valid_until: validUntil || null,
      // blank = take the template's or the organisation's standard terms
      terms: terms.trim() ? terms : null,
    };
  }

  async function calculate() {
    setCalculating(true);
    setError(null);
    const input = toInput();
    try {
      setPreview({ input, result: await quotationApi.preview(rfqId, input) });
    } catch (e) {
      setError(e);
      setPreview(null);
    } finally {
      setCalculating(false);
    }
  }

  const options = (templates.data ?? []).filter((t) => !t.customer_id || t.customer_id === customerId);

  return (
    <div className="space-y-4">
      <fieldset className="space-y-2">
        <legend className="mb-1 text-sm font-medium text-slate-700">Price breaks (alternative options, each totalled separately)</legend>
        {rows.map((r, i) => (
          <div key={r.quantity} className="grid gap-3 rounded-md border border-slate-200 p-3 sm:grid-cols-12 sm:items-end">
            <div className="sm:col-span-4">
              <Checkbox label={`${r.quantity.toLocaleString("en-IN")} pcs`} checked={r.included} onChange={(e) => editRow(i, { included: e.target.checked })} />
              <p className="mt-1 text-xs text-slate-500">Estimate price {formatMoney(r.estimate_price)}/pc</p>
            </div>
            <Field label={`Override price at ${r.quantity}`} className="sm:col-span-3">
              <Input value={r.override} onChange={(e) => editRow(i, { override: e.target.value })} placeholder="Use estimate" inputMode="decimal" disabled={!r.included} />
            </Field>
            <Field label={`Override reason at ${r.quantity}`} className="sm:col-span-5">
              <Input value={r.reason} onChange={(e) => editRow(i, { reason: e.target.value })} disabled={!r.included || !r.override.trim()} />
            </Field>
          </div>
        ))}
      </fieldset>

      <div className="space-y-2">
        {charges.map((c, i) => (
          <div key={i} className="grid gap-3 sm:grid-cols-[1fr_10rem_auto] sm:items-end">
            <Field label={`Charge ${i + 1} description`}>
              <Input value={c.description} onChange={(e) => { setCharges(charges.map((x, n) => (n === i ? { ...x, description: e.target.value } : x))); stale(); }} />
            </Field>
            <Field label={`Charge ${i + 1} amount (₹)`}>
              <Input value={c.amount} onChange={(e) => { setCharges(charges.map((x, n) => (n === i ? { ...x, amount: e.target.value } : x))); stale(); }} inputMode="decimal" />
            </Field>
            <button type="button" aria-label={`Remove charge ${i + 1}`} onClick={() => { setCharges(charges.filter((_, n) => n !== i)); stale(); }} className="justify-self-start rounded p-2 text-slate-400 hover:bg-red-50 hover:text-red-600">
              <Trash2 className="h-4 w-4" />
            </button>
          </div>
        ))}
        <Button size="sm" variant="ghost" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => { setCharges([...charges, { description: "", amount: "" }]); stale(); }}>
          Add one-time charge (tooling, fixture…)
        </Button>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Field label="Discount (%)" hint="On goods value"><Input value={discount} onChange={(e) => { setDiscount(e.target.value); stale(); }} inputMode="decimal" /></Field>
        <Field label="Freight (₹)"><Input value={freight} onChange={(e) => { setFreight(e.target.value); stale(); }} inputMode="decimal" /></Field>
        <Field label="Tax (%)" hint="Blank = organisation setting"><Input value={tax} onChange={(e) => { setTax(e.target.value); stale(); }} inputMode="decimal" /></Field>
        <Field label="Valid until" hint="Blank = template or organisation validity"><Input type="date" value={validUntil} onChange={(e) => { setValidUntil(e.target.value); stale(); }} /></Field>
      </div>

      <Field label="Template" hint="Automatic uses this customer's default, then the company default">
        <Select value={templateId} onChange={(e) => { setTemplateId(e.target.value); setTerms(""); stale(); }} placeholder="Automatic" options={options.map((t) => ({ value: t.id, label: `${t.name}${t.customer_id ? " (this customer)" : ""}` }))} />
      </Field>
      <Field label="Terms" hint="Blank = terms from the template or organisation settings"><Textarea value={terms} onChange={(e) => { setTerms(e.target.value); stale(); }} /></Field>

      {problem && <Alert tone="warning">{problem}</Alert>}
      {error ? <ErrorState error={error} /> : null}
      {preview && (
        <div className="rounded-md bg-slate-50 p-3">
          <p className="mb-2 text-xs text-slate-600">Template: {preview.result.template_name} · valid until {preview.result.valid_until}</p>
          <PriceTable totals={preview.result.totals} discountPct={preview.result.pricing.discount_pct} taxPct={preview.result.pricing.tax_pct} />
        </div>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="secondary" onClick={() => void calculate()} loading={calculating} disabled={Boolean(problem)}>Calculate totals</Button>
        <Button onClick={() => preview && onSubmit(preview.input)} disabled={!preview} loading={submitting}>{submitLabel}</Button>
      </div>
    </div>
  );
}
