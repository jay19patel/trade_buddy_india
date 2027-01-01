"use client";

import { useState } from "react";
import Link from "next/link";
import { useSWRConfig } from "swr";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { api } from "@/lib/api";
import { price } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { Horizon, Mode, PlanStatus, SettingsResponse, TradePlan } from "@/lib/types";

export const HORIZONS: Record<Horizon, string> = { intraday: "Intraday", swing: "Short term", long_term: "Long term" };
export const MODES: Record<Mode, string> = { paper: "PAPER", semi: "SEMI-AUTO", live: "LIVE AUTO" };

/** Which mode trades run in: on every page, at the top. */
export function ModeBadge() {
  const { data } = useApi<SettingsResponse>("/settings");
  const mode = data?.values.mode as Mode | undefined;
  return mode ? <Link href="/monitor" title="Trading mode"><Badge variant={mode === "paper" ? "primary" : mode === "semi" ? "warn" : "solid"}>{MODES[mode]}</Badge></Link> : null;
}

const TONE: Record<PlanStatus, "default" | "primary" | "profit" | "loss" | "warn"> = {
  DRAFT: "default", APPROVED: "primary", ARMED: "primary", TRIGGERED: "warn", ORDER_PLACED: "warn", OPEN: "profit", CLOSED: "default", SKIPPED: "default", EXPIRED: "default", CANCELLED: "default", FAILED: "loss",
};

export function Status({ plan }: { plan: TradePlan }) {
  return <Badge variant={TONE[plan.status]} title={plan.reason}>{plan.status}</Badge>;
}

/** When a plan buys, in one sentence. */
export function when(p: TradePlan): string {
  if (p.trigger === "time") return `${p.at} baje, agar price ₹${price(p.low)} – ₹${price(p.high)} ke beech ho`;
  const cross = `${p.since} – ${p.until} ke beech price ₹${price(p.level)} ke upar jaye`;
  return p.trigger === "price" ? cross : `${p.since} – ${p.until}: 5-min candle ₹${price(p.level)} ke upar close ho, volume ${p.volume_x}x se zyada${p.with_index ? ", aur NIFTY future VWAP ke upar ho" : ""}`;
}

/** Send a change, say how it went, and read everything it may have changed again. */
export function useAct() {
  const { mutate } = useSWRConfig();
  const [busy, setBusy] = useState(false);
  const act = async (said: string, path: string, body?: unknown, method: "POST" | "PATCH" | "DELETE" = "POST"): Promise<boolean> => {
    setBusy(true);
    try {
      await api(path, method, body ?? {});
      toast.success(said);
      return true;
    } catch (e) {
      toast.error("Nahi hua", { description: e instanceof Error ? e.message : String(e) });
      return false;
    } finally {
      await mutate((key) => typeof key === "string" && ["/trade", "/settings", "/watch", "/reports"].some((p) => key.startsWith(p)));
      setBusy(false);
    }
  };
  return { act, busy };
}
