"use client";

import { useState } from "react";
import Link from "next/link";

import { Empty, Notice } from "@/components/shared/states";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { day } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { Trade, Trades } from "@/lib/types";

/** Finished trades from one place at a time. The same trade may be in both, so they are never added up. */
export function useTrades() {
  const { data, error, isLoading } = useApi<Trades>("/broker/trades", { refreshInterval: 60_000 });
  const [picked, setPicked] = useState<Trade["source"] | null>(null);
  const has = (s: Trade["source"]) => !!data?.trades.some((t) => t.source === s);
  const source = picked ?? (has("fyers") || !has("hand") ? "fyers" : "hand");
  const rows = (data?.trades ?? []).filter((t) => t.source === source);
  const tabs = has("fyers") && has("hand") && (
    <Tabs value={source} onValueChange={(v) => setPicked(v as Trade["source"])}>
      <TabsList><TabsTrigger value="fyers">FYERS</TabsTrigger><TabsTrigger value="hand">Entered by hand</TabsTrigger></TabsList>
    </Tabs>
  );
  return { data, error, isLoading, rows, source, tabs };
}

/** What the figures leave out, so none of them is taken for more than it is. */
export function TradesGaps({ data, source }: { data: Trades; source: Trade["source"] }) {
  if (source === "hand") return null;
  const late = data.trades.some((t) => t.source === "fyers" && (!data.charged_to || t.day > data.charged_to));
  const said = [
    data.unmatched > 0 && `${data.unmatched} sale${data.unmatched === 1 ? "" : "s"} of shares bought before the history begins ${data.unmatched === 1 ? "is" : "are"} left out: what they cost is not known.`,
    data.unsettled > 0 && `${data.unsettled} expired contract${data.unsettled === 1 ? "" : "s"} left out: NSE's files do not say what ${data.unsettled === 1 ? "it was" : "they were"} worth at expiry.`,
    late && `Charges are in ${data.charged_to ? `up to ${day(data.charged_to)}` : "for no day yet"}; later trades are before charges.`,
  ].filter(Boolean);
  return said.length ? <Notice>{said.join(" ")}</Notice> : null;
}

export function NoTrades() {
  return (
    <Empty title="No finished trades yet">
      They appear here once <Link href="/settings#fyers" className="text-primary hover:underline">FYERS is connected</Link>, or when you close one on the <Link href="/portfolio" className="text-primary hover:underline">Portfolio</Link> page.
    </Empty>
  );
}
