import { useQuery } from "@tanstack/react-query";
import { createColumnHelper } from "@tanstack/react-table";
import { Plus } from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { useAuth } from "../../app/auth";
import { EnumBadge, RFQ_STATUS_TONES } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, PageHeader } from "../../components/ui/Card";
import { DataTable } from "../../components/ui/DataTable";
import { FilterBar, SearchInput, Select } from "../../components/ui/Form";
import { ErrorState, Spinner } from "../../components/ui/States";
import { listCustomers, listRfqs } from "../../demo/service";
import { RFQ_STATUSES, type Rfq } from "../../demo/types";
import { formatDate, humanize } from "../../lib/format";
import { RfqFormModal } from "./RfqForms";

const col = createColumnHelper<Rfq & { customer: string }>();

export function RfqListPage() {
  const { can } = useAuth();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const rfqs = useQuery({ queryKey: ["rfqs"], queryFn: listRfqs });
  const customers = useQuery({ queryKey: ["customers"], queryFn: listCustomers });

  const q = params.get("q") ?? "";
  const status = params.get("status") ?? "";
  const customer = params.get("customer") ?? "";
  const [createOpen, setCreateOpen] = useState(params.get("new") === "1");

  /** Filters live in the URL so a filtered list can be bookmarked and survives navigation. */
  function setParam(key: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    next.delete("new");
    setParams(next, { replace: true });
  }

  const rows = useMemo(() => {
    const names = new Map((customers.data ?? []).map((c) => [c.id, c.name]));
    const needle = q.trim().toLowerCase();
    return (rfqs.data ?? [])
      .map((r) => ({ ...r, customer: names.get(r.customer_id) ?? "—" }))
      .filter((r) => !status || r.status === status)
      .filter((r) => !customer || r.customer_id === customer)
      .filter((r) => !needle || [r.rfq_number, r.part_name, r.part_number, r.customer].some((v) => v.toLowerCase().includes(needle)));
  }, [rfqs.data, customers.data, q, status, customer]);

  const columns = useMemo(
    () => [
      col.accessor("rfq_number", { header: "RFQ", cell: (c) => <span className="font-medium text-navy-800">{c.getValue()}</span> }),
      col.accessor("part_name", {
        header: "Part",
        cell: (c) => (
          <div>
            <p className="font-medium text-slate-900">{c.getValue()}</p>
            <p className="text-xs text-slate-500">
              {c.row.original.part_number} · Rev {c.row.original.part_revision}
            </p>
          </div>
        ),
      }),
      col.accessor("customer", { header: "Customer" }),
      col.accessor("quantities", { header: "Qty", enableSorting: false, cell: (c) => c.getValue().map((n) => n.toLocaleString("en-IN")).join(" / ") }),
      col.accessor("due_date", { header: "Due", cell: (c) => formatDate(c.getValue()) }),
      col.accessor("status", { header: "Status", cell: (c) => <EnumBadge value={c.getValue()} tones={RFQ_STATUS_TONES} /> }),
    ],
    [],
  );

  return (
    <>
      <PageHeader
        title="RFQs"
        description="Customer enquiries from drawing receipt to quotation."
        actions={can("rfq:write") && <Button icon={<Plus className="h-4 w-4" />} onClick={() => setCreateOpen(true)}>New RFQ</Button>}
      />
      <FilterBar>
        <SearchInput value={q} onChange={(v) => setParam("q", v)} placeholder="Search RFQ, part, customer…" label="Search RFQs" />
        <Select
          aria-label="Filter by status"
          className="sm:w-44"
          value={status}
          onChange={(e) => setParam("status", e.target.value)}
          placeholder="All statuses"
          options={RFQ_STATUSES.map((s) => ({ value: s, label: humanize(s) }))}
        />
        <Select
          aria-label="Filter by customer"
          className="sm:w-56"
          value={customer}
          onChange={(e) => setParam("customer", e.target.value)}
          placeholder="All customers"
          options={(customers.data ?? []).map((c) => ({ value: c.id, label: c.name }))}
        />
        {(q || status || customer) && (
          <Button variant="ghost" size="sm" onClick={() => setParams({}, { replace: true })}>
            Clear filters
          </Button>
        )}
      </FilterBar>
      <Card>
        {rfqs.isPending ? (
          <Spinner />
        ) : rfqs.error ? (
          <div className="p-4"><ErrorState error={rfqs.error} onRetry={() => void rfqs.refetch()} /></div>
        ) : (
          <DataTable
            data={rows}
            columns={columns}
            caption="RFQs"
            onRowClick={(r) => navigate(`/rfqs/${r.id}`)}
            emptyTitle={rfqs.data.length ? "No RFQs match these filters" : "No RFQs yet"}
            emptyDescription={rfqs.data.length ? "Try clearing the filters." : "Create an RFQ when a customer sends you a drawing."}
            emptyAction={!rfqs.data.length && can("rfq:write") ? <Button onClick={() => setCreateOpen(true)}>New RFQ</Button> : undefined}
          />
        )}
      </Card>
      <RfqFormModal
        open={createOpen}
        onClose={() => {
          setCreateOpen(false);
          if (params.get("new")) setParam("new", "");
        }}
        onSaved={(r) => navigate(`/rfqs/${r.id}`)}
      />
    </>
  );
}
