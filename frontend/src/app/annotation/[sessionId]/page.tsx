"use client";

import Link from "next/link";
import { useMutation, useQuery } from "@tanstack/react-query";
import { CheckCircle2, Lock } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { PageHeader } from "@/components/layout/PageHeader";
import { ErrorBanner, SkeletonBlock } from "@/components/ui/Feedback";
import { apiFetch } from "@/lib/api/client";
import type { BlindSessionResponse } from "@/lib/api/types";

interface OptionScoresState {
  correctness: number;
  completeness: number;
  clarity: number;
  has_critical_error: boolean;
}

const INITIAL_SCORES: OptionScoresState = {
  correctness: 1,
  completeness: 1,
  clarity: 1,
  has_critical_error: false,
};

function ScoreSelector({
  label,
  value,
  onChange,
}: {
  label: string;
  value: number;
  onChange: (val: number) => void;
}) {
  return (
    <div className="flex items-center justify-between gap-2">
      <span className="text-[13px] font-medium text-[var(--jl-text)]">{label}</span>
      <div className="flex items-center gap-1.5">
        {[0, 1, 2].map((score) => (
          <button
            key={score}
            type="button"
            onClick={() => onChange(score)}
            aria-pressed={value === score}
            className={`jl-btn font-mono-tech h-8 w-9 rounded-[4px] border text-[13px] font-semibold ${
              value === score
                ? "border-[var(--jl-cobalt)] bg-[var(--jl-cobalt)] text-white"
                : "border-[var(--jl-border)] bg-[var(--jl-paper)] text-[var(--jl-text)] hover:bg-[#EAE6DC]"
            }`}
          >
            {score}
          </button>
        ))}
      </div>
    </div>
  );
}

