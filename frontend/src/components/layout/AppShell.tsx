"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  BarChart3,
  BookOpen,
  Cpu,
  Database,
  FlaskConical,
  LayoutGrid,
  Menu,
  Scale,
  Settings,
  SplitSquareHorizontal,
  X,
} from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { apiFetch } from "@/lib/api/client";
import type { DashboardSummary } from "@/lib/api/types";

const PRIMARY_NAV = [
  { href: "/", label: "Overview", icon: LayoutGrid },
  { href: "/datasets", label: "Datasets", icon: Database },
  { href: "/models", label: "Models", icon: Cpu },
  { href: "/playground", label: "Playground", icon: SplitSquareHorizontal },
  { href: "/experiments", label: "Experiments", icon: FlaskConical },
  { href: "/annotation", label: "Annotation", icon: Scale },
  { href: "/runs", label: "Runs", icon: Activity },
  { href: "/analytics", label: "Analytics", icon: BarChart3 },
] as const;

const UTILITY_NAV = [
  { href: "/settings", label: "Settings", icon: Settings },
  { href: "/settings#docs", label: "Documentation", icon: BookOpen },
] as const;

function isNavActive(pathname: string, href: string): boolean {
  if (href === "/") {
    return pathname === "/";
  }
  const cleanHref = href.split("#")[0];
  return pathname === cleanHref || pathname.startsWith(`${cleanHref}/`);
}

function SidebarContent({
  pathname,
  onNavigate,
}: {
  pathname: string;
  onNavigate?: () => void;
}) {
  return (
    <div className="flex h-full flex-col justify-between bg-[var(--jl-ink)] text-[#F4F1E9]">
      <div>
        <div className="flex h-[68px] items-center justify-between border-b border-white/10 px-5">
          <Link
            href="/"
            onClick={onNavigate}
            className="font-display text-[20px] font-semibold tracking-[-0.02em] text-white"
          >
            JUDGELAB.
          </Link>
          <span className="font-mono-tech rounded-[4px] border border-white/15 bg-[var(--jl-ink-soft)] px-2 py-0.5 text-[10px] font-medium tracking-wider text-[#B7C7B2]">
            LOCAL
          </span>
        </div>

        <nav aria-label="Primary navigation" className="px-3 py-4">
          <ul className="space-y-1">
            {PRIMARY_NAV.map((item) => {
              const Icon = item.icon;
              const active = isNavActive(pathname, item.href);
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    onClick={onNavigate}
                    className={`jl-btn flex items-center gap-3 rounded-[4px] px-3 py-2 text-[13px] font-medium ${
                      active
                        ? "bg-[var(--jl-cobalt)] text-white"
                        : "text-[#C7C5BD] hover:bg-[var(--jl-ink-soft)] hover:text-white"
                    }`}
                  >
                    <Icon className="h-[18px] w-[18px] shrink-0" strokeWidth={1.75} aria-hidden="true" />
                    <span>{item.label}</span>
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>
      </div>

      <div className="border-t border-white/10 px-3 py-4">
        <ul className="space-y-1">
          {UTILITY_NAV.map((item) => {
            const Icon = item.icon;
            const active = isNavActive(pathname, item.href);
            return (
              <li key={item.href}>
                <Link
                  href={item.href}
                  onClick={onNavigate}
                  className={`jl-btn flex items-center gap-3 rounded-[4px] px-3 py-2 text-[13px] font-medium ${
                    active
                      ? "bg-[var(--jl-cobalt)] text-white"
                      : "text-[#A7A59D] hover:bg-[var(--jl-ink-soft)] hover:text-white"
                  }`}
                >
                  <Icon className="h-[18px] w-[18px] shrink-0" strokeWidth={1.75} aria-hidden="true" />
                  <span>{item.label}</span>
                </Link>
              </li>
            );
          })}
        </ul>
        <div className="mt-4 rounded-[4px] border border-white/10 bg-[var(--jl-ink-soft)] px-3 py-2">
          <div className="text-[11px] font-medium text-[#A7A59D]">Workspace Mode</div>
          <div className="font-mono-tech mt-0.5 text-[12px] text-[#F4F1E9]">
            127.0.0.1 · Single-User
          </div>
        </div>
      </div>
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);

  const { data: summary } = useQuery({
    queryKey: ["dashboard-summary"],
    queryFn: () => apiFetch<DashboardSummary>("/api/v1/dashboard/summary"),
    refetchInterval: 15_000,
  });

  const activeRun = summary?.recent_runs.find((r) => r.status === "running");

  useEffect(() => {
    if (!mobileOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMobileOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileOpen]);

  return (
    <div className="flex min-h-screen bg-[var(--jl-paper)] text-[var(--jl-text)]">
      {/* Persistent Desktop Sidebar */}
      <aside className="hidden w-[248px] shrink-0 lg:block">
        <div className="sticky top-0 h-screen">
          <SidebarContent pathname={pathname} />
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-50 flex lg:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Navigation menu"
        >
          <div
            className="fixed inset-0 bg-black/45"
            onClick={() => setMobileOpen(false)}
          />
          <div className="relative z-10 w-[264px] max-w-[80vw]">
            <button
              type="button"
              onClick={() => setMobileOpen(false)}
              aria-label="Close navigation menu"
              className="absolute right-3 top-4 rounded-[4px] p-1.5 text-[#C7C5BD] hover:bg-white/10 hover:text-white"
            >
              <X className="h-5 w-5" strokeWidth={1.75} />
            </button>
            <SidebarContent pathname={pathname} onNavigate={() => setMobileOpen(false)} />
          </div>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-[68px] items-center justify-between border-b border-[var(--jl-border)] bg-[var(--jl-paper-raised)] px-4 sm:px-6 lg:px-8">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="jl-btn rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper)] p-2 text-[var(--jl-ink)] hover:bg-[#EAE6DC] lg:hidden"
            >
              <Menu className="h-[18px] w-[18px]" strokeWidth={1.75} />
            </button>
            <span className="font-mono-tech text-[12px] text-[var(--jl-text-muted)]">
              LOCAL WORKSPACE · SQLITE WAL
            </span>
          </div>

          <div className="flex items-center gap-3">
            {activeRun && (
              <Link
                href={`/runs/${activeRun.run_id}`}
                className="font-mono-tech inline-flex items-center gap-2 rounded-[4px] border border-[#3559E8]/35 bg-[#3559E8]/10 px-2.5 py-1 text-[12px] font-medium text-[var(--jl-cobalt)] hover:bg-[#3559E8]/15"
              >
                <span className="h-2 w-2 rounded-full bg-[var(--jl-cobalt)]" />
                <span>ACTIVE: {activeRun.run_id}</span>
              </Link>
            )}
            <span className="hidden text-[12px] text-[var(--jl-text-muted)] sm:inline">
              Evaluate the evaluators.
            </span>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1520px] flex-1 px-4 py-8 sm:px-6 lg:px-8">
          {children}
        </main>
      </div>
    </div>
  );
}

