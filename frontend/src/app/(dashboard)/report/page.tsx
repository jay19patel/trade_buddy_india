"use client";

// The day in one look: the market's mood, the strongest sectors, and what to do tomorrow.

import Link from "next/link";
import { ArrowRight } from "lucide-react";

import { Phase } from "@/components/research/phase";
import { PageHeader } from "@/components/shared/page";
import { Empty, LoadError, Loading, Notice } from "@/components/shared/states";
import { HORIZONS, Status, when } from "@/components/trade/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { day, num, price, rupees, signedPct } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { Ideas, Plans, Sector } from "@/lib/types";

const MOOD = { bullish: ["profit", "Bullish"], bearish: ["loss", "Bearish"], sideways: ["warn", "Sideways"] } as const;

export default function ReportPage() {
  const { data, error, isLoading } = useApi<Ideas>("/trade/ideas");
  const { data: plan } = useApi<Plans>("/trade/plans");
  const { data: sectors } = useApi<{ rows: Sector[] }>("/research/sectors");
  const top = [...(sectors?.rows ?? [])].filter((s) => s.score !== null).sort((a, b) => (b.score ?? 0) - (a.score ?? 0)).slice(0, 5);
  const plans = plan?.plans.filter((p) => p.status !== "CANCELLED") ?? [];
  return (
    <>
      <PageHeader title="Aaj Ka Report" description={data?.day ? `${day(data.day)} ke NSE data se. Agla trading day: ${day(data.for_day)}.` : "Market ka haal, aur kal kya karna hai"} />
      <LoadError error={error} />
      {isLoading && !data && <Loading rows={8} />}
      {data && !data.day && <Card><Empty title="Data not available">Data & system page par “Download the last 400 days” chalao. Uske baad report yahan banegi.</Empty></Card>}
      {data?.day && data.stale && <Notice tone="loss"><b>Data purana hai.</b> Sabse naya data {day(data.day)} ka hai, isliye naya plan nahi banega. <Link className="underline" href="/system">Data & system</Link> dekho.</Notice>}
      {data?.mood && (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader><CardTitle>Market mood</CardTitle><Badge variant={MOOD[data.mood.mood][0]}>{MOOD[data.mood.mood][1]}</Badge></CardHeader>
            <CardContent className="space-y-3">
              <p className="text-[15px] font-semibold">{data.mood.advice}</p>
              <ul className="space-y-1.5 text-[13px]">
                {data.mood.parts.map((p) => (
                  <li key={p.name} className="flex items-start gap-2">
                    <Badge variant={!p.points ? "default" : p.points > 0 ? "profit" : "loss"} className="w-8">{p.points === null ? "—" : p.points > 0 ? `+${p.points}` : p.points}</Badge>
                    <span>{p.text}</span>
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Top sectors</CardTitle><Link href="/stocks/sectors" className="text-[13px] text-primary">Sab dekho</Link></CardHeader>
            <CardContent className="space-y-1">
              {!top.length && <p className="text-[13px] text-muted-foreground">Data not available</p>}
              {top.map((s) => (
                <Link key={s.name} href={`/stocks/sectors/${encodeURIComponent(s.name)}`} className="flex items-center gap-3 border-b border-separator py-2 text-[13.5px] last:border-0">
                  <span className="num w-8 font-bold">{num(s.score, 0)}</span><span className="flex-1 font-medium">{s.name.replace(/^nifty /i, "")}</span><Phase phase={s.phase} /><span className="num w-16 text-right">{signedPct(s.ret_1m, 1)}</span>
                </Link>
              ))}
            </CardContent>
          </Card>
        </div>
      )}
      {data?.day && (
        <Card>
          <CardHeader><CardTitle>Kal kya karna hai{plan ? ` · ${day(plan.day)}` : ""}</CardTitle><Button asChild size="sm"><Link href="/plan">Plan kholo <ArrowRight /></Link></Button></CardHeader>
          <CardContent>
            {plan && !plans.length && <Empty title="Koi trade plan nahi hai">Aaj ke rules se koi setup pass nahi hua. Trade na karna bhi ek faisla hai.</Empty>}
            {plans.map((p) => (
              <div key={p.id} className="border-b border-separator py-3 text-[13.5px] last:border-0">
                <div className="flex flex-wrap items-center gap-2"><b>{p.symbol}</b><Badge>{HORIZONS[p.horizon]}</Badge><Status plan={p} /></div>
                <p className="mt-1 text-muted-foreground">{when(p)}. {p.qty} shares, stop ₹{price(p.stop)}, target ₹{price(p.target)}. Risk {rupees(p.risk_rupees)}.</p>
              </div>
            ))}
            {plans.some((p) => p.status === "DRAFT") && <Notice className="mt-3">DRAFT trade apne aap nahi chalega. Plan page par Approve karo.</Notice>}
          </CardContent>
        </Card>
      )}
      <p className="text-xs text-muted-foreground">Ye rules par bani research hai, salah nahi. Loss ho sakta hai.</p>
    </>
  );
}
