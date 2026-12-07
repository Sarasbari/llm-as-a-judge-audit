"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Plus } from "lucide-react";
import { useState } from "react";
import { DataTable, type ColumnDef } from "@/components/data-display/DataTable";
import { PageHeader } from "@/components/layout/PageHeader";
import { EmptyState, ErrorBanner, SkeletonBlock } from "@/components/ui/Feedback";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiFetch } from "@/lib/api/client";
import type { RunRecord } from "@/lib/api/types";

interface CatalogItem {
  job_type: string;
  label: string;
  description: string;
  requires_candidates: boolean;
}

export default function ExperimentsPage() {
  const [typeFilter, setTypeFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");

  const catalogQuery = useQuery({
    queryKey: ["experiments-catalog"],
    queryFn: () => apiFetch<{ job_types: CatalogItem[] }>("/api/v1/experiments/catalog"),
  });

  const runsQuery = useQuery({
    queryKey: ["runs-list"],
    queryFn: () => apiFetch<{ runs: RunRecord[] }>("/api/v1/runs"),
  });

  const filteredRuns = (runsQuery.data?.runs ?? []).filter((r) => {
    if (typeFilter && r.run_type !== typeFilter) return false;
    if (statusFilter && r.status !== statusFilter) return false;
    return true;
  });

  const runCols: ColumnDef<RunRecord>[] = [
    {
      key: "run_id",
      header: "Run ID",
      render: (r) => (
        <Link href={`/runs/${r.run_id}`} className="font-mono-tech font-semibold text-[var(--jl-cobalt)] hover:underline">
          {r.run_id}
        </Link>
      ),
    },
    { key: "run_type", header: "Experiment", render: (r) => <span className="font-mono-tech text-[12px]">{r.run_type}</span> },
    { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
    {
      key: "created",
      header: "Created (UTC)",
      render: (r) => <span className="font-mono-tech text-[12px] text-[var(--jl-text-muted)]">{r.created_at_utc.slice(0, 19).replace("T", " ")}</span>,
    },
    {
      key: "actions",
      header: "Monitor",
      align: "right",
      render: (r) => (
        <Link
          href={`/runs/${r.run_id}`}
          className="inline-flex items-center gap-1 text-[12px] font-semibold text-[var(--jl-cobalt)] hover:underline"
        >
          Open <ArrowRight className="h-3.5 w-3.5" />
        </Link>
      ),
    },
  ];

  return (
    <div>
      <PageHeader
        breadcrumbs={[{ label: "JudgeLab", href: "/" }, { label: "Experiments" }]}
        title="Experiments."
        description="Browse supported bias audits and launch reproducible evaluation runs."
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

      {catalogQuery.isError && (
        <div className="mb-6">
          <ErrorBanner
            title="Failed to load catalog"
            message={catalogQuery.error instanceof Error ? catalogQuery.error.message : "Error"}
          />
        </div>
      )}

      <section className="mb-8">
        <h2 className="font-display mb-3 text-[20px] font-semibold text-[var(--jl-ink)]">
          Supported experiment protocols
        </h2>
        {catalogQuery.isLoading ? (
          <SkeletonBlock className="h-40" />
        ) : (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4">
            {(catalogQuery.data?.job_types ?? []).map((item) => (
              <Link
                key={item.job_type}
                href={`/experiments/new?job_type=${item.job_type}`}
                className="jl-btn rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-4 hover:border-[var(--jl-cobalt)]"
              >
                <div className="font-mono-tech text-[11px] font-medium text-[var(--jl-cobalt)]">
                  {item.job_type}
                </div>
                <div className="font-display mt-1 text-[15px] font-semibold text-[var(--jl-ink)]">
                  {item.label}
                </div>
                <p className="mt-1.5 text-[12px] leading-4 text-[var(--jl-text-muted)]">
                  {item.description}
                </p>
              </Link>
            ))}
          </div>
        )}
      </section>

      <section>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <h2 className="font-display text-[20px] font-semibold text-[var(--jl-ink)]">
            Experiment runs
          </h2>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Filter by experiment type"
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value)}
              className="rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] px-3 py-1.5 text-[12px]"
            >
              <option value="">All types</option>
              {(catalogQuery.data?.job_types ?? []).map((t) => (
                <option key={t.job_type} value={t.job_type}>
                  {t.job_type}
                </option>
              ))}
            </select>
            <select
              aria-label="Filter by status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] px-3 py-1.5 text-[12px]"
            >
              <option value="">All statuses</option>
              <option value="running">running</option>
              <option value="completed">completed</option>
              <option value="failed">failed</option>
            </select>
          </div>
        </div>

        {runsQuery.isLoading ? (
          <SkeletonBlock className="h-44" />
        ) : filteredRuns.length === 0 ? (
          <EmptyState
            title="No matching experiment runs"
            description="Create a new experiment run to generate candidate pairs or audit judge reliability."
            actions={
              <Link
                href="/experiments/new"
                className="jl-btn inline-flex items-center gap-2 rounded-[4px] bg-[var(--jl-cobalt)] px-4 py-2 text-[13px] font-semibold text-white"
              >
                New experiment
              </Link>
            }
          />
        ) : (
          <DataTable columns={runCols} rows={filteredRuns} rowKey={(r) => r.run_id} />
        )}
      </section>
    </div>
  );
}

