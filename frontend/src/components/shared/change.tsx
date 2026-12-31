import { ArrowDownRight, ArrowUpRight } from "lucide-react";

import { pnlClass, signedPct } from "@/lib/format";
import { cn } from "@/lib/utils";

/** A percentage move: signed, coloured, with a small arrow. */
export function Change({ value, className }: { value: number | null | undefined; className?: string }) {
  const Arrow = !value ? null : value > 0 ? ArrowUpRight : ArrowDownRight;
  return (
    <span className={cn("num inline-flex items-center gap-0.5 whitespace-nowrap font-medium", pnlClass(value), className)}>
      {Arrow && <Arrow aria-hidden className="size-[0.9em] shrink-0" strokeWidth={2.5} />}
      {signedPct(value)}
    </span>
  );
}
