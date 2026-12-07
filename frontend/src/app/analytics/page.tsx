"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { DataTable, type ColumnDef } from "@/components/data-display/DataTable";
import { PageHeader } from "@/components/layout/PageHeader";
import { EmptyState, ErrorBanner, SkeletonBlock } from "@/components/ui/Feedback";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiFetch } from "@/lib/api/client";
import type { RunRecord } from "@/lib/api/types";

export default function AnalyticsIndexPage() {
  const runsQuery = useQuery({
    queryKey: ["runs-list"],
    queryFn: () => apiFetch<{ runs: RunRecord[] }>("/api/v1/runs"),
  });

  const cols: ColumnDef<RunRecord>[] = [
    {
      key: "run_id",
      header: "Run ID",
      render: (r) => (
        <Link href={`/runs/${r.run_id}/analytics`} className="font-mono-tech font-semibold text-[var(--jl-cobalt)] hover:underline">
          {r.run_id}
        </Link>
      ),
    },
    { key: "run_type", header: "Experiment Type", render: (r) => <span className="font-mono-tech text-[12px]">{r.run_type}</span> },
    { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
    {
      key: "open",
      header: "Analytics",
      align: "right",
      render: (r) => (
        <Link
          href={`/runs/${r.run_id}/analytics`}
          className="inline-flex items-center gap-1 text-[12px] font-semibold text-[var(--jl-cobalt)] hover:underline"
        >
          Inspect metrics <ArrowRight className="h-3.5 w-3.5" />
        </Link>
      ),
    },
  ];

  return (
    <div>
      <PageHeader
        breadcrumbs={[{ label: "JudgeLab", href: "/" }, { label: "Analytics" }]}
        title="Evaluation analytics."
        description="Select a persisted run to inspect agreement, confidence intervals, bias telemetry, and quality gates."
      />

      {runsQuery.isError && (
        <div className="mb-6">
          <ErrorBanner
            title="Failed to load runs"
            message={runsQuery.error instanceof Error ? runsQuery.error.message : "Error"}
          />
        </div>
      )}

      {runsQuery.isLoading ? (
        <SkeletonBlock className="h-48" />
      ) : (runsQuery.data?.runs ?? []).length === 0 ? (
        <EmptyState
          title="No runs available for analytics"
          description="Run an experiment first so JudgeLab can compute agreement, Kappa, and output reliability."
        />
      ) : (
        <DataTable columns={cols} rows={runsQuery.data?.runs ?? []} rowKey={(r) => r.run_id} />
      )}
    </div>
  );
}

