/** Calls to the backend Decimal engines. The browser never does money arithmetic. */
import type { CostInputs, PieceCostResult } from "../demo/types";
import { apiFetch } from "./api";

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export async function calculatePieceCost(inputs: Partial<CostInputs>): Promise<PieceCostResult> {
  const blanksAsMissing = Object.fromEntries(Object.entries(inputs).map(([k, v]) => [k, v === "" ? null : v]));
  return (await apiFetch<PieceCostResult>("/calculations/piece-cost", json(blanksAsMissing))).data;
}

export interface QuoteTotals {
  line_totals: string[];
  subtotal: string;
  tax_amount: string;
  grand_total: string;
}

export async function calculateQuoteTotals(lines: { description: string; quantity: number; unit_price: string }[], taxPct: string) {
  return (await apiFetch<QuoteTotals>("/calculations/quotation-totals", json({ lines, tax_pct: taxPct }))).data;
}
