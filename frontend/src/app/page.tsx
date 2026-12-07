"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Plus } from "lucide-react";
import { DataTable, type ColumnDef } from "@/components/data-display/DataTable";
import { PageHeader } from "@/components/layout/PageHeader";
import { EmptyState, ErrorBanner, SkeletonBlock } from "@/components/ui/Feedback";
import { MetricTile } from "@/components/ui/MetricTile";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiFetch } from "@/lib/api/client";
import type { DashboardSummary, DatasetsListResponse, RunRecord } from "@/lib/api/types";

const RUN_COLUMNS: ColumnDef<RunRecord>[] = [
  {
    key: "run_id",
    header: "Run ID",
    render: (r) => (
      <Link
        href={`/runs/${r.run_id}`}
        className="font-mono-tech font-medium text-[var(--jl-cobalt)] hover:underline"
      >
        {r.run_id}
      </Link>
    ),
  },
  {
    key: "run_type",
    header: "Experiment Type",
    render: (r) => <span className="font-mono-tech text-[12px]">{r.run_type}</span>,
  },
  {
    key: "status",
    header: "Status",
    render: (r) => <StatusBadge status={r.status} />,
  },
  {
    key: "created_at_utc",
    header: "Created (UTC)",
    render: (r) => (
      <span className="font-mono-tech text-[12px] text-[var(--jl-text-muted)]">
        {r.created_at_utc.slice(0, 19).replace("T", " ")}
      </span>
    ),
  },
  {
    key: "actions",
    header: "Inspect",
    align: "right",
    render: (r) => (
      <Link
        href={`/runs/${r.run_id}`}
        className="inline-flex items-center gap-1 text-[12px] font-semibold text-[var(--jl-cobalt)] hover:underline"
      >
        <span>Open</span>
        <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
      </Link>
    ),
  },
];

