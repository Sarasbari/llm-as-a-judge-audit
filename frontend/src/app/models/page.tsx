"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { AlertTriangle, ExternalLink, Play } from "lucide-react";
import { useState } from "react";
import { DataTable, type ColumnDef } from "@/components/data-display/DataTable";
import { PageHeader } from "@/components/layout/PageHeader";
import { ErrorBanner, SkeletonBlock } from "@/components/ui/Feedback";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiFetch } from "@/lib/api/client";
import type { ModelEntry, ModelsRegistryResponse, ProviderSummary } from "@/lib/api/types";

interface PreflightItem {
  role: string;
  provider: string;
  requested_model_id: string;
  returned_model_version: string | null;
  version_ok: boolean;
  schema_ok: boolean;
  error: string | null;
}

export default function ModelsPage() {
  const [selectedRole, setSelectedRole] = useState<string>("judge_c");
  const [useMock, setUseMock] = useState<boolean>(true);
  const [confirmLive, setConfirmLive] = useState<boolean>(false);

  const modelsQuery = useQuery({
    queryKey: ["models-registry"],
    queryFn: () => apiFetch<ModelsRegistryResponse>("/api/v1/models"),
  });

  const preflightMutation = useMutation({
    mutationFn: () =>
      apiFetch<{ results: PreflightItem[] }>("/api/v1/models/preflight", {
        method: "POST",
        body: JSON.stringify({
          role: selectedRole === "ALL" ? null : selectedRole,
          use_mock: useMock,
        }),
      }),
  });

  const providerRows = Object.entries(modelsQuery.data?.providers ?? {}).map(([key, p]) => ({
    key,
    ...p,
  }));
  const modelRows = Object.entries(modelsQuery.data?.models ?? {}).map(([key, m]) => ({
    key,
    ...m,
  }));
  const roles = modelsQuery.data?.roles ?? {};

  const providerCols: ColumnDef<ProviderSummary & { key: string }>[] = [
    { key: "key", header: "Provider", render: (p) => <span className="font-mono-tech font-semibold">{p.key}</span> },
    {
      key: "cred",
      header: "Credential",
      render: (p) => (
        <StatusBadge
          status={p.credential_configured ? "configured" : "missing"}
          label={p.credential_configured ? "Configured" : "Missing"}
        />
      ),
    },
    {
      key: "env",
      header: "Required Env Var",
      render: (p) => <span className="font-mono-tech text-[12px]">{p.api_key_env ?? "None (local)"}</span>,
    },
    {
      key: "verified",
      header: "Verified",
      render: (p) => <span className="font-mono-tech text-[12px]">{p.verified_at}</span>,
    },
    {
      key: "docs",
      header: "Docs",
      align: "right",
      render: (p) =>
        p.docs_url.startsWith("http") ? (
          <a
            href={p.docs_url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 text-[12px] font-semibold text-[var(--jl-cobalt)] hover:underline"
          >
            Docs <ExternalLink className="h-3 w-3" />
          </a>
        ) : (
          <span className="font-mono-tech text-[11px] text-[var(--jl-text-muted)]">local</span>
        ),
    },
  ];

  const modelCols: ColumnDef<ModelEntry & { key: string }>[] = [
    { key: "key", header: "Config Key", render: (m) => <span className="font-mono-tech font-medium">{m.key}</span> },
    { key: "model_id", header: "Model ID", render: (m) => <span className="font-mono-tech text-[12px]">{m.model_id}</span> },
    { key: "family", header: "Family", render: (m) => <span>{m.model_family}</span> },
    {
      key: "caps",
      header: "JSON / Strict",
      render: (m) => (
        <span className="font-mono-tech text-[12px]">
          {m.supports_json_mode ? "JSON" : "Text"} · {m.supports_strict_schema ? "Strict" : "Best-effort"}
        </span>
      ),
    },
    {
      key: "limits",
      header: "RPM / TPM",
      align: "right",
      render: (m) => <span className="font-mono-tech text-[12px]">{m.rpm_limit} / {m.tpm_limit}</span>,
    },
  ];

  return (
    <div>
      <PageHeader
        breadcrumbs={[{ label: "JudgeLab", href: "/" }, { label: "Models" }]}
        title="Models & providers."
        description="Inspect configured inference providers, rate limits, and evaluation role assignments."
      />

      {modelsQuery.isError && (
        <div className="mb-6">
          <ErrorBanner
            title="Failed to load model registry"
            message={modelsQuery.error instanceof Error ? modelsQuery.error.message : "Error"}
            onRetry={() => modelsQuery.refetch()}
          />
        </div>
      )}

      {modelsQuery.isLoading ? (
        <SkeletonBlock className="h-64" />
      ) : (
        <div className="space-y-8">
          <section>
            <h2 className="font-display mb-3 text-[20px] font-semibold text-[var(--jl-ink)]">
              Providers
            </h2>
            <DataTable columns={providerCols} rows={providerRows} rowKey={(p) => p.key} />
          </section>

          <section>
            <h2 className="font-display mb-3 text-[20px] font-semibold text-[var(--jl-ink)]">
              Role assignments
            </h2>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
              {Object.entries(roles).map(([role, modelKey]) => (
                <div
                  key={role}
                  className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-4"
                >
                  <div className="font-mono-tech text-[11px] font-medium text-[var(--jl-text-muted)]">
                    {role}
                  </div>
                  <div className="font-mono-tech mt-1 text-[13px] font-semibold text-[var(--jl-ink)]">
                    {modelKey}
                  </div>
                </div>
              ))}
            </div>
          </section>

          <section className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-6">
            <h2 className="font-display text-[16px] font-semibold text-[var(--jl-ink)]">
              Run preflight compatibility probe
            </h2>
            <p className="mt-1 text-[13px] text-[var(--jl-text-muted)]">
              Verifies strict JSON schema support and returned model identity. Unchecking Mock issues a real API call.
            </p>

            <div className="mt-4 flex flex-wrap items-end gap-4">
              <div>
                <label htmlFor="preflight-role" className="block text-[12px] font-semibold text-[var(--jl-text-muted)]">
                  Target Role
                </label>
                <select
                  id="preflight-role"
                  value={selectedRole}
                  onChange={(e) => setSelectedRole(e.target.value)}
                  className="font-mono-tech mt-1 rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-3 py-2 text-[13px]"
                >
                  <option value="ALL">All configured roles</option>
                  {Object.keys(roles).map((r) => (
                    <option key={r} value={r}>
                      {r}
                    </option>
                  ))}
                </select>
              </div>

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

              {!useMock && (
                <label className="inline-flex items-center gap-2 text-[13px] text-[var(--jl-warning)]">
                  <input
                    type="checkbox"
                    checked={confirmLive}
                    onChange={(e) => setConfirmLive(e.target.checked)}
                  />
                  <AlertTriangle className="h-4 w-4" strokeWidth={1.75} />
                  <span>Confirm live provider API call</span>
                </label>
              )}

              <button
                type="button"
                disabled={preflightMutation.isPending || (!useMock && !confirmLive)}
                onClick={() => preflightMutation.mutate()}
                className="jl-btn inline-flex items-center gap-2 rounded-[4px] bg-[var(--jl-cobalt)] px-4 py-2 text-[13px] font-semibold text-white hover:bg-[var(--jl-cobalt-hover)] disabled:opacity-50"
              >
                <Play className="h-4 w-4" strokeWidth={1.75} />
                <span>{preflightMutation.isPending ? "Probing..." : "Run Preflight"}</span>
              </button>
            </div>

            {preflightMutation.isError && (
              <div className="mt-4">
                <ErrorBanner
                  title="Preflight failed"
                  message={preflightMutation.error instanceof Error ? preflightMutation.error.message : "Error"}
                />
              </div>
            )}

            {preflightMutation.data && (
              <div className="mt-4 space-y-2">
                {preflightMutation.data.results.map((item) => (
                  <div
                    key={item.role}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-4 py-2.5 text-[13px]"
                  >
                    <div className="font-mono-tech">
                      <strong>{item.role}</strong> · {item.provider}/{item.requested_model_id}
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusBadge
                        status={item.schema_ok && item.version_ok ? "pass" : "fail"}
                        label={item.schema_ok && item.version_ok ? "Compatible" : "Failed"}
                      />
                      {item.error && <span className="text-[12px] text-[var(--jl-danger)]">{item.error}</span>}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          <section>
            <h2 className="font-display mb-3 text-[20px] font-semibold text-[var(--jl-ink)]">
              Model registry
            </h2>
            <DataTable columns={modelCols} rows={modelRows} rowKey={(m) => m.key} />
          </section>
        </div>
      )}
    </div>
  );
}

