"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";
import { DataTable, type ColumnDef } from "@/components/data-display/DataTable";
import { PageHeader } from "@/components/layout/PageHeader";
import { ErrorBanner, SkeletonBlock } from "@/components/ui/Feedback";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiFetch } from "@/lib/api/client";

interface ModelCallRow {
  id: number;
  purpose: string;
  provider: string;
  model_id: string;
  attempt_number: number;
  cache_hit: number;
  status: string;
  status_code: number | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  latency_ms: number;
  estimated_cost_usd: number | null;
  cost_known: number;
  error_message: string | null;
}

interface EvaluationDetailResponse {
  evaluation_id: number;
  run_id: string;
  item_id: string;
  judge_role: string;
  condition: string;
  presentation_order: string;
  raw_output: string;
  raw_json_valid: boolean;
  pydantic_valid: boolean;
  repair_attempted: boolean;
  repair_succeeded: boolean;
  scores: Record<string, Record<string, unknown>> | null;
  proposed_winner: string | null;
  derived_winner: string | null;
  created_at_utc: string;
  item: { track: string; payload: { question?: string } } | null;
  human_annotation: {
    annotation_id: string;
    derived_winner: string;
    justification: string;
  } | null;
  model_calls: ModelCallRow[];
}

export default function FailureInspectorPage() {
  const params = useParams<{ evaluationId: string }>();
  const evaluationId = params.evaluationId;
  const [showRaw, setShowRaw] = useState(false);

  const query = useQuery({
    queryKey: ["evaluation-detail", evaluationId],
    queryFn: () =>
      apiFetch<EvaluationDetailResponse>(`/api/v1/evaluations/${evaluationId}`),
  });

  const ev = query.data;

  const callCols: ColumnDef<ModelCallRow>[] = [
    { key: "id", header: "Attempt", render: (c) => <span className="font-mono-tech">#{c.attempt_number} ({c.cache_hit ? "cache" : "net"})</span> },
    { key: "purpose", header: "Purpose", render: (c) => <span className="font-mono-tech text-[12px]">{c.purpose}</span> },
    { key: "status", header: "Status", render: (c) => <StatusBadge status={c.status === "success" || c.status === "cache_hit" ? "pass" : "fail"} label={`${c.status}${c.status_code ? ` (${c.status_code})` : ""}`} /> },
    { key: "tokens", header: "Tokens", align: "right", render: (c) => <span className="font-mono-tech text-[12px]">{c.prompt_tokens ?? "—"} / {c.completion_tokens ?? "—"}</span> },
    { key: "latency", header: "Latency", align: "right", render: (c) => <span className="font-mono-tech text-[12px]">{c.latency_ms.toFixed(1)} ms</span> },
  ];

  return (
    <div>
      <PageHeader
        breadcrumbs={[
          { label: "JudgeLab", href: "/" },
          { label: "Runs", href: "/runs" },
          ...(ev ? [{ label: ev.run_id, href: `/runs/${ev.run_id}` }] : []),
          { label: `Evaluation #${evaluationId}` },
        ]}
        title={`Evaluation #${evaluationId}.`}
        description="Inspect authoritative Python winner derivation, raw model output, schema validity, and provider telemetry."
      />

      {query.isError && (
        <ErrorBanner
          title="Failed to load evaluation"
          message={query.error instanceof Error ? query.error.message : "Error"}
        />
      )}

      {query.isLoading || !ev ? (
        !query.isError && <SkeletonBlock className="h-64" />
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            <div className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-5">
              <div className="text-[12px] font-semibold text-[var(--jl-text-muted)]">
                Application-Derived Winner (Authoritative)
              </div>
              <div className="font-display mt-2 text-[28px] font-semibold text-[var(--jl-cobalt)]">
                {ev.derived_winner ?? "INVALID"}
              </div>
              <div className="font-mono-tech mt-1 text-[11px] text-[var(--jl-text-muted)]">
                Order: {ev.presentation_order} · Condition: {ev.condition}
              </div>
            </div>

            <div className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-5">
              <div className="text-[12px] font-semibold text-[var(--jl-text-muted)]">
                Judge-Proposed Winner (Audited Separately)
              </div>
              <div className="font-display mt-2 text-[28px] font-semibold text-[var(--jl-ink)]">
                {ev.proposed_winner ?? "NONE"}
              </div>
              <div className="mt-1">
                {ev.derived_winner && ev.proposed_winner && ev.derived_winner !== ev.proposed_winner ? (
                  <StatusBadge status="contradiction" label="Contradicted Rubric Scores" />
                ) : (
                  <StatusBadge status="valid" label="Consistent with Scores" />
                )}
              </div>
            </div>

            <div className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-5">
              <div className="text-[12px] font-semibold text-[var(--jl-text-muted)]">
                Blind Human Reference Label
              </div>
              <div className="font-display mt-2 text-[28px] font-semibold text-[var(--jl-ink)]">
                {ev.human_annotation?.derived_winner ?? "UNGRADED"}
              </div>
              <div className="mt-1 text-[12px] text-[var(--jl-text-muted)]">
                {ev.human_annotation?.justification ?? "No primary human annotation recorded yet."}
              </div>
            </div>
          </div>

          <section className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="font-display text-[16px] font-semibold text-[var(--jl-ink)]">
                  Output & Schema Validity
                </h2>
                <div className="font-mono-tech mt-1 text-[12px] text-[var(--jl-text-muted)]">
                  Item: {ev.item_id} · Role: {ev.judge_role} · raw_json_valid={String(ev.raw_json_valid)} · pydantic_valid={String(ev.pydantic_valid)} · repair_attempted={String(ev.repair_attempted)} · repair_succeeded={String(ev.repair_succeeded)}
                </div>
              </div>
              <button
                type="button"
                onClick={() => setShowRaw((s) => !s)}
                className="jl-btn rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-3 py-1.5 text-[12px] font-semibold hover:bg-[#EAE6DC]"
              >
                {showRaw ? "Hide raw output" : "Inspect raw output"}
              </button>
            </div>

            {ev.item?.payload?.question && (
              <p className="mt-3 rounded-[4px] border border-[var(--jl-grid)] bg-[var(--jl-paper)] p-3 text-[13px]">
                <strong>Question:</strong> {ev.item.payload.question}
              </p>
            )}

            {showRaw && (
              <pre className="font-mono-tech mt-3 max-h-64 overflow-auto rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-ink)] p-3 text-[12px] text-[#E7E2D8]">
                {ev.raw_output}
              </pre>
            )}
          </section>

          <section>
            <div className="mb-3 flex items-center justify-between">
              <h2 className="font-display text-[16px] font-semibold text-[var(--jl-ink)]">
                Linked model_calls telemetry
              </h2>
              <Link href={`/runs/${ev.run_id}`} className="text-[12px] font-semibold text-[var(--jl-cobalt)] hover:underline">
                Back to run {ev.run_id}
              </Link>
            </div>
            <DataTable columns={callCols} rows={ev.model_calls} rowKey={(c) => String(c.id)} />
          </section>
        </div>
      )}
    </div>
  );
}

