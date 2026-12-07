"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { Check, Copy, Play } from "lucide-react";
import { useState } from "react";
import { PageHeader } from "@/components/layout/PageHeader";
import { ErrorBanner } from "@/components/ui/Feedback";
import { apiFetch } from "@/lib/api/client";
import type { ModelsRegistryResponse } from "@/lib/api/types";

interface SideResult {
  model_key: string;
  provider: string;
  model_id: string;
  text: string | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  latency_ms: number | null;
  estimated_cost_usd: number | null;
  cost_known: boolean;
  error: string | null;
}

interface CompareResponse {
  prompt: string;
  side_a: SideResult;
  side_b: SideResult;
}

export default function PlaygroundPage() {
  const [prompt, setPrompt] = useState("");
  const [modelA, setModelA] = useState("mock_model_a");
  const [modelB, setModelB] = useState("mock_model_a");
  const [temperature, setTemperature] = useState(0);
  const [maxTokens, setMaxTokens] = useState(512);
  const [useMock, setUseMock] = useState(true);
  const [copied, setCopied] = useState<"a" | "b" | null>(null);

  const modelsQuery = useQuery({
    queryKey: ["models-registry"],
    queryFn: () => apiFetch<ModelsRegistryResponse>("/api/v1/models"),
  });

  const compareMutation = useMutation({
    mutationFn: () =>
      apiFetch<CompareResponse>("/api/v1/playground/compare", {
        method: "POST",
        body: JSON.stringify({
          prompt,
          model_key_a: modelA,
          model_key_b: modelB,
          temperature,
          max_tokens: maxTokens,
          use_mock: useMock,
        }),
      }),
  });

  const modelKeys = Object.keys(modelsQuery.data?.models ?? { mock_model_a: true });

  const copySide = async (side: "a" | "b", text: string) => {
    await navigator.clipboard.writeText(text);
    setCopied(side);
    setTimeout(() => setCopied(null), 1500);
  };

  return (
    <div>
      <PageHeader
        breadcrumbs={[{ label: "JudgeLab", href: "/" }, { label: "Playground" }]}
        title="Model playground."
        description="Test model behavior side-by-side without modifying or contaminating official benchmark runs."
      />

      <section className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-6">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <label htmlFor="pg-model-a" className="block text-[12px] font-semibold text-[var(--jl-text-muted)]">
              Side A Model
            </label>
            <select
              id="pg-model-a"
              value={modelA}
              onChange={(e) => setModelA(e.target.value)}
              className="font-mono-tech mt-1 w-full rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-3 py-2 text-[13px]"
            >
              {modelKeys.map((k) => (
                <option key={k} value={k}>
                  {k}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="pg-model-b" className="block text-[12px] font-semibold text-[var(--jl-text-muted)]">
              Side B Model
            </label>
            <select
              id="pg-model-b"
              value={modelB}
              onChange={(e) => setModelB(e.target.value)}
              className="font-mono-tech mt-1 w-full rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-3 py-2 text-[13px]"
            >
              {modelKeys.map((k) => (
                <option key={k} value={k}>
                  {k}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="pg-temp" className="block text-[12px] font-semibold text-[var(--jl-text-muted)]">
              Temperature (0.0 – 2.0)
            </label>
            <input
              id="pg-temp"
              type="number"
              min={0}
              max={2}
              step={0.1}
              value={temperature}
              onChange={(e) => setTemperature(Number(e.target.value))}
              className="font-mono-tech mt-1 w-full rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-3 py-2 text-[13px]"
            />
          </div>
          <div>
            <label htmlFor="pg-tokens" className="block text-[12px] font-semibold text-[var(--jl-text-muted)]">
              Max Output Tokens
            </label>
            <input
              id="pg-tokens"
              type="number"
              min={16}
              max={4096}
              value={maxTokens}
              onChange={(e) => setMaxTokens(Number(e.target.value))}
              className="font-mono-tech mt-1 w-full rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-3 py-2 text-[13px]"
            />
          </div>
        </div>

        <div className="mt-4">
          <label htmlFor="pg-prompt" className="block text-[12px] font-semibold text-[var(--jl-text-muted)]">
            Prompt / Technical Question
          </label>
          <textarea
            id="pg-prompt"
            rows={4}
            placeholder="Enter a technical engineering question to compare both models..."
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            className="mt-1.5 w-full rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] p-3 text-[13px] leading-5"
          />
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
          <label className="inline-flex items-center gap-2 text-[13px]">
            <input
              type="checkbox"
              checked={useMock}
              onChange={(e) => setUseMock(e.target.checked)}
            />
            <span>Use offline MockProvider ($0)</span>
          </label>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setPrompt("")}
              className="jl-btn rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-3 py-2 text-[13px] font-medium hover:bg-[#EAE6DC]"
            >
              Clear
            </button>
            <button
              type="button"
              disabled={!prompt.trim() || compareMutation.isPending}
              onClick={() => compareMutation.mutate()}
              className="jl-btn inline-flex items-center gap-2 rounded-[4px] bg-[var(--jl-cobalt)] px-4 py-2 text-[13px] font-semibold text-white hover:bg-[var(--jl-cobalt-hover)] disabled:opacity-50"
            >
              <Play className="h-4 w-4" strokeWidth={1.75} />
              <span>{compareMutation.isPending ? "Comparing..." : "Compare"}</span>
            </button>
          </div>
        </div>
      </section>

      {compareMutation.isError && (
        <div className="mt-6">
          <ErrorBanner
            title="Comparison failed"
            message={compareMutation.error instanceof Error ? compareMutation.error.message : "Error"}
          />
        </div>
      )}

      {compareMutation.data && (
        <section className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
          {(["side_a", "side_b"] as const).map((sideKey, idx) => {
            const side = compareMutation.data[sideKey];
            const tag = idx === 0 ? "a" : "b";
            return (
              <div
                key={sideKey}
                className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-5"
              >
                <div className="flex items-center justify-between gap-2 border-b border-[var(--jl-grid)] pb-3">
                  <div>
                    <div className="font-display text-[15px] font-semibold text-[var(--jl-ink)]">
                      Side {tag.toUpperCase()} · {side.model_key}
                    </div>
                    <div className="font-mono-tech text-[11px] text-[var(--jl-text-muted)]">
                      {side.provider}/{side.model_id}
                    </div>
                  </div>
                  {side.text && (
                    <button
                      type="button"
                      onClick={() => void copySide(tag, side.text ?? "")}
                      className="jl-btn inline-flex items-center gap-1 rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-2.5 py-1 text-[12px] font-medium hover:bg-[#EAE6DC]"
                    >
                      {copied === tag ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                      <span>{copied === tag ? "Copied" : "Copy"}</span>
                    </button>
                  )}
                </div>

                {side.error ? (
                  <div className="mt-4">
                    <ErrorBanner title="Provider error" message={side.error} />
                  </div>
                ) : (
                  <pre className="mt-4 whitespace-pre-wrap font-sans text-[13px] leading-6 text-[var(--jl-text)]">
                    {side.text}
                  </pre>
                )}

                <div className="font-mono-tech mt-4 flex flex-wrap gap-4 border-t border-[var(--jl-grid)] pt-3 text-[11px] text-[var(--jl-text-muted)]">
                  <span>Tokens: {side.prompt_tokens ?? "—"} / {side.completion_tokens ?? "—"}</span>
                  <span>Latency: {side.latency_ms !== null ? `${side.latency_ms.toFixed(1)} ms` : "—"}</span>
                  <span>
                    Cost: {side.cost_known && side.estimated_cost_usd !== null ? `$${side.estimated_cost_usd.toFixed(6)}` : "Unknown"}
                  </span>
                </div>
              </div>
            );
          })}
        </section>
      )}
    </div>
  );
}