export default function OverviewPage() {
  const summaryQuery = useQuery({
    queryKey: ["dashboard-summary"],
    queryFn: () => apiFetch<DashboardSummary>("/api/v1/dashboard/summary"),
  });

  const datasetsQuery = useQuery({
    queryKey: ["datasets-list"],
    queryFn: () => apiFetch<DatasetsListResponse>("/api/v1/datasets"),
  });

  const summary = summaryQuery.data;
  const trackA = datasetsQuery.data?.builtin.find((d) => d.dataset_id === "track_a");
  const trackB = datasetsQuery.data?.builtin.find((d) => d.dataset_id === "track_b");

  return (
    <div>
      <PageHeader
        breadcrumbs={[{ label: "JudgeLab" }, { label: "Overview" }]}
        title="Evaluation, under scrutiny."
        description="Monitor judge reliability, benchmark quality and experiment performance."
        actions={
          <Link
            href="/experiments/new"
            className="jl-btn inline-flex items-center gap-2 rounded-[4px] bg-[var(--jl-cobalt)] px-4 py-2 text-[13px] font-semibold text-white hover:bg-[var(--jl-cobalt-hover)]"
          >
            <Plus className="h-4 w-4" strokeWidth={2} aria-hidden="true" />
            <span>New experiment</span>
          </Link>
        }
      />

      {summaryQuery.isError && (
        <div className="mb-6">
          <ErrorBanner
            title="Unable to reach JudgeLab API"
            message={
              summaryQuery.error instanceof Error
                ? summaryQuery.error.message
                : "Verify FastAPI is running on 127.0.0.1:8000."
            }
            onRetry={() => summaryQuery.refetch()}
          />
        </div>
      )}

      {summaryQuery.isLoading ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <SkeletonBlock className="h-32" />
          <SkeletonBlock className="h-32" />
          <SkeletonBlock className="h-32" />
          <SkeletonBlock className="h-32" />
        </div>
      ) : (
        <section aria-label="Workspace telemetry summary" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <MetricTile
            label="Total Judge Evaluations"
            value={String(summary?.total_evaluations ?? 0)}
            scope="ALL RUNS"
            context="Persisted in SQLite judge_evaluations"
            emphasis="cobalt"
          />
          <MetricTile
            label="Blind Human Annotations"
            value={String(summary?.total_human_annotations ?? 0)}
            scope="TRACK A"
            context="Primary blind grades (re-grades excluded)"
          />
          <MetricTile
            label="Stored Experiment Runs"
            value={String(summary?.total_runs ?? 0)}
            scope="IMMUTABLE"
            context={`${summary?.total_candidates ?? 0} candidate responses saved`}
          />
          <MetricTile
            label="Non-Cached API Calls"
            value={String(summary?.total_network_calls ?? 0)}
            scope="TELEMETRY"
            context={`${summary?.total_items ?? 0} items registered`}
          />
        </section>
      )}

      {/* Strict Track A vs Track B Separation */}
      <section className="mt-8 grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-5">
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-display text-[16px] font-semibold text-[var(--jl-ink)]">
              Track A — Custom Technical Benchmark
            </h2>
            <span className="font-mono-tech rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-2 py-0.5 text-[11px]">
              INDEPENDENT
            </span>
          </div>
          <p className="mt-1.5 text-[13px] text-[var(--jl-text-muted)]">
            {trackA
              ? `${trackA.record_count} validated technical engineering questions (${trackA.immutable_version}).`
              : "Loading Track A benchmark metadata..."}
          </p>
          <div className="mt-4">
            <Link
              href="/datasets/track_a"
              className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-[var(--jl-cobalt)] hover:underline"
            >
              <span>Browse Track A records</span>
              <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            </Link>
          </div>
        </div>

        <div className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-5">
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-display text-[16px] font-semibold text-[var(--jl-ink)]">
              Track B — LMSYS MT-Bench Human Judgments
            </h2>
            <span className="font-mono-tech rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-2 py-0.5 text-[11px]">
              CLUSTERED
            </span>
          </div>
          <p className="mt-1.5 text-[13px] text-[var(--jl-text-muted)]">
            {trackB
              ? `${trackB.record_count} comparisons across ${trackB.unique_questions} unique questions (never pooled with Track A).`
              : "Loading Track B benchmark metadata..."}
          </p>
          <div className="mt-4">
            <Link
              href="/datasets/track_b"
              className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-[var(--jl-cobalt)] hover:underline"
            >
              <span>Browse Track B comparisons</span>
              <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            </Link>
          </div>
        </div>
      </section>

      {/* Recent Runs */}
      <section className="mt-8">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="font-display text-[20px] font-semibold leading-7 text-[var(--jl-ink)]">
            Recent runs
          </h2>
          <Link
            href="/runs"
            className="text-[13px] font-semibold text-[var(--jl-cobalt)] hover:underline"
          >
            View all runs
          </Link>
        </div>

        {summaryQuery.isLoading ? (
          <SkeletonBlock className="h-48" />
        ) : summary && summary.recent_runs.length === 0 ? (
          <EmptyState
            title="No evaluation runs recorded yet"
            description="Launch a candidate generation or judge evaluation run using either mock providers or configured API credentials."
            actions={
              <Link
                href="/experiments/new"
                className="jl-btn inline-flex items-center gap-2 rounded-[4px] bg-[var(--jl-cobalt)] px-4 py-2 text-[13px] font-semibold text-white hover:bg-[var(--jl-cobalt-hover)]"
              >
                <Plus className="h-4 w-4" strokeWidth={2} aria-hidden="true" />
                <span>Create your first run</span>
              </Link>
            }
          />
        ) : (
          <DataTable
            columns={RUN_COLUMNS}
            rows={summary?.recent_runs ?? []}
            rowKey={(r) => r.run_id}
            emptyMessage="No runs recorded yet."
          />
        )}
      </section>
    </div>
  );
}
