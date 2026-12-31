import { Badge } from "@/components/ui/badge";
import type { Phase as PhaseName } from "@/lib/types";

const TONE = { leading: "profit", improving: "primary", weakening: "warn", lagging: "loss" } as const;

/** Where a sector stands against the Nifty. */
export function Phase({ phase }: { phase: PhaseName | null }) {
  return phase ? <Badge variant={TONE[phase]}>{phase}</Badge> : <span className="text-muted-foreground">—</span>;
}