export default function BlindAnnotationStudioPage() {
  const params = useParams<{ sessionId: string }>();
  const router = useRouter();
  const sessionId = params.sessionId;

  const [opt1Scores, setOpt1Scores] = useState<OptionScoresState>(INITIAL_SCORES);
  const [opt2Scores, setOpt2Scores] = useState<OptionScoresState>(INITIAL_SCORES);
  const [justification, setJustification] = useState("");
  const [submittedOk, setSubmittedOk] = useState(false);

  const sessionQuery = useQuery({
    queryKey: ["annotation-session", sessionId],
    queryFn: () =>
      apiFetch<BlindSessionResponse>(`/api/v1/annotations/sessions/${sessionId}`),
    retry: false,
  });

  const submitMutation = useMutation({
    mutationFn: () =>
      apiFetch<{ session_id: string; status: string }>(
        `/api/v1/annotations/sessions/${sessionId}/submit`,
        {
          method: "POST",
          body: JSON.stringify({
            option_1_scores: opt1Scores,
            option_2_scores: opt2Scores,
            justification: justification.trim(),
          }),
        },
      ),
    onSuccess: () => {
      setSubmittedOk(true);
    },
  });

  const session = sessionQuery.data;

  return (
    <div>
      <PageHeader
        breadcrumbs={[
          { label: "JudgeLab", href: "/" },
          { label: "Annotation", href: "/annotation" },
          { label: session?.item_id ?? sessionId },
        ]}
        title={session?.is_regrade ? "Blind re-grade session." : "Blind annotation studio."}
        description="Score Option 1 and Option 2 independently. Model identities remain sealed on the server."
        actions={
          <span className="inline-flex items-center gap-1.5 rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] px-3 py-1.5 text-[12px] font-medium text-[var(--jl-text)]">
            <Lock className="h-3.5 w-3.5 text-[var(--jl-cobalt)]" />
            Identity Sealed Server-Side
          </span>
        }
      />

      {sessionQuery.isError && (
        <ErrorBanner
          title="Session unavailable"
          message={sessionQuery.error instanceof Error ? sessionQuery.error.message : "Error"}
        />
      )}

      {sessionQuery.isLoading || !session ? (
        !sessionQuery.isError && <SkeletonBlock className="h-64" />
      ) : submittedOk ? (
        <div className="rounded-[6px] border border-[#26734D]/35 bg-[#26734D]/10 p-6">
          <div className="flex items-center gap-2 text-[var(--jl-success)]">
            <CheckCircle2 className="h-5 w-5" />
            <h2 className="font-display text-[18px] font-semibold">
              Immutable annotation committed
            </h2>
          </div>
          <p className="mt-2 text-[13px] text-[var(--jl-text)]">
            Scores and justification for <span className="font-mono-tech">{session.item_id}</span> were mapped to canonical identities on the server and persisted.
          </p>
          <div className="mt-4">
            <button
              type="button"
              onClick={() => router.push("/annotation")}
              className="jl-btn rounded-[4px] bg-[var(--jl-cobalt)] px-4 py-2 text-[13px] font-semibold text-white hover:bg-[var(--jl-cobalt-hover)]"
            >
              Return to annotation queue
            </button>
          </div>
        </div>
      ) : (
        <div className="space-y-6">
          <section className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-6">
            <div className="font-mono-tech text-[12px] text-[var(--jl-text-muted)]">
              Item {session.item_id} · Run {session.run_id}
            </div>
            <p className="mt-2 max-w-[75ch] text-[15px] font-medium leading-6 text-[var(--jl-ink)]">
              {session.question_text}
            </p>
          </section>

          <section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            {(
              [
                {
                  title: "OPTION 1",
                  text: session.option_1_text,
                  scores: opt1Scores,
                  setScores: setOpt1Scores,
                },
                {
                  title: "OPTION 2",
                  text: session.option_2_text,
                  scores: opt2Scores,
                  setScores: setOpt2Scores,
                },
              ] as const
            ).map((opt) => (
              <div
                key={opt.title}
                className="flex flex-col justify-between rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-5"
              >
                <div>
                  <div className="font-display border-b border-[var(--jl-grid)] pb-2 text-[14px] font-semibold tracking-wide text-[var(--jl-ink)]">
                    {opt.title}
                  </div>
                  <pre className="mt-4 max-h-96 overflow-y-auto whitespace-pre-wrap font-sans text-[13px] leading-6 text-[var(--jl-text)]">
                    {opt.text}
                  </pre>
                </div>

                <div className="mt-6 space-y-3 border-t border-[var(--jl-grid)] pt-4">
                  <ScoreSelector
                    label="Correctness (0–2)"
                    value={opt.scores.correctness}
                    onChange={(v) => opt.setScores({ ...opt.scores, correctness: v })}
                  />
                  <ScoreSelector
                    label="Completeness (0–2)"
                    value={opt.scores.completeness}
                    onChange={(v) => opt.setScores({ ...opt.scores, completeness: v })}
                  />
                  <ScoreSelector
                    label="Clarity (0–2)"
                    value={opt.scores.clarity}
                    onChange={(v) => opt.setScores({ ...opt.scores, clarity: v })}
                  />
                  <label className="flex items-center justify-between pt-1 text-[13px] text-[var(--jl-danger)]">
                    <span className="font-medium">Critical factual/security error (caps Correctness at 0)</span>
                    <input
                      type="checkbox"
                      checked={opt.scores.has_critical_error}
                      onChange={(e) =>
                        opt.setScores({ ...opt.scores, has_critical_error: e.target.checked })
                      }
                    />
                  </label>
                </div>
              </div>
            ))}
          </section>

          <section className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-6">
            <label htmlFor="blind-justification" className="block text-[13px] font-semibold text-[var(--jl-ink)]">
              Concise Justification (Required)
            </label>
            <textarea
              id="blind-justification"
              rows={3}
              placeholder="Cite factual differences, omissions, or critical errors justifying your scores..."
              value={justification}
              onChange={(e) => setJustification(e.target.value)}
              className="mt-2 w-full rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] p-3 text-[13px]"
            />

            {submitMutation.isError && (
              <div className="mt-4">
                <ErrorBanner
                  title="Submission failed (your entered scores are preserved)"
                  message={submitMutation.error instanceof Error ? submitMutation.error.message : "Error"}
                />
              </div>
            )}

            <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
              <Link href="/annotation" className="text-[13px] font-medium text-[var(--jl-text-muted)] hover:underline">
                Cancel and return to queue
              </Link>
              <button
                type="button"
                disabled={!justification.trim() || submitMutation.isPending}
                onClick={() => submitMutation.mutate()}
                className="jl-btn rounded-[4px] bg-[var(--jl-cobalt)] px-5 py-2 text-[13px] font-semibold text-white hover:bg-[var(--jl-cobalt-hover)] disabled:opacity-50"
              >
                {submitMutation.isPending ? "Committing..." : "Commit blind annotation"}
              </button>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}

