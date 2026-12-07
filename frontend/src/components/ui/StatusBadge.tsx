import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  PauseCircle,
  PlayCircle,
  XCircle,
} from "lucide-react";

type Variant = "neutral" | "cobalt" | "success" | "warning" | "danger" | "signal";

const STATUS_STYLE: Record<Variant, string> = {
  neutral:
    "bg-[#EDEAE0] text-[var(--jl-text)] border-[var(--jl-border)]",
  cobalt:
    "bg-[#3559E8]/10 text-[var(--jl-cobalt)] border-[#3559E8]/30",
  success:
    "bg-[#26734D]/10 text-[var(--jl-success)] border-[#26734D]/30",
  warning:
    "bg-[#A96916]/10 text-[var(--jl-warning)] border-[#A96916]/30",
  danger:
    "bg-[#B9382D]/10 text-[var(--jl-danger)] border-[#B9382D]/30",
  signal:
    "bg-[#F05A38]/12 text-[#C43E20] border-[#F05A38]/35",
};

function resolveVariant(status: string): Variant {
  const s = status.toLowerCase();
  if (s === "completed" || s === "pass" || s === "configured" || s === "valid") {
    return "success";
  }
  if (s === "running" || s === "open") {
    return "cobalt";
  }
  if (s === "paused" || s === "inconclusive" || s === "missing") {
    return "warning";
  }
  if (s === "failed" || s === "fail" || s === "error") {
    return "danger";
  }
  if (s === "reversal" || s === "signal" || s === "contradiction") {
    return "signal";
  }
  return "neutral";
}

function StatusIcon({ status }: { status: string }) {
  const s = status.toLowerCase();
  const cls = "h-3.5 w-3.5 shrink-0";
  if (s === "completed" || s === "pass" || s === "configured" || s === "valid") {
    return <CheckCircle2 className={cls} strokeWidth={1.75} aria-hidden="true" />;
  }
  if (s === "running") {
    return <PlayCircle className={cls} strokeWidth={1.75} aria-hidden="true" />;
  }
  if (s === "paused") {
    return <PauseCircle className={cls} strokeWidth={1.75} aria-hidden="true" />;
  }
  if (s === "failed" || s === "fail" || s === "error" || s === "cancelled") {
    return <XCircle className={cls} strokeWidth={1.75} aria-hidden="true" />;
  }
  if (s === "inconclusive" || s === "missing" || s === "reversal" || s === "contradiction") {
    return <AlertTriangle className={cls} strokeWidth={1.75} aria-hidden="true" />;
  }
  return <Clock className={cls} strokeWidth={1.75} aria-hidden="true" />;
}

export function StatusBadge({
  status,
  label,
}: {
  status: string;
  label?: string;
}) {
  const variant = resolveVariant(status);
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-[4px] border px-2 py-0.5 text-[12px] font-medium leading-4 ${STATUS_STYLE[variant]}`}
    >
      <StatusIcon status={status} />
      <span>{label ?? status}</span>
    </span>
  );
}

