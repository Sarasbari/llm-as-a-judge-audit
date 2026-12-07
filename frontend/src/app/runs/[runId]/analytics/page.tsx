"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { Download, ShieldCheck } from "lucide-react";
import { useParams } from "next/navigation";
import { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { PageHeader } from "@/components/layout/PageHeader";
import { ErrorBanner, SkeletonBlock } from "@/components/ui/Feedback";
import { MetricTile } from "@/components/ui/MetricTile";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { API_BASE_URL, apiFetch } from "@/lib/api/client";

interface AnalyticsResponse {
  run_id: string;
  role: string;
  reliability: {
    total: number;
    first_pass_valid_rate: number;
    repair_attempt_rate: number;
    repair_success_rate: number;
    contradiction_rate: number;
    label_distribution: Record<string, number>;
  };
  usage: {
    network_calls: number;
    total_tokens: number;
    total_cost_usd: number;
    cost_available: boolean;
  };
  role_usage: Record<
    string,
    {
      network_calls: number;
      total_tokens: number;
      total_cost_usd: number | null;
      cost_available: boolean;
      median_latency_ms: number | null;
      p95_latency_ms: number | null;
    }
  >;
  agreement_track_a: {
    sample_size: number;
    raw_agreement: number;
    wilson_ci95: [number, number];
    cohens_kappa: number;
  } | null;
}

interface GateResponse {
  status: "PASS" | "FAIL" | "INCONCLUSIVE";
  reasons: string[];
  sample_count: number;
}

export default function RunAnalyticsPage() {
  const params = useParams<{ runId: string }>();
  const runId = params.runId;
  const [role, setRole] = useState("judge_c");
  const [minSamples, setMinSamples] = useState(20);
  const [scientific, setScientific] = useState(false);

  const analyticsQuery = useQuery({
    queryKey: ["run-analytics", runId, role],
    queryFn: () =>
      apiFetch<AnalyticsResponse>(
        `/api/v1/runs/${runId}/analytics?role=${encodeURIComponent(role)}`,
      ),
  });

  const gateMutation = useMutation({
    mutationFn: () =>
      apiFetch<GateResponse>(`/api/v1/runs/${runId}/gate`, {
        method: "POST",
        body: JSON.stringify({
          role,
          min_samples: minSamples,
          min_first_pass: 0.85,
          scientific,
        }),
      }),
  });

  const data = analyticsQuery.data;
  const distData = Object.entries(data?.reliability.label_distribution ?? {}).map(
    ([label, count]) => ({ label, count }),
  );

  return (
    <div>
      <PageHeader
        breadcrumbs={[
          { label: "JudgeLab", href: "/" },
          { label: "Runs", href: "/runs" },
          { label: runId, href: `/runs/${runId}` },
          { label: "Analytics" },
        ]}
        title={`Analytics · ${runId}.`}
        description="Track-separated agreement, Wilson confidence intervals, schema reliability, and cost telemetry."
        actions={
          <a
            href={`${API_BASE_URL}/api/v1/runs/${runId}/report/download`}
            className="jl-btn inline-flex items-center gap-2 rounded-[4px] bg-[var(--jl-cobalt)] px-3.5 py-2 text-[13px] font-semibold text-white hover:bg-[var(--jl-cobalt-hover)]"
          >
            <Download className="h-4 w-4" strokeWidth={1.75} />
            <span>Export RESULTS.md</span>
          </a>
        }
      />

      <div className="mb-6 flex flex-wrap items-end gap-4">
        <div>
          <label htmlFor="analytics-role" className="block text-[12px] font-semibold text-[var(--jl-text-muted)]">
            Judge Role
          </label>
          <select
            id="analytics-role"
            value={role}
            onChange={(e) => setRole(e.target.value)}
            className="font-mono-tech mt-1 rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] px-3 py-2 text-[13px]"
          >
            <option value="judge_a">judge_a</option>
            <option value="judge_b">judge_b</option>
            <option value="judge_c">judge_c</option>
          </select>
        </div>
      </div>

      {analyticsQuery.isError && (
        <div className="mb-6">
          <ErrorBanner
            title="Failed to compute analytics"
            message={analyticsQuery.error instanceof Error ? analyticsQuery.error.message : "Error"}
            onRetry={() => analyticsQuery.refetch()}
          />
        </div>
      )}

      {analyticsQuery.isLoading || !data ? (
        <SkeletonBlock className="h-64" />
      ) : (
        <div className="space-y-8">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <MetricTile
              label="Track A Raw Agreement"
              value={
                data.agreement_track_a
                  ? `${(data.agreement_track_a.raw_agreement * 100).toFixed(1)}%`
                  : "N/A"
              }
              scope={data.agreement_track_a ? `N=${data.agreement_track_a.sample_size}` : "NO HUMAN LABELS"}
              context={
                data.agreement_track_a
                  ? `95% Wilson CI [${(data.agreement_track_a.wilson_ci95[0] * 100).toFixed(1)}%, ${(data.agreement_track_a.wilson_ci95[1] * 100).toFixed(1)}%]`
                  : "Complete blind annotations to compute agreement"
              }
              emphasis="cobalt"
            />
            <MetricTile
              label="Cohen's Kappa (Track A)"
              value={data.agreement_track_a ? data.agreement_track_a.cohens_kappa.toFixed(3) : "N/A"}
              scope="CHANCE-ADJUSTED"
              context="Track A only (never pooled with Track B)"
            />
            <MetricTile
              label="First-Pass JSON/Pydantic"
              value={`${(data.reliability.first_pass_valid_rate * 100).toFixed(1)}%`}
              scope={`N=${data.reliability.total}`}
              context={`Repair attempts: ${(data.reliability.repair_attempt_rate * 100).toFixed(1)}%`}
            />
            <MetricTile
              label="Score–Winner Contradiction"
              value={`${(data.reliability.contradiction_rate * 100).toFixed(1)}%`}
              scope="AUDIT"
              context="Proposed winner != Python rubric winner"
              emphasis={data.reliability.contradiction_rate > 0 ? "signal" : "default"}
            />
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <section className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-5 lg:col-span-6">
              <h2 className="font-display text-[16px] font-semibold text-[var(--jl-ink)]">
                Derived Verdict Distribution ({role})
              </h2>
              <p className="mt-1 text-[12px] text-[var(--jl-text-muted)]">
                Canonical A / B / TIE counts (N={data.reliability.total}). Inspect alongside Kappa to guard against class-imbalance paradox.
              </p>
              <div className="mt-4 h-64 w-full">
                {distData.length === 0 ? (
                  <div className="flex h-full items-center justify-center text-[13px] text-[var(--jl-text-muted)]">
                    No evaluations stored for {role}.
                  </div>
                ) : (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={distData}>
                      <CartesianGrid stroke="#E7E2D8" strokeDasharray="3 3" />
                      <XAxis dataKey="label" tick={{ fill: "#202226", fontSize: 12 }} />
                      <YAxis allowDecimals={false} tick={{ fill: "#202226", fontSize: 12 }} />
                      <Tooltip />
                      <Bar dataKey="count" fill="#3559E8" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </div>
            </section>

            <section className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-5 lg:col-span-6">
              <h2 className="font-display text-[16px] font-semibold text-[var(--jl-ink)]">
                Evidence-Based Quality Gate
              </h2>
              <p className="mt-1 text-[12px] text-[var(--jl-text-muted)]">
                Returns INCONCLUSIVE when sample size or blind human label counts are insufficient.
              </p>

              <div className="mt-4 flex flex-wrap items-end gap-4">
                <div>
                  <label htmlFor="gate-min-samples" className="block text-[12px] font-semibold text-[var(--jl-text-muted)]">
                    Min Samples
                  </label>
                  <input
                    id="gate-min-samples"
                    type="number"
                    min={1}
                    value={minSamples}
                    onChange={(e) => setMinSamples(Math.max(1, Number(e.target.value)))}
                    className="font-mono-tech mt-1 w-28 rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-3 py-1.5 text-[13px]"
                  />
                </div>
                <label className="inline-flex items-center gap-2 text-[13px]">
                  <input
                    type="checkbox"
                    checked={scientific}
                    onChange={(e) => setScientific(e.target.checked)}
                  />
                  <span>Scientific gate (≥100 human labels, ≥25 re-grades)</span>
                </label>
                <button
                  type="button"
                  onClick={() => gateMutation.mutate()}
                  className="jl-btn inline-flex items-center gap-1.5 rounded-[4px] bg-[var(--jl-cobalt)] px-3.5 py-2 text-[13px] font-semibold text-white hover:bg-[var(--jl-cobalt-hover)]"
                >
                  <ShieldCheck className="h-4 w-4" />
                  <span>Evaluate gate</span>
                </button>
              </div>

              {gateMutation.data && (
                <div className="mt-4 rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] p-4">
                  <div className="flex items-center gap-2">
                    <StatusBadge status={gateMutation.data.status} />
                    <span className="font-mono-tech text-[12px] text-[var(--jl-text-muted)]">
                      sample_count={gateMutation.data.sample_count}
                    </span>
                  </div>
                  <ul className="mt-2 list-disc space-y-1 pl-4 text-[13px]">
                    {gateMutation.data.reasons.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="mt-6 border-t border-[var(--jl-grid)] pt-4">
                <h3 className="text-[13px] font-semibold text-[var(--jl-ink)]">
                  Role Usage & Latency
                </h3>
                {Object.keys(data.role_usage).length === 0 ? (
                  <p className="mt-2 text-[12px] text-[var(--jl-text-muted)]">
                    No non-cached network calls recorded for this run.
                  </p>
                ) : (
                  <div className="font-mono-tech mt-2 space-y-1.5 text-[12px]">
                    {Object.entries(data.role_usage).map(([rName, u]) => (
                      <div key={rName} className="flex flex-wrap justify-between border-b border-[var(--jl-grid)] pb-1">
                        <span>{rName} ({u.network_calls} calls, {u.total_tokens} tok)</span>
                        <span>
                          med={u.median_latency_ms !== null ? `${u.median_latency_ms.toFixed(0)}ms` : "—"} ·{" "}
                          {u.cost_available && u.total_cost_usd !== null ? `$${u.total_cost_usd.toFixed(4)}` : "Cost unknown"}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </section>
          </div>
        </div>
      )}
    </div>
  );
}

