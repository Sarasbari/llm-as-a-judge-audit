"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { Play, RotateCcw } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { PageHeader } from "@/components/layout/PageHeader";
import { EmptyState, ErrorBanner, SkeletonBlock } from "@/components/ui/Feedback";
import { MetricTile } from "@/components/ui/MetricTile";
import { apiFetch } from "@/lib/api/client";
import type {
  AnnotationQueueResponse,
  BlindSessionResponse,
  RunRecord,
} from "@/lib/api/types";

export default function AnnotationQueuePage() {
  const router = useRouter();
  const [selectedRunId, setSelectedRunId] = useState("");

  const runsQuery = useQuery({
    queryKey: ["runs-list"],
    queryFn: () => apiFetch<{ runs: RunRecord[] }>("/api/v1/runs"),
  });

  const effectiveRunId = selectedRunId || (runsQuery.data?.runs[0]?.run_id ?? "");

  const queueQuery = useQuery({
    queryKey: ["annotation-queue", effectiveRunId],
    queryFn: () =>
      apiFetch<AnnotationQueueResponse>(
        effectiveRunId
          ? `/api/v1/annotations/queue?run_id=${encodeURIComponent(effectiveRunId)}`
          : "/api/v1/annotations/queue",
      ),
  });

  const startSessionMutation = useMutation({
    mutationFn: ({ itemId, isRegrade }: { itemId: string; isRegrade: boolean }) =>
      apiFetch<BlindSessionResponse>("/api/v1/annotations/sessions", {
        method: "POST",
        body: JSON.stringify({
          run_id: effectiveRunId,
          item_id: itemId,
          is_regrade: isRegrade,
        }),
      }),
    onSuccess: (sess) => {
      router.push(`/annotation/${sess.session_id}`);
    },
  });

  const queue = queueQuery.data;

  return (
    <div>
      <PageHeader
        breadcrumbs={[{ label: "JudgeLab", href: "/" }, { label: "Annotation" }]}
        title="Blind annotation queue."
        description="Grade candidate response pairs without seeing model names, generator roles, or LLM judge verdicts."
      />

      {queueQuery.isError && (
        <div className="mb-6">
          <ErrorBanner
            title="Failed to load annotation queue"
            message={queueQuery.error instanceof Error ? queueQuery.error.message : "Error"}
            onRetry={() => queueQuery.refetch()}
          />
        </div>
      )}

      <div className="mb-6 flex flex-wrap items-end gap-4">
        <div>
          <label htmlFor="ann-run-select" className="block text-[12px] font-semibold text-[var(--jl-text-muted)]">
            Source Run (Candidate Pairs)
          </label>
          <select
            id="ann-run-select"
            value={effectiveRunId}
            onChange={(e) => setSelectedRunId(e.target.value)}
            className="font-mono-tech mt-1 rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] px-3 py-2 text-[13px]"
          >
            {(runsQuery.data?.runs ?? []).length === 0 ? (
              <option value="">No runs available</option>
            ) : (
              (runsQuery.data?.runs ?? []).map((r) => (
                <option key={r.run_id} value={r.run_id}>
                  {r.run_id} ({r.run_type})
                </option>
              ))
            )}
          </select>
        </div>
      </div>

      {queueQuery.isLoading ? (
        <SkeletonBlock className="h-44" />
      ) : (
        <div className="space-y-8">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <MetricTile
              label="Primary Blind Annotations"
              value={String(queue?.primary_count ?? 0)}
              scope="IMMUTABLE"
              context="Initial grading pass"
            />
            <MetricTile
              label="Re-grade Annotations"
              value={String(queue?.regrade_count ?? 0)}
              scope="48H CHECK"
              context="Separate intra-rater consistency log"
            />
            <MetricTile
              label="Intra-Rater Cohen's Kappa"
              value={
                queue?.intra_rater_kappa !== null && queue?.intra_rater_kappa !== undefined
                  ? queue.intra_rater_kappa.toFixed(3)
                  : "N/A"
              }
              scope="CONSISTENCY"
              context="Computed from paired re-grades"
              emphasis="cobalt"
            />
          </div>

          <section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <div className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-5">
              <div className="flex items-center justify-between">
                <h2 className="font-display text-[16px] font-semibold text-[var(--jl-ink)]">
                  Initial grading queue
                </h2>
                <span className="font-mono-tech text-[12px] text-[var(--jl-text-muted)]">
                  {queue?.ungraded_item_ids.length ?? 0} awaiting
                </span>
              </div>

              {(queue?.ungraded_item_ids ?? []).length === 0 ? (
                <div className="mt-4">
                  <EmptyState
                    title="No ungraded pairs in this run"
                    description="Select a run that has generated candidate pairs or launch generation first."
                  />
                </div>
              ) : (
                <div className="mt-4 space-y-2">
                  {(queue?.ungraded_item_ids ?? []).slice(0, 12).map((itemId) => (
                    <div
                      key={itemId}
                      className="flex items-center justify-between rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-3 py-2"
                    >
                      <span className="font-mono-tech text-[13px] font-medium">{itemId}</span>
                      <button
                        type="button"
                        disabled={startSessionMutation.isPending}
                        onClick={() => startSessionMutation.mutate({ itemId, isRegrade: false })}
                        className="jl-btn inline-flex items-center gap-1.5 rounded-[4px] bg-[var(--jl-cobalt)] px-3 py-1 text-[12px] font-semibold text-white hover:bg-[var(--jl-cobalt-hover)]"
                      >
                        <Play className="h-3.5 w-3.5" /> Grade blind
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-5">
              <div className="flex items-center justify-between">
                <h2 className="font-display text-[16px] font-semibold text-[var(--jl-ink)]">
                  Re-grade queue (intra-rater reliability)
                </h2>
                <span className="font-mono-tech text-[12px] text-[var(--jl-text-muted)]">
                  {queue?.regrade_candidate_ids.length ?? 0} eligible
                </span>
              </div>
              <p className="mt-1 text-[12px] text-[var(--jl-text-muted)]">
                Re-grades shuffle presentation order and append separate immutable records (`is_regrade=1`).
              </p>

              {(queue?.regrade_candidate_ids ?? []).length === 0 ? (
                <p className="mt-4 text-[13px] text-[var(--jl-text-muted)]">
                  Complete primary annotations first to unlock re-grade reliability checks.
                </p>
              ) : (
                <div className="mt-4 space-y-2">
                  {(queue?.regrade_candidate_ids ?? []).slice(0, 12).map((itemId) => (
                    <div
                      key={itemId}
                      className="flex items-center justify-between rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-3 py-2"
                    >
                      <span className="font-mono-tech text-[13px] font-medium">{itemId}</span>
                      <button
                        type="button"
                        disabled={startSessionMutation.isPending || !effectiveRunId}
                        onClick={() => startSessionMutation.mutate({ itemId, isRegrade: true })}
                        className="jl-btn inline-flex items-center gap-1.5 rounded-[4px] border border-[var(--jl-ink)] bg-[var(--jl-paper-raised)] px-3 py-1 text-[12px] font-semibold text-[var(--jl-ink)] hover:bg-[#EAE6DC]"
                      >
                        <RotateCcw className="h-3.5 w-3.5" /> Re-grade
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>
        </div>
      )}
    </div>
  );
}

