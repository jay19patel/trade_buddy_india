import { pnlClass, signedRupees } from "@/lib/format";
import { cn } from "@/lib/utils";

/** Money made or lost: signed and coloured. */
export function Money({ value, className }: { value: number | null | undefined; className?: string }) {
  return <span className={cn("num whitespace-nowrap font-medium", pnlClass(value), className)}>{signedRupees(value)}</span>;
}
