import { Info } from "lucide-react";

export function MetricTile({
  label,
  value,
  scope,
  context,
  hint,
  emphasis = "default",
}: {
  label: string;
  value: string;
  scope: string;
  context?: string;
  hint?: string;
  emphasis?: "default" | "cobalt" | "signal";
}) {
  const valueColor =
    emphasis === "cobalt"
      ? "text-[var(--jl-cobalt)]"
      : emphasis === "signal"
        ? "text-[var(--jl-signal)]"
        : "text-[var(--jl-ink)]";

  return (
    <div className="rounded-[6px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] p-5">
      <div className="flex items-center justify-between gap-2">
        <span className="text-[12px] font-semibold leading-4 text-[var(--jl-text-muted)]">
          {label}
        </span>
        <span className="font-mono-tech rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] px-1.5 py-0.5 text-[11px] font-medium text-[var(--jl-text-muted)]">
          {scope}
        </span>
      </div>
      <div
        className={`font-display tabular-nums mt-3 text-[34px] font-semibold leading-[40px] tracking-[-0.02em] ${valueColor}`}
      >
        {value}
      </div>
      {(context || hint) && (
        <div className="mt-2 flex items-center justify-between gap-2 text-[12px] leading-4 text-[var(--jl-text-muted)]">
          <span>{context ?? ""}</span>
          {hint && (
            <span title={hint} className="inline-flex items-center gap-1 cursor-help">
              <Info className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            </span>
          )}
        </div>
      )}
    </div>
  );
}

