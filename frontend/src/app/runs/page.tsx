"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Plus } from "lucide-react";
import { DataTable, type ColumnDef } from "@/components/data-display/DataTable";
import { PageHeader } from "@/components/layout/PageHeader";
import { EmptyState, ErrorBanner, SkeletonBlock } from "@/components/ui/Feedback";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiFetch } from "@/lib/api/client";
import type { RunRecord } from "@/lib/api/types";

export default function RunsListPage() {
  const query = useQuery({
    queryKey: ["runs-list"],
    queryFn: () => apiFetch<{ runs: RunRecord[] }>("/api/v1/runs"),
    refetchInterval: 10_000,
  });

  const columns: ColumnDef<RunRecord>[] = [
    {
      key: "run_id",
      header: "Run ID",
      render: (r) => (
        <Link href={`/runs/${r.run_id}`} className="font-mono-tech font-semibold text-[var(--jl-cobalt)] hover:underline">
          {r.run_id}
        </Link>
      ),
    },
    { key: "run_type", header: "Experiment Type", render: (r) => <span className="font-mono-tech text-[12px]">{r.run_type}</span> },
    { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
    {
      key: "created",
      header: "Created (UTC)",
      render: (r) => <span className="font-mono-tech text-[12px] text-[var(--jl-text-muted)]">{r.created_at_utc.slice(0, 19).replace("T", " ")}</span>,
    },
    {
      key: "analytics",
      header: "Actions",
      align: "right",
      render: (r) => (
        <div className="inline-flex items-center gap-3">
          <Link href={`/runs/${r.run_id}/analytics`} className="text-[12px] font-medium text-[var(--jl-text)] hover:underline">
            Analytics
          </Link>
          <Link href={`/runs/${r.run_id}`} className="inline-flex items-center gap-1 text-[12px] font-semibold text-[var(--jl-cobalt)] hover:underline">
            Monitor <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      ),
    },
  ];

  return (
    <div>
      <PageHeader
        breadcrumbs={[{ label: "JudgeLab", href: "/" }, { label: "Runs" }]}
        title="Runs."
        description="Track durable evaluation jobs, usage telemetry, and execution states."
        actions={
          <Link
            href="/experiments/new"
            className="jl-btn inline-flex items-center gap-2 rounded-[4px] bg-[var(--jl-cobalt)] px-4 py-2 text-[13px] font-semibold text-white hover:bg-[var(--jl-cobalt-hover)]"
          >
            <Plus className="h-4 w-4" strokeWidth={2} />
            <span>New experiment</span>
          </Link>
        }
      />

      {query.isError && (
        <div className="mb-6">
          <ErrorBanner
            title="Failed to load runs"
            message={query.error instanceof Error ? query.error.message : "Error"}
            onRetry={() => query.refetch()}
          />
        </div>
      )}

      {query.isLoading ? (
        <SkeletonBlock className="h-56" />
      ) : (query.data?.runs ?? []).length === 0 ? (
        <EmptyState
          title="No runs yet"
          description="Launch an experiment to see durable execution snapshots, SSE events, and telemetry."
          actions={
            <Link
              href="/experiments/new"
              className="jl-btn inline-flex items-center gap-2 rounded-[4px] bg-[var(--jl-cobalt)] px-4 py-2 text-[13px] font-semibold text-white"
            >
              Launch run
            </Link>
          }
        />
      ) : (
        <DataTable columns={columns} rows={query.data?.runs ?? []} rowKey={(r) => r.run_id} />
      )}
    </div>
  );
}

