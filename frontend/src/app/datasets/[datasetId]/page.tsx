"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Lock, Search } from "lucide-react";
import { useParams } from "next/navigation";
import { useState } from "react";
import { PageHeader } from "@/components/layout/PageHeader";
import { ErrorBanner, SkeletonBlock } from "@/components/ui/Feedback";
import { apiFetch } from "@/lib/api/client";

interface TrackARecord {
  question_id: string;
  question: string;
  category: string;
  difficulty: string;
  expected_answer_points: string[];
  critical_errors: string[];
  reference_answer: string | null;
  source_provenance: string;
}

interface TrackBRecord {
  comparison_id: string;
  question_id: number;
  turn: number;
  model_a: string;
  model_b: string;
  winner: string;
  judge_id: string;
  conversation_a: Array<{ role: string; content: string }>;
  conversation_b: Array<{ role: string; content: string }>;
}

interface RecordsResponse {
  dataset_id: string;
  total: number;
  offset: number;
  limit: number;
  records: Array<TrackARecord | TrackBRecord>;
}

export default function DatasetDetailPage() {
  const params = useParams<{ datasetId: string }>();
  const datasetId = params.datasetId;
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [turn, setTurn] = useState("");
  const [offset, setOffset] = useState(0);
  const [selectedIdx, setSelectedIdx] = useState<number | null>(null);
  const limit = 20;

  const query = useQuery({
    queryKey: ["dataset-records", datasetId, search, category, turn, offset],
    queryFn: () => {
      const qs = new URLSearchParams({
        offset: String(offset),
        limit: String(limit),
      });
      if (search.trim()) qs.set("search", search.trim());
      if (datasetId === "track_a" && category) qs.set("category", category);
      if (datasetId === "track_b" && turn) qs.set("turn", turn);
      return apiFetch<RecordsResponse>(`/api/v1/datasets/${datasetId}/records?${qs.toString()}`);
    },
  });

  const records = query.data?.records ?? [];
  const total = query.data?.total ?? 0;
  const selectedRecord = selectedIdx !== null ? records[selectedIdx] ?? null : null;

  return (
    <div>
      <PageHeader
        breadcrumbs={[
          { label: "JudgeLab", href: "/" },
          { label: "Datasets", href: "/datasets" },
          { label: datasetId },
        ]}
        title={datasetId === "track_a" ? "Track A — Technical Benchmark." : "Track B — MT-Bench Human Judgments."}
        description={
          datasetId === "track_a"
            ? "Browse questions and privileged reference points (strictly withheld from baseline judges)."
            : "Browse clustered human preference comparisons from LMSYS MT-Bench."
        }
      />

      {query.isError && (
        <div className="mb-6">
          <ErrorBanner
            title="Failed to load records"
            message={query.error instanceof Error ? query.error.message : "Unknown error"}
            onRetry={() => query.refetch()}
          />
        </div>
      )}

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search
            className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[var(--jl-text-muted)]"
            strokeWidth={1.75}
            aria-hidden="true"
          />
          <input
            type="search"
            aria-label="Search records"
            placeholder={
              datasetId === "track_a" ? "Search question ID or text..." : "Search comparison, model, or question ID..."
            }
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setOffset(0);
              setSelectedIdx(null);
            }}
            className="w-full rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] py-2 pl-9 pr-3 text-[13px]"
          />
        </div>

        {datasetId === "track_a" && (
          <select
            aria-label="Filter by category"
            value={category}
            onChange={(e) => {
              setCategory(e.target.value);
              setOffset(0);
              setSelectedIdx(null);
            }}
            className="rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] px-3 py-2 text-[13px]"
          >
            <option value="">All categories</option>
            <option value="python_debugging">python_debugging</option>
            <option value="async_http_apis">async_http_apis</option>
            <option value="backend_architecture">backend_architecture</option>
            <option value="rag_semantic_caching">rag_semantic_caching</option>
          </select>
        )}

        {datasetId === "track_b" && (
          <select
            aria-label="Filter by turn"
            value={turn}
            onChange={(e) => {
              setTurn(e.target.value);
              setOffset(0);
              setSelectedIdx(null);
            }}
            className="rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] px-3 py-2 text-[13px]"
          >
            <option value="">All turns</option>
            <option value="1">Turn 1</option>
            <option value="2">Turn 2</option>
          </select>
        )}
      </div>

      {query.isLoading ? (
        <SkeletonBlock className="h-64" />
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="lg:col-span-7">
            <div className="overflow-x-auto rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)]">
              <table className="w-full border-collapse text-left text-[13px]">
                <thead>
                  <tr className="border-b border-[var(--jl-border)] bg-[#EFECE3]">
                    <th className="px-4 py-2.5 text-[12px] font-semibold text-[var(--jl-text-muted)]">
                      ID
                    </th>
                    <th className="px-4 py-2.5 text-[12px] font-semibold text-[var(--jl-text-muted)]">
                      {datasetId === "track_a" ? "Category · Difficulty" : "Models · Turn"}
                    </th>
                    <th className="px-4 py-2.5 text-[12px] font-semibold text-[var(--jl-text-muted)]">
                      {datasetId === "track_a" ? "Question" : "Human Winner"}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {records.map((rec, idx) => {
                    const active = selectedIdx === idx;
                    if (datasetId === "track_a") {
                      const q = rec as TrackARecord;
                      return (
                        <tr
                          key={q.question_id}
                          onClick={() => setSelectedIdx(idx)}
                          className={`cursor-pointer border-b border-[var(--jl-grid)] last:border-b-0 ${
                            active ? "bg-[#3559E8]/10" : "hover:bg-[#F4F1E9]"
                          }`}
                        >
                          <td className="font-mono-tech px-4 py-2.5 font-medium text-[var(--jl-cobalt)]">
                            {q.question_id}
                          </td>
                          <td className="font-mono-tech px-4 py-2.5 text-[12px] text-[var(--jl-text-muted)]">
                            {q.category} · {q.difficulty}
                          </td>
                          <td className="max-w-[36ch] truncate px-4 py-2.5">{q.question}</td>
                        </tr>
                      );
                    }
                    const b = rec as TrackBRecord;
                    return (
                      <tr
                        key={b.comparison_id}
                        onClick={() => setSelectedIdx(idx)}
                        className={`cursor-pointer border-b border-[var(--jl-grid)] last:border-b-0 ${
                          active ? "bg-[#3559E8]/10" : "hover:bg-[#F4F1E9]"
                        }`}
                      >
                        <td className="font-mono-tech px-4 py-2.5 font-medium text-[var(--jl-cobalt)]">
                          {b.comparison_id}
                        </td>
                        <td className="font-mono-tech px-4 py-2.5 text-[12px] text-[var(--jl-text-muted)]">
                          {b.model_a} vs {b.model_b} · T{b.turn}
                        </td>
                        <td className="font-mono-tech px-4 py-2.5">{b.winner}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="mt-3 flex items-center justify-between text-[12px] text-[var(--jl-text-muted)]">
              <span className="font-mono-tech">
                Showing {records.length === 0 ? 0 : offset + 1}–{offset + records.length} of {total}
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={offset === 0}
                  onClick={() => {
                    setOffset(Math.max(0, offset - limit));
                    setSelectedIdx(null);
                  }}
                  className="jl-btn inline-flex items-center gap-1 rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] px-2.5 py-1 font-medium text-[var(--jl-ink)] disabled:opacity-40"
                >
                  <ChevronLeft className="h-3.5 w-3.5" />
                  Prev
                </button>
                <button
                  type="button"
                  disabled={offset + limit >= total}
                  onClick={() => {
                    setOffset(offset + limit);
                    setSelectedIdx(null);
                  }}
                  className="jl-btn inline-flex items-center gap-1 rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] px-2.5 py-1 font-medium text-[var(--jl-ink)] disabled:opacity-40"
                >
                  Next
                  <ChevronRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          </div>

          <div className="lg:col-span-5">
            <div className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-5">
              {!selectedRecord ? (
                <p className="text-[13px] text-[var(--jl-text-muted)]">
                  Select any row in the table to inspect full record details.
                </p>
              ) : datasetId === "track_a" ? (
                (() => {
                  const q = selectedRecord as TrackARecord;
                  return (
                    <div className="space-y-4">
                      <div className="flex items-center justify-between">
                        <span className="font-mono-tech font-semibold text-[var(--jl-cobalt)]">
                          {q.question_id}
                        </span>
                        <span className="inline-flex items-center gap-1 rounded-[4px] border border-[#A96916]/35 bg-[#A96916]/10 px-2 py-0.5 text-[11px] font-medium text-[var(--jl-warning)]">
                          <Lock className="h-3 w-3" strokeWidth={1.75} />
                          Studio Only · Excluded from Baseline Judge
                        </span>
                      </div>
                      <div>
                        <div className="text-[12px] font-semibold text-[var(--jl-text-muted)]">
                          Question
                        </div>
                        <p className="mt-1 text-[13px] leading-5">{q.question}</p>
                      </div>
                      <div>
                        <div className="text-[12px] font-semibold text-[var(--jl-text-muted)]">
                          Expected Answer Points
                        </div>
                        <ul className="mt-1 list-disc space-y-1 pl-4 text-[13px]">
                          {q.expected_answer_points.map((pt, i) => (
                            <li key={i}>{pt}</li>
                          ))}
                        </ul>
                      </div>
                      <div>
                        <div className="text-[12px] font-semibold text-[var(--jl-text-muted)]">
                          Critical Errors
                        </div>
                        <ul className="mt-1 list-disc space-y-1 pl-4 text-[13px] text-[var(--jl-danger)]">
                          {q.critical_errors.length > 0 ? (
                            q.critical_errors.map((err, i) => <li key={i}>{err}</li>)
                          ) : (
                            <li className="text-[var(--jl-text-muted)]">None listed</li>
                          )}
                        </ul>
                      </div>
                    </div>
                  );
                })()
              ) : (
                (() => {
                  const b = selectedRecord as TrackBRecord;
                  return (
                    <div className="space-y-4">
                      <div className="font-mono-tech text-[13px] font-semibold text-[var(--jl-cobalt)]">
                        {b.comparison_id} (q={b.question_id}, turn={b.turn})
                      </div>
                      <div className="font-mono-tech text-[12px] text-[var(--jl-text-muted)]">
                        {b.model_a} vs {b.model_b} · Winner: {b.winner} · Judge: {b.judge_id}
                      </div>
                      <div>
                        <div className="text-[12px] font-semibold text-[var(--jl-text-muted)]">
                          Conversation A ({b.model_a})
                        </div>
                        <div className="mt-1 max-h-48 space-y-2 overflow-y-auto rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] p-3 text-[12px]">
                          {b.conversation_a.map((m, i) => (
                            <div key={i}>
                              <strong className="font-mono-tech uppercase">{m.role}:</strong> {m.content}
                            </div>
                          ))}
                        </div>
                      </div>
                      <div>
                        <div className="text-[12px] font-semibold text-[var(--jl-text-muted)]">
                          Conversation B ({b.model_b})
                        </div>
                        <div className="mt-1 max-h-48 space-y-2 overflow-y-auto rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] p-3 text-[12px]">
                          {b.conversation_b.map((m, i) => (
                            <div key={i}>
                              <strong className="font-mono-tech uppercase">{m.role}:</strong> {m.content}
                            </div>
                          ))}
                        </div>
                      </div>
                    </div>
                  );
                })()
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

