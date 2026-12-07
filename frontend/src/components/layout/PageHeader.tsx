import Link from "next/link";
import { ChevronRight } from "lucide-react";
import type { ReactNode } from "react";

export interface BreadcrumbItem {
  label: string;
  href?: string;
}

export function PageHeader({
  breadcrumbs,
  title,
  description,
  actions,
}: {
  breadcrumbs: BreadcrumbItem[];
  title: string;
  description: string;
  actions?: ReactNode;
}) {
  return (
    <header className="mb-8 border-b border-[var(--jl-border)] pb-6">
      <nav aria-label="Breadcrumb" className="mb-2 flex items-center gap-1.5 text-[12px] text-[var(--jl-text-muted)]">
        {breadcrumbs.map((crumb, idx) => (
          <span key={`${crumb.label}-${idx}`} className="inline-flex items-center gap-1.5">
            {idx > 0 && <ChevronRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />}
            {crumb.href ? (
              <Link
                href={crumb.href}
                className="hover:text-[var(--jl-ink)] transition-colors duration-150"
              >
                {crumb.label}
              </Link>
            ) : (
              <span className="font-medium text-[var(--jl-text)]">{crumb.label}</span>
            )}
          </span>
        ))}
      </nav>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-[34px] font-semibold leading-[40px] tracking-[-0.02em] text-[var(--jl-ink)]">
            {title}
          </h1>
          <p className="mt-1.5 max-w-[68ch] text-[14px] leading-[22px] text-[var(--jl-text-muted)]">
            {description}
          </p>
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2.5">{actions}</div>}
      </div>
    </header>
  );
}

