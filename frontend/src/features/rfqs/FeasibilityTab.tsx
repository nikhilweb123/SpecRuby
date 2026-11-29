import { useQuery } from "@tanstack/react-query";
import { PlayCircle } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { useAuth } from "../../app/auth";
import { EnumBadge, type Tone } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardHeader, DescriptionList } from "../../components/ui/Card";
import { Alert, EmptyState, ErrorState, Spinner } from "../../components/ui/States";
import type { Rfq } from "../../demo/types";
import { type FeasibilityRecord, currentDoc, engineeringApi } from "../../lib/backend";
import { formatDateTime, humanize } from "../../lib/format";
import { useAppMutation } from "../../lib/mutation";
import { ApprovalDialog, AssumptionsAndRisks, DocStatusBadge } from "./engineering";

const RESULT_TONES: Record<string, Tone> = { ok: "success", outsourced: "info", no_machine: "danger", envelope: "danger", tolerance: "danger", finish: "warning" };
const VERDICT: Record<FeasibilityRecord["verdict"], { tone: "success" | "info" | "warning"; text: string }> = {
  feasible: { tone: "success", text: "Feasible in-house with the current machines." },
  feasible_with_outsourcing: { tone: "info", text: "Feasible, with the listed operations outsourced." },
  not_feasible: { tone: "warning", text: "Not feasible with the current setup. See the recommendations below." },
};
const RECOMMENDATION: Record<string, string> = { none: "—", outsource: "Outsource", invest: "Invest in a machine", change_design: "Discuss a design change (VA/VE)" };

function Requirements({ r }: { r: FeasibilityRecord }) {
  const q = r.requirements;
  const traced = (t: typeof q.tightest_band_mm, unit: string) => (t ? `${t.value} ${unit} (${t.source})` : "Not confirmed: not checked");
  return (
    <DescriptionList
      items={[
        { label: "Tightest tolerance band", value: traced(q.tightest_band_mm, "mm") },
        { label: "Finest surface finish", value: q.finest_ra_um ? `Ra ${q.finest_ra_um.value} µm (${q.finest_ra_um.source})` : "Not confirmed: not checked" },
        { label: "Largest diameter", value: traced(q.max_diameter_mm, "mm") },
        { label: "Overall size", value: q.envelope_mm ? `${q.envelope_mm.join(" × ")} mm` : "Not confirmed: not checked" },
        { label: "Drawing values used", value: `${r.characteristic_ids.length} engineer-confirmed` },
        { label: "Machines checked", value: `${r.machines.length} (capabilities as of ${formatDateTime(r.created_at)})` },
      ]}
    />
  );
}

export function FeasibilityTab({ rfq }: { rfq: Rfq }) {
  const { can } = useAuth();
  const reports = useQuery({ queryKey: ["feasibility", rfq.id], queryFn: () => engineeringApi.feasibility(rfq.id) });
  const plans = useQuery({ queryKey: ["plans", rfq.id], queryFn: () => engineeringApi.plans(rfq.id) });
  const [approving, setApproving] = useState(false);
  const r = currentDoc(reports.data);
  const run = useAppMutation(() => engineeringApi.runFeasibility(rfq.id), { success: (x) => `Feasibility v${x.version}: ${humanize(x.verdict)}` });
  const approve = useAppMutation((note: string) => engineeringApi.approveFeasibility(r!.id, note), { success: "Feasibility report approved" });

  if (reports.isPending || plans.isPending) return <Spinner />;
  if (reports.error) return <ErrorState error={reports.error} onRetry={() => void reports.refetch()} />;
  const plan = currentDoc(plans.data);

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader
          title="Manufacturing feasibility"
          description="Each planned operation is checked on the server against your machines' operations, availability and envelope; the tightest confirmed tolerance and finest finish must be achievable by a planned machine."
          actions={
            <>
              {can("rfq:write") && plan && (
                <Button size="sm" variant={r ? "secondary" : "primary"} icon={<PlayCircle className="h-4 w-4" />} onClick={() => run.mutate(undefined)} loading={run.isPending}>
                  {r ? "Re-run check" : "Run feasibility check"}
                </Button>
              )}
              {r?.status === "draft" && r.is_current && can("engineering:approve") && <Button size="sm" onClick={() => setApproving(true)}>Approve</Button>}
            </>
          }
        />
        {!plan ? (
          <EmptyState title="Process plan needed" description="Feasibility is checked per operation, so create the process plan first." action={<Link to="?tab=planning" className="text-sm font-medium text-navy-700 hover:underline">Go to Process & quality</Link>} />
        ) : !r ? (
          <EmptyState title="Not checked yet" description="Run the check once the plan and the reviewed drawing values are in place." />
        ) : (
          <div className="space-y-4 p-4 sm:p-5">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="font-medium text-slate-900">Version {r.version}</span>
              <span className="text-slate-500">· plan v{r.plan_version} · {formatDateTime(r.created_at)} · {r.engine_version}</span>
              <DocStatusBadge doc={r} />
            </div>
            {!r.is_current && <Alert tone="warning" title="Out of date">The process plan, drawing values or machines changed after this check. Re-run the check.</Alert>}
            <Alert tone={VERDICT[r.verdict].tone} title={humanize(r.verdict)}>{VERDICT[r.verdict].text}{r.approval_note && <span className="mt-1 block">Engineer's note: {r.approval_note}</span>}</Alert>
            <div className="-mx-4 relative overflow-x-auto sm:-mx-5">
              <table className="min-w-full divide-y divide-slate-200 text-sm">
                <thead className="bg-slate-50 text-left text-xs font-semibold tracking-wide text-slate-600 uppercase">
                  <tr><th className="px-4 py-2.5 sm:px-5">Check</th><th className="px-4 py-2.5">Result</th><th className="px-4 py-2.5">Capable machines</th><th className="px-4 py-2.5">Reason</th><th className="px-4 py-2.5">Recommendation</th></tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {r.items.map((i) => (
                    <tr key={i.check}>
                      <td className="px-4 py-3 font-medium whitespace-nowrap text-slate-900 sm:px-5">{i.check}</td>
                      <td className="px-4 py-3"><EnumBadge value={i.result} tones={RESULT_TONES} /></td>
                      <td className="px-4 py-3 text-xs text-slate-600">{i.machines.join(", ") || "—"}</td>
                      <td className="min-w-56 px-4 py-3 text-xs text-slate-600">{i.reason}</td>
                      <td className="px-4 py-3 text-xs whitespace-nowrap">{RECOMMENDATION[i.recommendation]}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <section aria-labelledby="req-h">
              <h3 id="req-h" className="mb-2 text-sm font-semibold text-slate-900">Requirements from the drawing</h3>
              <Requirements r={r} />
            </section>
            <AssumptionsAndRisks assumptions={r.assumptions} risks={r.risks} />
          </div>
        )}
      </Card>
      <ApprovalDialog
        open={approving}
        onClose={() => setApproving(false)}
        title={`Approve feasibility v${r?.version}`}
        message={r?.verdict === "not_feasible" ? "This report says not feasible. Record the agreed action (outsource, invest or a design change) to approve it." : "Approving confirms the engineering review of this report."}
        noteRequired={r?.verdict === "not_feasible"}
        loading={approve.isPending}
        onConfirm={(note) => approve.mutate(note, { onSettled: () => setApproving(false) })}
      />
    </div>
  );
}
