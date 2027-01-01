"use client";

import { Eye, EyeOff } from "lucide-react";

import { useAct } from "@/components/trade/shared";
import { Button } from "@/components/ui/button";
import { useApi } from "@/lib/live";
import type { Watched } from "@/lib/types";

/** Put a stock on the watchlist, or take it off. */
export function WatchButton({ symbol }: { symbol: string }) {
  const { data } = useApi<Watched[]>("/watch");
  const { act, busy } = useAct();
  if (!data) return null;
  return data.some((w) => w.symbol === symbol)
    ? <Button size="sm" variant="outline" disabled={busy} onClick={() => act(`${symbol} removed from the watchlist`, `/watch/${encodeURIComponent(symbol)}`, undefined, "DELETE")}><EyeOff /> Remove from watchlist</Button>
    : <Button size="sm" variant="outline" disabled={busy} onClick={() => act(`${symbol} added to the watchlist`, "/watch", { symbol })}><Eye /> Add to watchlist</Button>;
}
