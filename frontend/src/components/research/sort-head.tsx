"use client";

import { ArrowDown, ArrowUp } from "lucide-react";

import { TableHead } from "@/components/ui/table";
import { cn } from "@/lib/utils";

export interface Sort {
  by: string;
  desc: boolean;
}

/** A column heading that sorts: a first click puts the largest on top, a second turns it round. */
export function SortHead({ by, label, sort, onSort, left }: { by: string; label: string; sort: Sort; onSort: (s: Sort) => void; left?: boolean }) {
  const on = sort.by === by;
  const Arrow = sort.desc ? ArrowDown : ArrowUp;
  return (
    <TableHead className={cn(!left && "text-right")} aria-sort={on ? (sort.desc ? "descending" : "ascending") : undefined}>
      <button type="button" onClick={() => onSort({ by, desc: on ? !sort.desc : !left })} className={cn("inline-flex items-center gap-1 hover:text-foreground", on && "text-foreground")}>
        {label}
        {on && <Arrow className="size-3" />}
      </button>
    </TableHead>
  );
}

/** Rows ordered by one column, those without a value always last. */
export function sorted<T>(rows: T[], sort: Sort): T[] {
  const key = sort.by as keyof T;
  return [...rows].sort((a, b) => {
    const x = a[key], y = b[key];
    if (x == null || y == null) return x == null ? (y == null ? 0 : 1) : -1;
    const order = typeof x === "string" ? x.localeCompare(String(y)) : Number(x) - Number(y);
    return sort.desc ? -order : order;
  });
}
