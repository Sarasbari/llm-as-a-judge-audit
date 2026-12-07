import type { ReactNode } from "react";

export interface ColumnDef<T> {
  key: string;
  header: string;
  align?: "left" | "right";
  render: (row: T) => ReactNode;
}

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  emptyMessage = "No records found.",
}: {
  columns: ColumnDef<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  emptyMessage?: string;
}) {
  if (rows.length === 0) {
    return (
      <div className="rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)] px-4 py-8 text-center text-[13px] text-[var(--jl-text-muted)]">
        {emptyMessage}
      </div>
    );
  }

  return (
    <div className="overflow-x-auto rounded-[4px] border border-[var(--jl-border)] bg-[var(--jl-paper-raised)]">
      <table className="w-full border-collapse text-left text-[13px] leading-5">
        <thead>
          <tr className="border-b border-[var(--jl-border)] bg-[#EFECE3]">
            {columns.map((col) => (
              <th
                key={col.key}
                className={`px-4 py-2.5 text-[12px] font-semibold leading-4 text-[var(--jl-text-muted)] ${
                  col.align === "right" ? "text-right" : "text-left"
                }`}
              >
                {col.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr
              key={rowKey(row)}
              className="border-b border-[var(--jl-grid)] last:border-b-0 hover:bg-[#F4F1E9]/65 transition-colors duration-150"
            >
              {columns.map((col) => (
                <td
                  key={col.key}
                  className={`px-4 py-3 align-middle ${
                    col.align === "right" ? "text-right tabular-nums" : "text-left"
                  }`}
                >
                  {col.render(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

