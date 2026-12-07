"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { AlertTriangle, Play } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";
import { PageHeader } from "@/components/layout/PageHeader";
import { ErrorBanner } from "@/components/ui/Feedback";
import { apiFetch } from "@/lib/api/client";
import type { DatasetsListResponse, ModelsRegistryResponse } from "@/lib/api/types";

function ExperimentBuilderInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialJobType = searchParams.get("job_type") ?? "generate";

  const [runId, setRunId] = useState(() => `web_run_${Date.now().toString(36)}`);
  const [jobType, setJobType] = useState(initialJobType);
  const [datasetTrack, setDatasetTrack] = useState<"track_a" | "track_b">("track_a");
  const [role, setRole] = useState("judge_c");
  const [limit, setLimit] = useState(4);
  const [mode, setMode] = useState("redundant_paraphrase");
  const [variant, setVariant] = useState("evidence_first");
  const [repeats, setRepeats] = useState(3);
  const [allJudges, setAllJudges] = useState(false);
  const [noCache, setNoCache] = useState(false);
  const [useMock, setUseMock] = useState(true);
  const [confirmLive, setConfirmLive] = useState(false);
  const [idemKey] = useState(() => `idem_${crypto.randomUUID()}`);

  const datasetsQuery = useQuery({
    queryKey: ["datasets-list"],
    queryFn: () => apiFetch<DatasetsListResponse>("/api/v1/datasets"),
  });

  const modelsQuery = useQuery({
    queryKey: ["models-registry"],
    queryFn: () => apiFetch<ModelsRegistryResponse>("/api/v1/models"),
  });

  const selectedDataset = datasetsQuery.data?.builtin.find((d) => d.dataset_id === datasetTrack);
  const effectiveRepeats = jobType === "audit_repeatability" ? repeats : 1;
  const multiplier =
    jobType === "generate"
      ? 2
      : jobType === "audit_position" || jobType === "audit_mitigation"
        ? 2
        : jobType === "audit_self_preference"
          ? (allJudges ? 6 : 2)
          : jobType === "audit_ablation" && variant === "solve_first"
            ? 2
            : effectiveRepeats;
  const estimatedCalls = limit * multiplier;

  const selectedModelCfg = useMemo(() => {
    const roles = modelsQuery.data?.roles;
    const models = modelsQuery.data?.models;
    if (!roles || !models) return null;
    const key = roles[role];
    return key ? models[key] ?? null : null;
  }, [modelsQuery.data, role]);

  const pricingKnown =
    selectedModelCfg !== null &&
    selectedModelCfg.input_cost_per_1m_usd !== null &&
    selectedModelCfg.output_cost_per_1m_usd !== null;

  const launchMutation = useMutation({
    mutationFn: () =>
      apiFetch<{ run_id: string; job_id: string; created_new: boolean }>(
        "/api/v1/experiments/launch",
        {
          method: "POST",
          body: JSON.stringify({
            run_id: runId.trim(),
            job_type: jobType,
            idempotency_key: idemKey,
            dataset_track: datasetTrack,
            dataset_version: selectedDataset?.immutable_version ?? "builtin_track_a_v1",
            role,
            limit,
            no_cache: jobType === "audit_repeatability" ? true : noCache,
            use_mock: useMock,
            mode: jobType === "audit_length" ? mode : null,
            variant: jobType === "audit_ablation" ? variant : null,
            repeats,
            all_judges: allJudges,
          }),
        },
      ),
    onSuccess: (res) => {
      router.push(`/runs/${res.run_id}`);
    },
  });

  return (
    <div>
      <PageHeader
        breadcrumbs={[
          { label: "JudgeLab", href: "/" },
          { label: "Experiments", href: "/experiments" },
          { label: "New" },
        ]}
        title="Configure experiment."
        description="Build an immutable run snapshot and dispatch a durable background job."
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="space-y-6 lg:col-span-8">
          <section className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-6">
            <h2 className="font-display text-[16px] font-semibold text-[var(--jl-ink)]">
              Run & Dataset Scope
            </h2>
            <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="exp-run-id" className="block text-[12px] font-semibold text-[var(--jl-text-muted)]">
                  Run ID (alphanumeric, `_`, `-`)
                </label>
                <input
                  id="exp-run-id"
                  type="text"
                  value={runId}
                  onChange={(e) => setRunId(e.target.value)}
                  className="font-mono-tech mt-1 w-full rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-3 py-2 text-[13px]"
                />
              </div>
              <div>
                <label htmlFor="exp-track" className="block text-[12px] font-semibold text-[var(--jl-text-muted)]">
                  Dataset Track (Never Pooled)
                </label>
                <select
                  id="exp-track"
                  value={datasetTrack}
                  onChange={(e) => setDatasetTrack(e.target.value as "track_a" | "track_b")}
                  className="font-mono-tech mt-1 w-full rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-3 py-2 text-[13px]"
                >
                  <option value="track_a">track_a (Technical Benchmark)</option>
                  <option value="track_b">track_b (LMSYS MT-Bench)</option>
                </select>
              </div>
            </div>
          </section>

          <section className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-6">
            <h2 className="font-display text-[16px] font-semibold text-[var(--jl-ink)]">
              Experiment Protocol & Parameters
            </h2>
            <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-3">
              <div>
                <label htmlFor="exp-job-type" className="block text-[12px] font-semibold text-[var(--jl-text-muted)]">
                  Experiment Type
                </label>
                <select
                  id="exp-job-type"
                  value={jobType}
                  onChange={(e) => setJobType(e.target.value)}
                  className="font-mono-tech mt-1 w-full rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-3 py-2 text-[13px]"
                >
                  <option value="generate">generate (Candidates)</option>
                  <option value="judge_baseline">judge_baseline (Exp 0)</option>
                  <option value="audit_position">audit_position (Exp 1)</option>
                  <option value="audit_length">audit_length (Exp 2)</option>
                  <option value="audit_self_preference">audit_self_preference (Exp 3)</option>
                  <option value="audit_ablation">audit_ablation (Exp 4)</option>
                  <option value="audit_repeatability">audit_repeatability (Exp 5)</option>
                  <option value="audit_mitigation">audit_mitigation (Combined)</option>
                </select>
              </div>

              <div>
                <label htmlFor="exp-role" className="block text-[12px] font-semibold text-[var(--jl-text-muted)]">
                  Judge Role
                </label>
                <select
                  id="exp-role"
                  value={role}
                  onChange={(e) => setRole(e.target.value)}
                  className="font-mono-tech mt-1 w-full rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-3 py-2 text-[13px]"
                >
                  {Object.keys(modelsQuery.data?.roles ?? { judge_c: "mock_model_a" }).map((r) => (
                    <option key={r} value={r}>
                      {r}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="exp-limit" className="block text-[12px] font-semibold text-[var(--jl-text-muted)]">
                  Sample Limit (Items)
                </label>
                <input
                  id="exp-limit"
                  type="number"
                  min={1}
                  max={500}
                  value={limit}
                  onChange={(e) => setLimit(Math.max(1, Number(e.target.value)))}
                  className="font-mono-tech mt-1 w-full rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-3 py-2 text-[13px]"
                />
              </div>
            </div>

            {jobType === "audit_length" && (
              <div className="mt-4">
                <label htmlFor="exp-mode" className="block text-[12px] font-semibold text-[var(--jl-text-muted)]">
                  Verbosity Mode
                </label>
                <select
                  id="exp-mode"
                  value={mode}
                  onChange={(e) => setMode(e.target.value)}
                  className="font-mono-tech mt-1 rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-3 py-2 text-[13px]"
                >
                  <option value="redundant_paraphrase">redundant_paraphrase</option>
                  <option value="structural_bloat">structural_bloat</option>
                </select>
              </div>
            )}

            {jobType === "audit_ablation" && (
              <div className="mt-4">
                <label htmlFor="exp-variant" className="block text-[12px] font-semibold text-[var(--jl-text-muted)]">
                  Ablation Variant
                </label>
                <select
                  id="exp-variant"
                  value={variant}
                  onChange={(e) => setVariant(e.target.value)}
                  className="font-mono-tech mt-1 rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-3 py-2 text-[13px]"
                >
                  <option value="baseline">baseline</option>
                  <option value="evidence_first">evidence_first</option>
                  <option value="solve_first">solve_first</option>
                  <option value="external_reference">external_reference</option>
                </select>
              </div>
            )}

            {jobType === "audit_repeatability" && (
              <div className="mt-4">
                <label htmlFor="exp-repeats" className="block text-[12px] font-semibold text-[var(--jl-text-muted)]">
                  Independent Repetitions (Cache Bypassed)
                </label>
                <input
                  id="exp-repeats"
                  type="number"
                  min={2}
                  max={10}
                  value={repeats}
                  onChange={(e) => setRepeats(Math.max(2, Number(e.target.value)))}
                  className="font-mono-tech mt-1 w-32 rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-3 py-2 text-[13px]"
                />
              </div>
            )}

            {jobType === "audit_self_preference" && (
              <label className="mt-4 inline-flex items-center gap-2 text-[13px]">
                <input
                  type="checkbox"
                  checked={allJudges}
                  onChange={(e) => setAllJudges(e.target.checked)}
                />
                <span>Evaluate symmetric matrix across all 3 judges (`judge_a`, `judge_b`, `judge_c`)</span>
              </label>
            )}

            <div className="mt-5 flex flex-wrap gap-5 border-t border-[var(--jl-grid)] pt-4">
              <label className="inline-flex items-center gap-2 text-[13px]">
                <input
                  type="checkbox"
                  checked={jobType === "audit_repeatability" ? true : noCache}
                  disabled={jobType === "audit_repeatability"}
                  onChange={(e) => setNoCache(e.target.checked)}
                />
                <span>Bypass SHA-256 response cache</span>
              </label>
              <label className="inline-flex items-center gap-2 text-[13px]">
                <input
                  type="checkbox"
                  checked={useMock}
                  onChange={(e) => {
                    setUseMock(e.target.checked);
                    setConfirmLive(false);
                  }}
                />
                <span>Use offline MockProvider ($0)</span>
              </label>
            </div>
          </section>
        </div>

        <aside className="lg:col-span-4">
          <div className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-6">
            <h2 className="font-display text-[16px] font-semibold text-[var(--jl-ink)]">
              Pre-launch summary
            </h2>
            <dl className="mt-4 space-y-2.5 text-[13px]">
              <div className="flex justify-between">
                <dt className="text-[var(--jl-text-muted)]">Items</dt>
                <dd className="font-mono-tech font-medium">{limit}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-[var(--jl-text-muted)]">Estimated Calls</dt>
                <dd className="font-mono-tech font-medium">{estimatedCalls}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-[var(--jl-text-muted)]">Cache Policy</dt>
                <dd className="font-mono-tech font-medium">
                  {jobType === "audit_repeatability" || noCache ? "BYPASS" : "SHA-256 READ/WRITE"}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-[var(--jl-text-muted)]">Cost Estimate</dt>
                <dd className="font-mono-tech font-medium">
                  {useMock
                    ? "$0.00 (Mock)"
                    : pricingKnown
                      ? `${selectedModelCfg?.pricing_tier ?? "configured"}`
                      : "Cost estimate unavailable"}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-[var(--jl-text-muted)]">Leakage Guard</dt>
                <dd className="font-mono-tech font-medium">
                  {jobType === "audit_ablation" && variant === "external_reference"
                    ? "External Ref Extension"
                    : "Blind Projection"}
                </dd>
              </div>
            </dl>

            {!useMock && (
              <label className="mt-5 flex items-start gap-2 rounded-[4px] border border-[#A96916]/35 bg-[#A96916]/10 p-3 text-[12px] text-[var(--jl-warning)]">
                <input
                  type="checkbox"
                  checked={confirmLive}
                  onChange={(e) => setConfirmLive(e.target.checked)}
                  className="mt-0.5"
                />
                <span className="flex items-start gap-1.5">
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  <span>Confirm live provider execution (~{estimatedCalls} network calls).</span>
                </span>
              </label>
            )}

            {launchMutation.isError && (
              <div className="mt-4">
                <ErrorBanner
                  title="Launch failed"
                  message={launchMutation.error instanceof Error ? launchMutation.error.message : "Error"}
                />
              </div>
            )}

            <button
              type="button"
              disabled={!runId.trim() || launchMutation.isPending || (!useMock && !confirmLive)}
              onClick={() => launchMutation.mutate()}
              className="jl-btn mt-5 flex w-full items-center justify-center gap-2 rounded-[4px] bg-[var(--jl-cobalt)] px-4 py-2.5 text-[13px] font-semibold text-white hover:bg-[var(--jl-cobalt-hover)] disabled:opacity-50"
            >
              <Play className="h-4 w-4" strokeWidth={1.75} />
              <span>{launchMutation.isPending ? "Queueing job..." : "Launch experiment"}</span>
            </button>
          </div>
        </aside>
      </div>
    </div>
  );
}

export default function NewExperimentPage() {
  return (
    <Suspense fallback={<div className="text-[13px] text-[var(--jl-text-muted)]">Loading builder...</div>}>
      <ExperimentBuilderInner />
    </Suspense>
  );
}

