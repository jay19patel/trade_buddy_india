"use client";

// All of it on one page: the balance, today, the open positions, what needs doing, and the month.

import { useState } from "react";
import Link from "next/link";

import { breakdown, byKey } from "@/components/analysis/derive";
import { NoTrades, TradesGaps, useTrades } from "@/components/analysis/source";
import { TradeRows } from "@/components/analysis/trades-table";
import { Breakdown, MonthCalendar, PnlHistory } from "@/components/analysis/views";
import { BrokerNotice, useBroker } from "@/components/broker/connect";
import { OrderRows } from "@/components/broker/orders";
import { PositionRows } from "@/components/broker/positions";
import { PageHeader } from "@/components/shared/page";
import { Stat } from "@/components/shared/stat";
import { Empty, LoadError, Loading, Notice } from "@/components/shared/states";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { day, pnlClass, rupees, signedRupees } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { BrokerOrderPage, Portfolio } from "@/lib/types";

const sum = (v: number[]) => v.reduce((a, x) => a + x, 0);

function More({ href, children }: { href: string; children: string }) {
  return <Link href={href} className="text-[12.5px] font-medium text-primary hover:underline">{children}</Link>;
}

export default function DashboardPage() {
  const { data: b } = useBroker();
  const portfolio = useApi<Portfolio>("/holdings");
  const orders = useApi<BrokerOrderPage>("/broker/orders?size=5", { refreshInterval: 15_000 });
  const { data, error, isLoading, rows, source, tabs } = useTrades();
  const [month, setMonth] = useState<string | null>(null);
  const [picked, setPicked] = useState("");

  const p = portfolio.data, open = b?.positions.filter((x) => x.side !== "closed") ?? [];
  const today = data?.today ?? "", shown = month ?? today.slice(0, 7);
  const ofMonth = rows.filter((t) => t.day.startsWith(shown)), ofDay = rows.filter((t) => t.day === picked);
  const now = (b?.connected || b?.demo) && b.at !== null ? sum(b.positions.map((x) => x.pnl)) : null;
  const held = b?.holdings ?? [], made = sum(ofMonth.map((t) => t.pnl));
  const urgent = p?.todo.filter((t) => t.when === "today") ?? [];

  return (
    <>
      <PageHeader title="Dashboard" description="Your balance, today's positions, what needs doing, and how the month is going." actions={tabs} />
      <LoadError error={error ?? portfolio.error} />
      <BrokerNotice b={b} />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {b?.funds
          ? <Stat label="Available in FYERS" value={rupees(b.funds.available)} hint={`${rupees(b.funds.used)} in use of ${rupees(b.funds.total)}`} />
          : <Stat label="Available balance" value={rupees(p?.cash)} hint="from the Portfolio page" />}
        <Stat label="Today's positions" value={signedRupees(now)} valueClass={pnlClass(now)} hint={now === null ? "after today's FYERS login" : `${open.length} open, before charges`} />
        <Stat label={shown === today.slice(0, 7) ? "Booked this month" : "Booked that month"} value={signedRupees(data && made)} valueClass={pnlClass(made)} hint={`${ofMonth.length} finished trade${ofMonth.length === 1 ? "" : "s"}`} />
        {held.length || !p
          ? <Stat label="Shares held" value={rupees(sum(held.map((h) => h.value)))} hint={`${signedRupees(sum(held.map((h) => h.pnl)))} since bought`} />
          : <Stat label="In the market" value={rupees(p.invested)} hint={`${p.positions.length} entered by hand, at cost`} />}
      </div>

      {urgent.length > 0 && (
        <Card>
          <CardHeader><CardTitle>To do today</CardTitle><More href="/portfolio">All of it</More></CardHeader>
          <CardContent className="space-y-2">{urgent.map((t) => <Notice key={t.text} tone={t.tone}>{t.text}</Notice>)}</CardContent>
        </Card>
      )}

      {open.length > 0 && (
        <Card>
          <CardHeader><CardTitle>Open positions</CardTitle><More href="/positions">All positions</More></CardHeader>
          <CardContent className="p-0"><PositionRows rows={open.slice(0, 8)} /></CardContent>
        </Card>
      )}

      {isLoading && <Loading rows={6} />}
      {data && !rows.length && <Card><NoTrades /></Card>}
      {data && rows.length > 0 && (
        <>
          <TradesGaps data={data} source={source} />
          <div className="grid gap-4 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
            <Card>
              <CardHeader><CardTitle>Calendar</CardTitle><More href="/performance">Performance</More></CardHeader>
              <CardContent><MonthCalendar month={shown} days={byKey(breakdown(rows, (t) => t.day))} selected={picked} today={today} onMonth={setMonth} onDay={(d) => setPicked(d === picked ? "" : d)} /></CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>The month by strategy</CardTitle></CardHeader>
              <CardContent>
                {ofMonth.length ? <Breakdown rows={breakdown(ofMonth, (t) => t.strategy)} labels={Object.fromEntries(rows.map((t) => [t.strategy, t.strategy_label]))} /> : <Empty title="No trade closed this month" />}
              </CardContent>
            </Card>
          </div>
          {picked && (
            <Card>
              <CardHeader><CardTitle>{day(picked)}</CardTitle></CardHeader>
              <CardContent className="p-0"><TradeRows rows={ofDay} /></CardContent>
            </Card>
          )}
          <Card>
            <CardHeader><CardTitle>Day by day</CardTitle><span className="text-xs text-muted-foreground">a bar is a day, the line is the running total</span></CardHeader>
            <CardContent><PnlHistory rows={rows} onDay={(d) => { setPicked(d); setMonth(d.slice(0, 7)); }} /></CardContent>
          </Card>
        </>
      )}

      {!!orders.data?.rows.length && (
        <Card>
          <CardHeader><CardTitle>Latest orders</CardTitle><More href="/orders">All orders</More></CardHeader>
          <CardContent className="p-0"><OrderRows rows={orders.data.rows} /></CardContent>
        </Card>
      )}
    </>
  );
}
