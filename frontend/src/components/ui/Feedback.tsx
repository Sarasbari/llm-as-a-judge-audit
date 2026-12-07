import { AlertCircle, Inbox } from "lucide-react";
import type { ReactNode } from "react";

export function EmptyState({
  title,
  description,
  actions,
}: {
  title: string;
  description: string;
  actions?: ReactNode;
}) {
  return (
    <div className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-8 text-center">
      <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper)] text-[var(--jl-text-muted)]">
        <Inbox className="h-5 w-5" strokeWidth={1.75} aria-hidden="true" />
      </div>
      <h3 className="font-display mt-4 text-[16px] font-semibold leading-6 text-[var(--jl-ink)]">
        {title}
      </h3>
      <p className="mx-auto mt-1.5 max-w-[54ch] text-[13px] leading-5 text-[var(--jl-text-muted)]">
        {description}
      </p>
      {actions && <div className="mt-5 flex flex-wrap items-center justify-center gap-3">{actions}</div>}
    </div>
  );
}

export function ErrorBanner({
  title,
  message,
  onRetry,
}: {
  title: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="flex flex-wrap items-start justify-between gap-4 rounded-[6px] border border-[#B9382D]/35 bg-[#B9382D]/8 px-4 py-3 text-[var(--jl-danger)]"
    >
      <div className="flex items-start gap-2.5">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden="true" />
        <div>
          <div className="text-[13px] font-semibold leading-5">{title}</div>
          <div className="text-[13px] leading-5 text-[var(--jl-text)]">{message}</div>
        </div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="jl-btn rounded-[4px] border border-[#B9382D]/40 bg-[var(--jl-paper-raised)] px-3 py-1.5 text-[12px] font-semibold text-[var(--jl-danger)] hover:bg-[#B9382D]/10"
        >
          Retry
        </button>
      )}
    </div>
  );
}

export function SkeletonBlock({ className = "h-24 w-full" }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={`animate-pulse rounded-[6px] border border-[var(--jl-border)] bg-[#EAE6DC] ${className}`}
    />
  );
}

