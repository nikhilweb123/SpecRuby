import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, PlayCircle } from "lucide-react";
import { Link } from "react-router-dom";

import { useAuth, useUser } from "../../app/auth";
import { Badge, EnumBadge, type Tone } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardHeader } from "../../components/ui/Card";
import { Alert, EmptyState, Spinner } from "../../components/ui/States";
import { approveFeasibility, getFeasibility, getPlanning, runFeasibility } from "../../demo/service";
import type { Rfq } from "../../demo/types";
import { analysisApi, mastersApi } from "../../lib/backend";
import { toRuleMachine } from "../../lib/queries";
import { formatDateTime, humanize } from "../../lib/format";
import { useAppMutation } from "../../lib/mutation";

const RESULT_TONES: Record<string, Tone> = { ok: "success", outsourced: "info", no_machine: "danger", envelope: "danger", tolerance: "danger", finish: "warning" };
const VERDICT: Record<string, { tone: "success" | "info" | "warning"; text: string }> = {
  feasible: { tone: "success", text: "Feasible in-house with the current machines." },
  feasible_with_outsourcing: { tone: "info", text: "Feasible, with the listed operations outsourced." },
  not_feasible: { tone: "warning", text: "Not feasible with the current setup. See the recommendations below." },
};
const RECOMMENDATION: Record<string, string> = { none: "—", outsource: "Outsource", invest: "Invest in machine", change_design: "Discuss design change (VA/VE)" };

export function FeasibilityTab({ rfq }: { rfq: Rfq }) {
  const { can } = useAuth();
  const user = useUser();
  const report = useQuery({ queryKey: ["feasibility", rfq.id], queryFn: () => getFeasibility(rfq.id) });
  const planning = useQuery({ queryKey: ["planning", rfq.id], queryFn: () => getPlanning(rfq.id) });
  const run = useAppMutation(async () => runFeasibility(rfq.id, (await analysisApi.get(rfq.id)).characteristics, (await mastersApi.machines.list()).map(toRuleMachine)), { success: (r) => `Feasibility v${r.version}: ${humanize(r.verdict)}` });
  const approve = useAppMutation(() => approveFeasibility(rfq.id, user.full_name), { success: "Feasibility report approved" });

  if (report.isPending || planning.isPending) return <Spinner />;
  const r = report.data;
  const hasPlan = Boolean(planning.data?.plan);

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader
          title="Manufacturing feasibility"
          description="Each planned operation is checked against your machines' capability, envelope and availability; the tightest tolerance and finest finish must be achievable by a planned machine."
          actions={
            <>
              {can("rfq:write") && hasPlan && (
                <Button size="sm" variant={r ? "secondary" : "primary"} icon={<PlayCircle className="h-4 w-4" />} onClick={() => run.mutate(undefined)} loading={run.isPending}>
                  {r ? "Re-run check" : "Run feasibility check"}
                </Button>
              )}
              {r?.status === "draft" && can("engineering:approve") && (
                <Button size="sm" onClick={() => approve.mutate(undefined)} loading={approve.isPending}>Approve</Button>
              )}
            </>
          }
        />
        {!hasPlan ? (
          <EmptyState title="Process plan needed" description="Feasibility is checked per operation, so create the process plan first." action={<Link to="?tab=planning" className="text-sm font-medium text-navy-700 hover:underline">Go to Process & quality</Link>} />
        ) : !r ? (
          <EmptyState title="Not checked yet" description="Run the check once the plan and drawing values are in place." />
        ) : (
          <div className="space-y-4 p-4 sm:p-5">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="font-medium text-slate-900">Version {r.version}</span>
              <span className="text-slate-500">· {formatDateTime(r.created_at)}</span>
              {r.status === "approved" ? <Badge tone="success"><CheckCircle2 className="h-3 w-3" /> Approved by {r.approved_by}</Badge> : <Badge tone="warning">Awaiting engineer approval</Badge>}
            </div>
            <Alert tone={VERDICT[r.verdict]!.tone} title={humanize(r.verdict)}>{VERDICT[r.verdict]!.text}</Alert>
            <div className="-mx-4 relative overflow-x-auto sm:-mx-5">
              <table className="min-w-full divide-y divide-slate-200 text-sm">
                <thead className="bg-slate-50 text-left text-xs font-semibold tracking-wide text-slate-600 uppercase">
                  <tr><th className="px-4 py-2.5 sm:px-5">Check</th><th className="px-4 py-2.5">Result</th><th className="px-4 py-2.5">Capable machines</th><th className="px-4 py-2.5">Reason</th><th className="px-4 py-2.5">Recommendation</th></tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {r.items.map((i) => (
                    <tr key={i.operation}>
                      <td className="px-4 py-3 font-medium whitespace-nowrap text-slate-900 sm:px-5">{i.operation}</td>
                      <td className="px-4 py-3"><EnumBadge value={i.result} tones={RESULT_TONES} /></td>
                      <td className="px-4 py-3 text-xs text-slate-600">{i.machines.join(", ") || "—"}</td>
                      <td className="px-4 py-3 text-xs text-slate-600">{i.reason}</td>
                      <td className="px-4 py-3 text-xs whitespace-nowrap">{RECOMMENDATION[i.recommendation]}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}
