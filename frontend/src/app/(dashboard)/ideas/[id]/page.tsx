"use client";

import { use, useMemo } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Plus } from "lucide-react";

import { Candles } from "@/components/research/candles";
import { PageHeader } from "@/components/shared/page";
import { LoadError, Loading } from "@/components/shared/states";
import { KV, Stat } from "@/components/shared/stat";
import { HORIZONS, useAct } from "@/components/trade/shared";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { day, num, pct, price, rupees, signedPct, signedRupees } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { DailyBar, Idea } from "@/lib/types";

export default function IdeaPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { data: i, error, isLoading } = useApi<Idea & { bars: DailyBar[] }>(`/trade/ideas/${id}`);
  const { act, busy } = useAct();
  const router = useRouter();
  const levels = useMemo(() => i && [
    { price: i.entry, title: "Entry", tone: "entry" as const }, { price: i.stop, title: "Stop", tone: "loss" as const },
    { price: i.target, title: "T1", tone: "profit" as const }, { price: i.target2, title: "T2", tone: "profit" as const },
  ], [i]);
  const bars = useMemo(() => i?.bars.slice(-130) ?? [], [i]);
  return (
    <>
      <Link href="/ideas" className="text-[13px] text-primary">← Ideas</Link>
      <LoadError error={error} />
      {isLoading && !i && <Loading rows={8} />}
      {i && (
        <>
          <PageHeader
            title={i.symbol}
            description={`${i.name} · ${HORIZONS[i.horizon]}${i.horizon === "long_term" ? " (technical only)" : ""} · ${day(i.for_day)} ke liye · score ${num(i.score, 0)}`}
            actions={<Button size="sm" disabled={busy} onClick={async () => { if (await act("Plan me jod diya: ab use approve karo", `/trade/ideas/${i.id}/plan`)) router.push("/plan"); }}><Plus /> Plan me jodo</Button>}
          />
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Target 1 par" value={signedRupees(i.profit)} valueClass="text-profit" hint={`${signedPct((100 * i.profit) / (i.entry * i.qty))} · costs ke baad`} />
            <Stat label="Stop par" value={signedRupees(i.loss)} valueClass="text-loss" hint={`${signedPct((100 * i.loss) / (i.entry * i.qty))} · costs ke baad`} />
            <Stat label="Win rate" value={i.win_rate === null ? (i.tested ? "Not enough history" : "Not validated") : pct(i.win_rate)} hint={`${i.past_trades} past trades`} />
            <Stat label="Expected value" value={i.expected === null ? "—" : signedRupees(i.expected)} hint="average per trade, costs ke baad" />
          </div>
          <Card><CardContent className="pt-5">{levels && <Candles bars={bars} levels={levels} />}</CardContent></Card>
          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader><CardTitle>Trade</CardTitle></CardHeader>
              <CardContent>
                <KV label="Entry zone" value={`₹${price(i.low)} – ₹${price(i.high)}`} /><KV label="Stop loss" value={`₹${price(i.stop)}`} /><KV label="Target 1 / Target 2" value={`₹${price(i.target)} / ₹${price(i.target2)}`} />
                <KV label="Risk : reward" value={`1 : ${num((i.target - i.entry) / (i.entry - i.stop), 1)}`} /><KV label="Quantity" value={`${i.qty} shares · ${rupees(i.qty * i.entry)}`} />
                <KV label="Kitne din" value={i.hold === 1 ? "usi din bahar" : `zyada se zyada ${i.hold} trading days`} /><KV label="Charges + slippage" value={rupees(i.costs)} />
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>Kyun</CardTitle><Link href={`/stocks/${encodeURIComponent(i.symbol)}`} className="text-[13px] text-primary">Stock page</Link></CardHeader>
              <CardContent className="space-y-3 text-[13.5px]">
                <ul className="list-disc space-y-1 pl-4">{i.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
                <p><b>Main risk:</b> {i.risk}</p>
                <p><b>Idea kab galat hai:</b> {i.invalid}</p>
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </>
  );
}
