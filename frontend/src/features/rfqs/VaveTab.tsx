import { useQuery } from "@tanstack/react-query";
import { Lightbulb } from "lucide-react";
import { useState } from "react";

import { useAuth } from "../../app/auth";
import { Badge, EnumBadge, type Tone } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardHeader } from "../../components/ui/Card";
import { Alert, EmptyState, ErrorState, Spinner } from "../../components/ui/States";
import type { Rfq } from "../../demo/types";
import { type VaveRecord, engineeringApi } from "../../lib/backend";
import { formatDateTime, formatMoney } from "../../lib/format";
import { useAppMutation } from "../../lib/mutation";
import { ApprovalDialog, AssumptionsAndRisks } from "./engineering";

const STATUS_TONES: Record<string, Tone> = { proposed: "warning", accepted: "success", rejected: "neutral" };

function Proposal({ p, canDecide, onDecide }: { p: VaveRecord; canDecide: boolean; onDecide: (d: "accepted" | "rejected") => void }) {
  return (
    <li className="space-y-3 px-4 py-4 sm:px-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-medium text-slate-900">{p.title}</p>
          <p className="text-sm text-slate-600">{p.rationale}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <EnumBadge value={p.status} tones={STATUS_TONES} />
          {p.status === "proposed" && canDecide && (
            <>
              <Button size="sm" variant="secondary" onClick={() => onDecide("rejected")}>Reject</Button>
              <Button size="sm" onClick={() => onDecide("accepted")}>Accept</Button>
            </>
          )}
        </div>
      </div>
      {p.quantified ? (
        <div className="relative overflow-x-auto">
          <table className="min-w-full text-sm">
            <caption className="mb-1 text-left text-xs text-slate-500">Saving = difference of two cost-engine runs on estimate v{p.estimate_version}: as quoted vs with this change</caption>
            <thead className="text-left text-xs text-slate-500"><tr><th className="py-1 pr-4 font-medium">Quantity</th><th className="py-1 pr-4 text-right font-medium">Price now</th><th className="py-1 pr-4 text-right font-medium">With change</th><th className="py-1 text-right font-medium">Saving / pc</th></tr></thead>
            <tbody className="tabular-nums">
              {p.savings.map((s) => (
                <tr key={s.quantity} className="border-t border-slate-100">
                  <td className="py-1.5 pr-4">{s.quantity} pcs</td>
                  <td className="py-1.5 pr-4 text-right">{formatMoney(s.base_price)}</td>
                  <td className="py-1.5 pr-4 text-right">{formatMoney(s.new_price)}</td>
                  <td className="py-1.5 text-right font-medium text-emerald-800">{formatMoney(s.saving)} ({s.saving_pct}%)</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <Badge>Saving not calculated</Badge>
      )}
      <AssumptionsAndRisks assumptions={p.assumptions} risks={p.risks} />
      {p.status !== "proposed" && (
        <p className="text-xs text-slate-500">{p.status === "accepted" ? "Accepted" : "Rejected"} by {p.decided_by_name ?? "—"} · {formatDateTime(p.decided_at)}{p.decision_note && ` · “${p.decision_note}”`}</p>
      )}
    </li>
  );
}

export function VaveTab({ rfq }: { rfq: Rfq }) {
  const { can } = useAuth();
  const list = useQuery({ queryKey: ["vave", rfq.id], queryFn: () => engineeringApi.vave(rfq.id) });
  const [deciding, setDeciding] = useState<{ p: VaveRecord; decision: "accepted" | "rejected" } | null>(null);
  const generate = useAppMutation(() => engineeringApi.generateVave(rfq.id), { success: (rows) => (rows.length ? `${rows.length} proposal(s) found` : "No new proposals: nothing in the drawing, plan or estimate matched a VA/VE rule") });
  const decide = useAppMutation(({ id, decision, note }: { id: string; decision: "accepted" | "rejected"; note: string }) => engineeringApi.decideVave(id, decision, note), { success: (p) => `Proposal ${p.status}` });

  if (list.isPending) return <Spinner />;
  if (list.error) return <ErrorState error={list.error} onRetry={() => void list.refetch()} />;
  const rows = list.data;

  return (
    <Card>
      <CardHeader
        title="Value analysis / value engineering"
        description="Rule checks on the confirmed drawing values, the process plan, your machines and the latest estimate. Each proposal states its assumptions and risks; an engineer accepts or rejects it."
        actions={can("rfq:write") && <Button size="sm" variant={rows.length ? "secondary" : "primary"} icon={<Lightbulb className="h-4 w-4" />} onClick={() => generate.mutate(undefined)} loading={generate.isPending}>{rows.length ? "Re-run review" : "Run VA/VE review"}</Button>}
      />
      {rows.length === 0 ? (
        <EmptyState title="No proposals yet" description="Run the review after the process plan and an estimate exist. Savings are only shown when they can be calculated by the cost engine." />
      ) : (
        <>
          <div className="px-4 pt-4 sm:px-5"><Alert tone="info">Accepting a proposal records the engineering decision. The drawing and the quote only change once the customer agrees.</Alert></div>
          <ul className="divide-y divide-slate-100">{rows.map((p) => <Proposal key={p.id} p={p} canDecide={can("engineering:approve")} onDecide={(decision) => setDeciding({ p, decision })} />)}</ul>
        </>
      )}
      <ApprovalDialog
        open={Boolean(deciding)}
        onClose={() => setDeciding(null)}
        title={deciding?.decision === "accepted" ? `Accept: ${deciding?.p.title}` : `Reject: ${deciding?.p.title}`}
        message={deciding?.decision === "accepted" ? "Record that engineering supports this change; it still needs the customer's agreement." : "Say why the proposal doesn't apply."}
        noteRequired={deciding?.decision === "rejected"}
        confirmLabel={deciding?.decision === "accepted" ? "Accept" : "Reject"}
        loading={decide.isPending}
        onConfirm={(note) => deciding && decide.mutate({ id: deciding.p.id, decision: deciding.decision, note }, { onSettled: () => setDeciding(null) })}
      />
    </Card>
  );
}
