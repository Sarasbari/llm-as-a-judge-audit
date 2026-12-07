"use client";

import { useQuery } from "@tanstack/react-query";
import { Shield } from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { ErrorBanner, SkeletonBlock } from "@/components/ui/Feedback";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiFetch } from "@/lib/api/client";

interface SettingsResponse {
  deployment_mode: string;
  bind_host: string;
  db_filename: string;
  db_exists: boolean;
  track_a_configured: boolean;
  track_b_configured: boolean;
  max_upload_bytes: number;
  credentials_configured: Record<string, boolean>;
}

export default function SettingsPage() {
  const query = useQuery({
    queryKey: ["local-settings"],
    queryFn: () => apiFetch<SettingsResponse>("/api/v1/settings"),
  });

  const s = query.data;

  return (
    <div>
      <PageHeader
        breadcrumbs={[{ label: "JudgeLab", href: "/" }, { label: "Settings" }]}
        title="Settings & environment."
        description="Read-only local configuration and credential readiness (API keys never leave the backend)."
      />

      {query.isError && (
        <div className="mb-6">
          <ErrorBanner
            title="Failed to load settings"
            message={query.error instanceof Error ? query.error.message : "Error"}
            onRetry={() => query.refetch()}
          />
        </div>
      )}

      {query.isLoading || !s ? (
        <SkeletonBlock className="h-56" />
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <section className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-6">
            <h2 className="font-display text-[16px] font-semibold text-[var(--jl-ink)]">
              Local Runtime & Persistence
            </h2>
            <dl className="mt-4 space-y-2.5 text-[13px]">
              <div className="flex justify-between">
                <dt className="text-[var(--jl-text-muted)]">Deployment Mode</dt>
                <dd className="font-mono-tech">{s.deployment_mode}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-[var(--jl-text-muted)]">Bind Host</dt>
                <dd className="font-mono-tech">{s.bind_host}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-[var(--jl-text-muted)]">SQLite Database</dt>
                <dd className="font-mono-tech">
                  {s.db_filename} ({s.db_exists ? "ready" : "not initialized"})
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-[var(--jl-text-muted)]">Max Upload Size</dt>
                <dd className="font-mono-tech">{(s.max_upload_bytes / (1024 * 1024)).toFixed(1)} MB</dd>
              </div>
            </dl>
          </section>

          <section className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-6">
            <div className="flex items-center justify-between">
              <h2 className="font-display text-[16px] font-semibold text-[var(--jl-ink)]">
                Provider Credential Readiness
              </h2>
              <Shield className="h-4 w-4 text-[var(--jl-cobalt)]" />
            </div>
            <div className="mt-4 space-y-2.5">
              {Object.entries(s.credentials_configured).map(([prov, ok]) => (
                <div
                  key={prov}
                  className="flex items-center justify-between rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-3 py-2 text-[13px]"
                >
                  <span className="font-mono-tech font-medium">{prov}</span>
                  <StatusBadge
                    status={ok ? "configured" : "missing"}
                    label={ok ? "Configured" : "Missing"}
                  />
                </div>
              ))}
            </div>
            <p id="docs" className="mt-4 text-[12px] leading-5 text-[var(--jl-text-muted)]">
              Configure API keys in <code className="font-mono-tech">.env</code> on the backend host (see{" "}
              <code className="font-mono-tech">.env.example</code>) and restart FastAPI. Never commit{" "}
              <code className="font-mono-tech">.env</code> or expose secrets to the browser.
            </p>
          </section>
        </div>
      )}
    </div>
  );
}

