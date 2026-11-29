import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";

import { useAuth } from "../../app/auth";
import { EnumBadge, QUOTE_STATUS_TONES } from "../../components/ui/Badge";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { Alert, EmptyState, ErrorState, Spinner } from "../../components/ui/States";
import type { Rfq } from "../../demo/types";
import { estimateApi } from "../../lib/backend";
import { type QuotationInput, quotationApi } from "../../lib/commercial";
import { formatDate, formatMoney } from "../../lib/format";
import { useAppMutation } from "../../lib/mutation";
import { QuotationForm } from "./QuotationForm";

export function QuotationTab({ rfq }: { rfq: Rfq }) {
  const { can } = useAuth();
  const navigate = useNavigate();
  const quotes = useQuery({ queryKey: ["quotations", rfq.id], queryFn: () => quotationApi.list({ rfq_id: rfq.id }) });
  const estimates = useQuery({ queryKey: ["estimates", rfq.id], queryFn: () => estimateApi.list(rfq.id) });
  const create = useAppMutation((input: QuotationInput) => quotationApi.create(rfq.id, input), {
    success: (q) => `${q.quote_number} created as draft`,
    onSuccess: (q) => navigate(`/quotations/${q.id}`),
  });

  if (quotes.isPending || estimates.isPending) return <Spinner />;
  if (quotes.error) return <ErrorState error={quotes.error} />;
  if (estimates.error) return <ErrorState error={estimates.error} />;
  const approved = estimates.data.find((e) => e.status === "approved");
  const closed = rfq.status === "won" || rfq.status === "cancelled";

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader title="Quotations for this RFQ" />
        {quotes.data.length === 0 ? (
          <EmptyState title="No quotations yet" />
        ) : (
          <ul className="divide-y divide-slate-100">
            {quotes.data.map((q) => (
              <li key={q.id}>
                <Link to={`/quotations/${q.id}`} className="flex flex-wrap items-center gap-3 px-4 py-3 hover:bg-slate-50 sm:px-5">
                  <span className="text-sm font-medium text-navy-800">{q.quote_number} R{q.revision}</span>
                  <EnumBadge value={q.status} tones={QUOTE_STATUS_TONES} />
                  <span className="text-sm tabular-nums">{formatMoney(q.headline_total)}</span>
                  <span className="text-xs text-slate-500">valid until {formatDate(q.valid_until)}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>

      {can("quote:write") && !closed && (
        <Card>
          <CardHeader title="Create quotation" description="Prices come from the approved estimate. Totals and tax are calculated on the server." />
          <CardBody>
            {!approved ? (
              <Alert tone="info" title="Approved estimate required">
                An engineer must approve a cost estimate before a quotation can be prepared. <Link to="?tab=costing" className="font-medium underline">Go to Costing</Link>
              </Alert>
            ) : (
              <div className="space-y-4">
                <p className="text-sm text-slate-600">Based on estimate v{approved.version}, approved by {approved.approved_by_name}.</p>
                <QuotationForm key={approved.id} rfqId={rfq.id} customerId={rfq.customer_id} estimate={approved} submitLabel="Create draft quotation" submitting={create.isPending} onSubmit={(input) => create.mutate(input)} />
              </div>
            )}
          </CardBody>
        </Card>
      )}
    </div>
  );
}
