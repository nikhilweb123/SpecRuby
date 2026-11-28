import { useQuery } from "@tanstack/react-query";

import { ApiError, apiFetch } from "../../lib/api";

export interface ReadinessCheck {
  ok: boolean;
  detail: string;
}

export interface Readiness {
  status: "ready" | "not_ready";
  checks: Record<string, ReadinessCheck>;
}

/** /health/ready returns 503 with a body when a dependency is down; we still want to show that body. */
async function fetchReadiness(): Promise<Readiness> {
  try {
    return (await apiFetch<Readiness>("/health/ready")).data;
  } catch (error) {
    if (error instanceof ApiError && error.status === 503 && error.details) {
      return error.details as Readiness;
    }
    throw error;
  }
}

const LABELS: Record<string, string> = { database: "Database", redis: "Job queue (Redis)", storage: "File storage" };

export function SystemStatusPage() {
  const { data, error, isPending, refetch, isFetching } = useQuery({
    queryKey: ["readiness"],
    queryFn: fetchReadiness,
    refetchInterval: 30_000,
  });

  return (
    <section className="mx-auto max-w-2xl">
      <div className="mb-6 flex items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-navy-900">System status</h1>
          <p className="text-sm text-slate-500">Live readiness of the services SpecRuby depends on.</p>
        </div>
        <button
          type="button"
          onClick={() => void refetch()}
          disabled={isFetching}
          className="rounded-md bg-navy-700 px-4 py-2 text-sm font-medium text-white hover:bg-navy-800 disabled:opacity-60"
        >
          {isFetching ? "Checking…" : "Check again"}
        </button>
      </div>

      {isPending && <p className="text-sm text-slate-500">Checking services…</p>}

      {error && (
        <div role="alert" className="rounded-md border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          {error instanceof ApiError ? error.message : "Unexpected error"}
        </div>
      )}

      {data && (
        <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
          <div
            className={`px-4 py-3 text-sm font-medium ${data.status === "ready" ? "bg-emerald-50 text-emerald-800" : "bg-amber-50 text-amber-900"}`}
          >
            {data.status === "ready" ? "All services operational" : "Some services are unavailable"}
          </div>
          <ul className="divide-y divide-slate-100">
            {Object.entries(data.checks).map(([name, check]) => (
              <li key={name} className="flex items-center justify-between px-4 py-3 text-sm">
                <span className="font-medium text-slate-700">{LABELS[name] ?? name}</span>
                <span className="flex items-center gap-2">
                  <span className="text-slate-500">{check.detail}</span>
                  <span
                    aria-label={check.ok ? "ok" : "failing"}
                    className={`h-2.5 w-2.5 rounded-full ${check.ok ? "bg-emerald-500" : "bg-red-500"}`}
                  />
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
