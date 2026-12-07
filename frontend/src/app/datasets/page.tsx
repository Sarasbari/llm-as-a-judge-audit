"use client";

import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, Upload } from "lucide-react";
import { useState } from "react";
import { DataTable, type ColumnDef } from "@/components/data-display/DataTable";
import { PageHeader } from "@/components/layout/PageHeader";
import { EmptyState, ErrorBanner, SkeletonBlock } from "@/components/ui/Feedback";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiFetch } from "@/lib/api/client";
import type {
  BuiltinDatasetSummary,
  DatasetsListResponse,
  UploadedDatasetVersion,
} from "@/lib/api/types";

interface ValidateUploadResponse {
  filename: string;
  valid_count: number;
  error_count: number;
  errors: Array<{ line: number; error: string }>;
  ready_to_import: boolean;
}

interface ValidateBuiltinResponse {
  valid: boolean;
  track_a_count: number;
  track_a_categories: Record<string, number>;
  track_b_count: number;
  track_b_unique_questions: number;
}

export default function DatasetsPage() {
  const queryClient = useQueryClient();
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [rawJsonl, setRawJsonl] = useState("");
  const [datasetIdInput, setDatasetIdInput] = useState("custom_track_a");
  const [preview, setPreview] = useState<ValidateUploadResponse | null>(null);
  const [importSuccess, setImportSuccess] = useState<string | null>(null);

  const datasetsQuery = useQuery({
    queryKey: ["datasets-list"],
    queryFn: () => apiFetch<DatasetsListResponse>("/api/v1/datasets"),
  });

  const validateBuiltinMutation = useMutation({
    mutationFn: () =>
      apiFetch<ValidateBuiltinResponse>("/api/v1/datasets/validate-builtin", {
        method: "POST",
      }),
  });

  const previewMutation = useMutation({
    mutationFn: async (file: File) => {
      const text = await file.text();
      setRawJsonl(text);
      const form = new FormData();
      form.append("file", file);
      return apiFetch<ValidateUploadResponse>("/api/v1/datasets/validate-upload", {
        method: "POST",
        body: form,
      });
    },
    onSuccess: (res) => {
      setPreview(res);
      setImportSuccess(null);
    },
  });

  const importMutation = useMutation({
    mutationFn: () =>
      apiFetch<UploadedDatasetVersion>("/api/v1/datasets/import", {
        method: "POST",
        body: JSON.stringify({
          dataset_id: datasetIdInput.trim(),
          filename: selectedFile?.name ?? "upload.jsonl",
          raw_jsonl: rawJsonl,
        }),
      }),
    onSuccess: (res) => {
      setImportSuccess(
        `Imported immutable version ${res.version_id} (${res.record_count} records).`,
      );
      setPreview(null);
      setSelectedFile(null);
      setRawJsonl("");
      void queryClient.invalidateQueries({ queryKey: ["datasets-list"] });
    },
  });

  const builtinColumns: ColumnDef<BuiltinDatasetSummary>[] = [
    {
      key: "name",
      header: "Dataset",
      render: (d) => (
        <div>
          <Link
            href={`/datasets/${d.dataset_id}`}
            className="font-semibold text-[var(--jl-cobalt)] hover:underline"
          >
            {d.name}
          </Link>
          <div className="font-mono-tech text-[11px] text-[var(--jl-text-muted)]">{d.source}</div>
        </div>
      ),
    },
    {
      key: "track",
      header: "Track",
      render: (d) => <span className="font-mono-tech text-[12px]">{d.track}</span>,
    },
    {
      key: "version",
      header: "Version / Revision",
      render: (d) => (
        <span className="font-mono-tech text-[12px]">{d.immutable_version.slice(0, 18)}</span>
      ),
    },
    {
      key: "counts",
      header: "Items / Questions",
      align: "right",
      render: (d) => (
        <span className="font-mono-tech">
          {d.record_count} / {d.unique_questions}
        </span>
      ),
    },
    {
      key: "open",
      header: "Browse",
      align: "right",
      render: (d) => (
        <Link
          href={`/datasets/${d.dataset_id}`}
          className="inline-flex items-center gap-1 text-[12px] font-semibold text-[var(--jl-cobalt)] hover:underline"
        >
          <span>Inspect</span>
          <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
        </Link>
      ),
    },
  ];

  const uploadedColumns: ColumnDef<UploadedDatasetVersion>[] = [
    {
      key: "version_id",
      header: "Version ID",
      render: (u) => <span className="font-mono-tech font-medium">{u.version_id}</span>,
    },
    {
      key: "dataset_id",
      header: "Dataset ID",
      render: (u) => <span className="font-mono-tech text-[12px]">{u.dataset_id}</span>,
    },
    {
      key: "filename",
      header: "Source Filename",
      render: (u) => <span className="text-[13px]">{u.filename}</span>,
    },
    {
      key: "record_count",
      header: "Records",
      align: "right",
      render: (u) => <span className="font-mono-tech">{u.record_count}</span>,
    },
    {
      key: "sha256",
      header: "SHA-256",
      render: (u) => (
        <span className="font-mono-tech text-[12px] text-[var(--jl-text-muted)]">
          {u.sha256.slice(0, 12)}
        </span>
      ),
    },
  ];

  return (
    <div>
      <PageHeader
        breadcrumbs={[{ label: "JudgeLab", href: "/" }, { label: "Datasets" }]}
        title="Datasets."
        description="Build, inspect and version evaluation benchmarks while keeping Track A and Track B strictly separated."
        actions={
          <button
            type="button"
            disabled={validateBuiltinMutation.isPending}
            onClick={() => validateBuiltinMutation.mutate()}
            className="jl-btn inline-flex items-center gap-2 rounded-[4px] border border-[var(--jl-ink)] bg-[var(--jl-paper-raised)] px-3.5 py-2 text-[13px] font-semibold text-[var(--jl-ink)] hover:bg-[#EAE6DC] disabled:opacity-50"
          >
            <CheckCircle2 className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
            <span>{validateBuiltinMutation.isPending ? "Validating..." : "Validate built-in"}</span>
          </button>
        }
      />

      {datasetsQuery.isError && (
        <div className="mb-6">
          <ErrorBanner
            title="Failed to load datasets"
            message={datasetsQuery.error instanceof Error ? datasetsQuery.error.message : "Unknown error"}
            onRetry={() => datasetsQuery.refetch()}
          />
        </div>
      )}

      {validateBuiltinMutation.isSuccess && (
        <div className="mb-6 rounded-[6px] border border-[#26734D]/35 bg-[#26734D]/10 px-4 py-3 text-[13px] text-[var(--jl-success)]">
          <strong>Validation passed:</strong> Track A has {validateBuiltinMutation.data.track_a_count} questions; Track B has {validateBuiltinMutation.data.track_b_count} comparisons across {validateBuiltinMutation.data.track_b_unique_questions} unique questions.
        </div>
      )}

      {validateBuiltinMutation.isError && (
        <div className="mb-6">
          <ErrorBanner
            title="Built-in validation failed"
            message={
              validateBuiltinMutation.error instanceof Error
                ? validateBuiltinMutation.error.message
                : "Validation error"
            }
          />
        </div>
      )}

      <section className="mb-8">
        <h2 className="font-display mb-3 text-[20px] font-semibold text-[var(--jl-ink)]">
          Built-in benchmarks
        </h2>
        {datasetsQuery.isLoading ? (
          <SkeletonBlock className="h-40" />
        ) : (
          <DataTable
            columns={builtinColumns}
            rows={datasetsQuery.data?.builtin ?? []}
            rowKey={(d) => d.dataset_id}
          />
        )}
      </section>

      <section className="mb-8 rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-display text-[16px] font-semibold text-[var(--jl-ink)]">
              Import custom Track A JSONL
            </h2>
            <p className="mt-1 text-[13px] text-[var(--jl-text-muted)]">
              Files are schema-checked line-by-line before creating an immutable SHA-256 versioned artifact.
            </p>
          </div>
          <StatusBadge status="valid" label="Immutable Versioning" />
        </div>

        <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="dataset-id-input" className="block text-[12px] font-semibold text-[var(--jl-text-muted)]">
              Dataset Identifier
            </label>
            <input
              id="dataset-id-input"
              type="text"
              value={datasetIdInput}
              onChange={(e) => setDatasetIdInput(e.target.value)}
              className="font-mono-tech mt-1.5 w-full rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-3 py-2 text-[13px]"
            />
          </div>
          <div>
            <label htmlFor="jsonl-file-input" className="block text-[12px] font-semibold text-[var(--jl-text-muted)]">
              Track A JSONL File (UTF-8, max 2 MB)
            </label>
            <input
              id="jsonl-file-input"
              type="file"
              accept=".jsonl,.json"
              onChange={(e) => {
                const file = e.target.files?.[0] ?? null;
                setSelectedFile(file);
                if (file) {
                  previewMutation.mutate(file);
                }
              }}
              className="mt-1.5 block w-full text-[13px] text-[var(--jl-text)] file:mr-3 file:rounded-[4px] file:border file:border-[var(--jl-border)] file:bg-[var(--jl-paper)] file:px-3 file:py-1.5 file:text-[12px] file:font-semibold"
            />
          </div>
        </div>

        {previewMutation.isError && (
          <div className="mt-4">
            <ErrorBanner
              title="Upload preview failed"
              message={previewMutation.error instanceof Error ? previewMutation.error.message : "Failed"}
            />
          </div>
        )}

        {preview && (
          <div className="mt-4 rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="text-[13px]">
                <strong>{preview.filename}:</strong> {preview.valid_count} valid records,{" "}
                <span className={preview.error_count > 0 ? "font-semibold text-[var(--jl-danger)]" : ""}>
                  {preview.error_count} errors
                </span>
              </div>
              {preview.ready_to_import && (
                <button
                  type="button"
                  disabled={importMutation.isPending}
                  onClick={() => importMutation.mutate()}
                  className="jl-btn inline-flex items-center gap-2 rounded-[4px] bg-[var(--jl-cobalt)] px-3.5 py-1.5 text-[13px] font-semibold text-white hover:bg-[var(--jl-cobalt-hover)] disabled:opacity-50"
                >
                  <Upload className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
                  <span>{importMutation.isPending ? "Importing..." : "Confirm immutable import"}</span>
                </button>
              )}
            </div>
            {preview.errors.length > 0 && (
              <ul className="font-mono-tech mt-3 max-h-40 space-y-1 overflow-y-auto text-[12px] text-[var(--jl-danger)]">
                {preview.errors.map((err, i) => (
                  <li key={i}>
                    Line {err.line}: {err.error}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {importMutation.isError && (
          <div className="mt-4">
            <ErrorBanner
              title="Import failed"
              message={importMutation.error instanceof Error ? importMutation.error.message : "Error"}
            />
          </div>
        )}

        {importSuccess && (
          <div className="mt-4 rounded-[4px] border border-[#26734D]/35 bg-[#26734D]/10 px-4 py-2.5 text-[13px] text-[var(--jl-success)]">
            {importSuccess}
          </div>
        )}
      </section>

      <section>
        <h2 className="font-display mb-3 text-[20px] font-semibold text-[var(--jl-ink)]">
          Immutable uploaded versions
        </h2>
        {datasetsQuery.data && datasetsQuery.data.uploaded_versions.length === 0 ? (
          <EmptyState
            title="No custom datasets imported yet"
            description="Upload a schema-validated Track A JSONL file above to register an immutable version."
          />
        ) : (
          <DataTable
            columns={uploadedColumns}
            rows={datasetsQuery.data?.uploaded_versions ?? []}
            rowKey={(u) => u.version_id}
          />
        )}
      </section>
    </div>
  );
}

