"use client";

import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BarChart3, Download, Pause, Play, Square } from "lucide-react";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { DataTable, type ColumnDef } from "@/components/data-display/DataTable";
import { PageHeader } from "@/components/layout/PageHeader";
import { ErrorBanner, SkeletonBlock } from "@/components/ui/Feedback";
import { MetricTile } from "@/components/ui/MetricTile";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { API_BASE_URL, apiFetch } from "@/lib/api/client";
import type { RunDetailResponse } from "@/lib/api/types";

interface RunEventMsg {
  event_id: number;
  event_type: string;
  payload: Record<string, unknown>;
  created_at_utc: string;
}

interface EvaluationSummaryRow {
  evaluation_id: number;
  item_id: string;
  judge_role: string;
  condition: string;
  presentation_order: string;
  raw_json_valid: boolean;
  pydantic_valid: boolean;
  repair_attempted: boolean;
  proposed_winner: string | null;
  derived_winner: string | null;
}

export default function RunMonitorPage() {
  const params = useParams<{ runId: string }>();
  const runId = params.runId;
  const queryClient = useQueryClient();
  const [events, setEvents] = useState<RunEventMsg[]>([]);
  const [sseState, setSseState] = useState<"connecting" | "live" | "closed">("connecting");

  const runQuery = useQuery({
    queryKey: ["run-detail", runId],
    queryFn: () => apiFetch<RunDetailResponse>(`/api/v1/runs/${runId}`),
    refetchInterval: 4000,
  });

  const evalsQuery = useQuery({
    queryKey: ["run-evaluations", runId],
    queryFn: () => apiFetch<{ evaluations: EvaluationSummaryRow[] }>(`/api/v1/runs/${runId}/evaluations`),
  });

  const jobControlMutation = useMutation({
    mutationFn: ({ jobId, action }: { jobId: string; action: "pause" | "cancel" | "resume" }) =>
      apiFetch(`/api/v1/runs/${runId}/jobs/${jobId}/${action}`, { method: "POST" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["run-detail", runId] });
    },
  });

  useEffect(() => {
    const es = new EventSource(`${API_BASE_URL}/api/v1/runs/${runId}/events`);
    es.onopen = () => setSseState("live");
    const handleEvent = (ev: MessageEvent<string>) => {
      try {
        const parsed = JSON.parse(ev.data) as RunEventMsg;
        setEvents((prev) =>
          prev.some((p) => p.event_id === parsed.event_id) ? prev : [...prev, parsed],
        );
        void queryClient.invalidateQueries({ queryKey: ["run-detail", runId] });
        void queryClient.invalidateQueries({ queryKey: ["run-evaluations", runId] });
      } catch {
        // Ignore malformed SSE lines
      }
    };

    for (const type of [
      "job_queued",
      "job_started",
      "job_completed",
      "job_paused",
      "job_cancelled",
      "job_failed",
      "job_resumed",
    ]) {
      es.addEventListener(type, handleEvent);
    }
    es.onerror = () => {
      setSseState("closed");
      es.close();
    };
    return () => {
      es.close();
    };
  }, [runId, queryClient]);

  const evalCols: ColumnDef<EvaluationSummaryRow>[] = [
    {
      key: "id",
      header: "Eval ID",
      render: (e) => (
        <Link href={`/evaluations/${e.evaluation_id}`} className="font-mono-tech font-semibold text-[var(--jl-cobalt)] hover:underline">
          #{e.evaluation_id}
        </Link>
      ),
    },
    { key: "item", header: "Item", render: (e) => <span className="font-mono-tech text-[12px]">{e.item_id}</span> },
    { key: "cond", header: "Role · Condition", render: (e) => <span className="font-mono-tech text-[12px]">{e.judge_role} · {e.condition} ({e.presentation_order})</span> },
    {
      key: "validity",
      header: "Schema",
      render: (e) => (
        <StatusBadge
          status={e.raw_json_valid && e.pydantic_valid ? "valid" : "fail"}
          label={e.raw_json_valid && e.pydantic_valid ? "First-pass OK" : "Invalid / Repaired"}
        />
      ),
    },
    {
      key: "winners",
      header: "Derived / Proposed",
      render: (e) => <span className="font-mono-tech text-[12px]">{e.derived_winner ?? "NULL"} / {e.proposed_winner ?? "—"}</span>,
    },
  ];

  const run = runQuery.data;

  return (
    <div>
      <PageHeader
        breadcrumbs={[
          { label: "JudgeLab", href: "/" },
          { label: "Runs", href: "/runs" },
          { label: runId },
        ]}
        title={`Run ${runId}.`}
        description="Live durable job status, persisted SSE lifecycle log, and evaluation inspector links."
        actions={
          <div className="flex flex-wrap gap-2">
            <Link
              href={`/runs/${runId}/analytics`}
              className="jl-btn inline-flex items-center gap-2 rounded-[4px] border border-[var(--jl-ink)] bg-[var(--jl-paper-raised)] px-3.5 py-2 text-[13px] font-semibold text-[var(--jl-ink)] hover:bg-[#EAE6DC]"
            >
              <BarChart3 className="h-4 w-4" strokeWidth={1.75} />
              <span>Analytics</span>
            </Link>
            <a
              href={`${API_BASE_URL}/api/v1/runs/${runId}/report/download`}
              className="jl-btn inline-flex items-center gap-2 rounded-[4px] bg-[var(--jl-cobalt)] px-3.5 py-2 text-[13px] font-semibold text-white hover:bg-[var(--jl-cobalt-hover)]"
            >
              <Download className="h-4 w-4" strokeWidth={1.75} />
              <span>Export RESULTS.md</span>
            </a>
          </div>
        }
      />

      {runQuery.isError && (
        <div className="mb-6">
          <ErrorBanner
            title="Failed to load run"
            message={runQuery.error instanceof Error ? runQuery.error.message : "Error"}
            onRetry={() => runQuery.refetch()}
          />
        </div>
      )}

      {runQuery.isLoading || !run ? (
        <SkeletonBlock className="h-56" />
      ) : (
        <div className="space-y-8">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <MetricTile label="Candidate Pairs" value={String(run.candidate_pair_count)} scope={run.status.toUpperCase()} />
            <MetricTile label="Judge Evaluations" value={String(run.judge_evaluation_count)} scope={run.run_type} emphasis="cobalt" />
            <MetricTile
              label="Total Tokens"
              value={String(Math.round(run.usage.total_tokens))}
              scope={`${Math.round(run.usage.network_calls)} CALLS`}
            />
            <MetricTile
              label="Estimated Cost"
              value={run.usage.cost_available ? `$${run.usage.total_cost_usd.toFixed(4)}` : "Unknown"}
              scope={run.usage.cost_available ? "USD" : "PRICING UNSET"}
            />
          </div>

          <section className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-display text-[16px] font-semibold text-[var(--jl-ink)]">
                Durable jobs
              </h2>
              <span className="font-mono-tech text-[11px] text-[var(--jl-text-muted)]">
                SSE stream: {sseState}
              </span>
            </div>

            {run.jobs.length === 0 ? (
              <p className="mt-3 text-[13px] text-[var(--jl-text-muted)]">
                This run was created from CLI; no web_jobs entries attached.
              </p>
            ) : (
              <div className="mt-3 space-y-2.5">
                {run.jobs.map((job) => (
                  <div
                    key={job.job_id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-4 py-3"
                  >
                    <div>
                      <div className="font-mono-tech text-[13px] font-semibold">
                        {job.job_id} · {job.job_type}
                      </div>
                      <div className="font-mono-tech text-[11px] text-[var(--jl-text-muted)]">
                        Attempt {job.attempt_number} · Progress: {job.progress_completed}
                        {job.progress_total !== null ? ` / ${job.progress_total}` : ""}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <StatusBadge status={job.state} />
                      {job.state === "running" && (
                        <>
                          <button
                            type="button"
                            onClick={() => jobControlMutation.mutate({ jobId: job.job_id, action: "pause" })}
                            className="jl-btn inline-flex items-center gap-1 rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] px-2.5 py-1 text-[12px] font-medium"
                          >
                            <Pause className="h-3.5 w-3.5" /> Pause
                          </button>
                          <button
                            type="button"
                            onClick={() => jobControlMutation.mutate({ jobId: job.job_id, action: "cancel" })}
                            className="jl-btn inline-flex items-center gap-1 rounded-[4px] border border-[#B9382D]/40 bg-[var(--jl-paper-raised)] px-2.5 py-1 text-[12px] font-medium text-[var(--jl-danger)]"
                          >
                            <Square className="h-3.5 w-3.5" /> Cancel
                          </button>
                        </>
                      )}
                      {(job.state === "paused" || job.state === "failed") && (
                        <button
                          type="button"
                          onClick={() => jobControlMutation.mutate({ jobId: job.job_id, action: "resume" })}
                          className="jl-btn inline-flex items-center gap-1 rounded-[4px] bg-[var(--jl-cobalt)] px-2.5 py-1 text-[12px] font-semibold text-white"
                        >
                          <Play className="h-3.5 w-3.5" /> Resume
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          {events.length > 0 && (
            <section className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-5">
              <h2 className="font-display mb-3 text-[16px] font-semibold text-[var(--jl-ink)]">
                Event stream
              </h2>
              <div className="font-mono-tech max-h-48 space-y-1 overflow-y-auto rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-ink)] p-3 text-[12px] text-[#E7E2D8]">
                {events.map((ev) => (
                  <div key={ev.event_id}>
                    [{ev.created_at_utc.slice(11, 19)}] #{ev.event_id} {ev.event_type}{" "}
                    {JSON.stringify(ev.payload)}
                  </div>
                ))}
              </div>
            </section>
          )}

          <section>
            <h2 className="font-display mb-3 text-[20px] font-semibold text-[var(--jl-ink)]">
              Evaluations (click ID to inspect)
            </h2>
            <DataTable
              columns={evalCols}
              rows={evalsQuery.data?.evaluations ?? []}
              rowKey={(e) => String(e.evaluation_id)}
              emptyMessage="No judge evaluations persisted for this run yet."
            />
          </section>
        </div>
      )}
    </div>
  );
}

