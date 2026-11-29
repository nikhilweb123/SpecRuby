import type { OptionTotals, QuoteTotalsResult } from "../../lib/commercial";
import { formatMoney } from "../../lib/format";

/** One column per price break. The columns are alternatives and are never added together. */
export function PriceTable({ totals, discountPct, taxPct, taxLabel = "GST" }: { totals: QuoteTotalsResult; discountPct: string; taxPct: string; taxLabel?: string }) {
  const options = totals.options;
  const row = (label: string, value: (o: OptionTotals) => string, strong = false) => (
    <tr key={label} className={strong ? "border-t border-slate-300 font-semibold" : undefined}>
      <th scope="row" className="py-1 pr-3 text-left font-normal text-slate-600">{label}</th>
      {options.map((o) => (
        <td key={o.quantity} className="px-3 py-1 text-right whitespace-nowrap tabular-nums">{formatMoney(value(o))}</td>
      ))}
    </tr>
  );
  return (
    <div className="relative overflow-x-auto">
      <table className="min-w-full text-sm">
        <caption className="sr-only">Price summary by quantity</caption>
        <thead>
          <tr className="border-b border-slate-200 text-xs text-slate-500 uppercase">
            <td />
            {options.map((o) => (
              <th key={o.quantity} scope="col" className="px-3 py-1.5 text-right">{o.quantity.toLocaleString("en-IN")} pcs</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {row("Unit price", (o) => o.unit_price)}
          {row("Goods value", (o) => o.goods)}
          {Number(discountPct) > 0 && row(`Discount ${discountPct}%`, (o) => `-${o.discount}`)}
          {totals.charges.map((c, i) => (
            <tr key={i}>
              <th scope="row" className="py-1 pr-3 text-left font-normal text-slate-600">{c.description}</th>
              {options.map((o) => <td key={o.quantity} className="px-3 py-1 text-right whitespace-nowrap tabular-nums">{formatMoney(c.amount)}</td>)}
            </tr>
          ))}
          {Number(options[0]?.freight ?? 0) > 0 && row("Freight", (o) => o.freight)}
          {row("Taxable value", (o) => o.taxable)}
          {row(`${taxLabel} ${taxPct}%`, (o) => o.tax)}
          {row("Total", (o) => o.total, true)}
        </tbody>
      </table>
      {options.length > 1 && <p className="mt-2 text-xs text-slate-500">Each quantity is a separate price option; they are not added together.</p>}
    </div>
  );
}
