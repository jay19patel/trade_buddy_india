"use client";

// Every finished trade, cut any way: period, strategy, market, symbol, side, or one day picked from the
// chart or the calendar. Everything below the filters follows them.

import { useState } from "react";
import { X } from "lucide-react";

import { breakdown, byHour, byKey, filterTrades, summarise, weekday, WEEKDAYS, type Filters } from "@/components/analysis/derive";
import { NoTrades, TradesGaps, useTrades } from "@/components/analysis/source";
import { TradesTable } from "@/components/analysis/trades-table";
import { Breakdown, Chips, HourBars, Kpis, MonthCalendar, PnlHistory } from "@/components/analysis/views";
import { BrokerNotice, useBroker } from "@/components/broker/connect";
import { PlanResults } from "@/components/trade/results";
import { PageHeader, SectionLabel } from "@/components/shared/page";
import { Empty, LoadError, Loading } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { day } from "@/lib/format";
import type { Trade } from "@/lib/types";

const PERIODS = [["1", "Today"], ["7", "7 days"], ["30", "30 days"], ["90", "90 days"], ["365", "1 year"], ["0", "All"]].map(([value, label]) => ({ value, label }));
const SIDES: Record<string, string> = { long: "Bought first", short: "Sold first" };
const START: Filters = { strategies: [], markets: [], symbols: [], sides: [], days: 1, day: "" };
const TOP = 10;

function Results({ all, today }: { all: Trade[]; today: string }) {
  const [f, setF] = useState(START);
  const [month, setMonth] = useState(today.slice(0, 7));
  const [everySymbol, setEverySymbol] = useState(false);
  const set = (change: Partial<Filters>) => setF((x) => ({ ...x, ...change }));
  const toggle = (key: "strategies" | "markets" | "symbols" | "sides") => (v: string) => set({ [key]: f[key].includes(v) ? f[key].filter((x) => x !== v) : [...f[key], v] });
  const pickDay = (d: string) => {
    set({ day: f.day === d ? "" : d });
    setMonth(d.slice(0, 7));
  };

  const labels = Object.fromEntries(all.map((t) => [t.strategy, t.strategy_label]));
  const options = (of: (t: Trade) => string, names: Record<string, string> = {}) => [...new Set(all.map(of))].sort().map((value) => ({ value, label: names[value] ?? value }));
  const strategies = options((t) => t.strategy, labels), markets = options((t) => t.market), sides = options((t) => t.side, SIDES);
  const rows = filterTrades(all, f, today);
  // The chart and the calendar keep every day in view, so another one can be picked.
  const anyDay = filterTrades(all, { ...f, day: "" }, today);
  const hours = byHour(rows);
  const weekdays = byKey(breakdown(rows, (t) => weekday(t.day)));
  const symbols = breakdown(rows, (t) => t.symbol);

  return (
    <>
      <Card>
        <CardContent className="space-y-3 py-4">
          <Chips label="Period" single options={PERIODS} value={[String(f.days)]} onChange={([v]) => set({ days: Number(v) })} />
          {strategies.length > 1 && <Chips label="Strategy" options={strategies} value={f.strategies} onChange={(v) => set({ strategies: v })} />}
          {markets.length > 1 && <Chips label="Market" options={markets} value={f.markets} onChange={(v) => set({ markets: v })} />}
          {sides.length > 1 && <Chips label="Side" options={sides} value={f.sides} onChange={(v) => set({ sides: v })} />}
          {(f.day || f.symbols.length > 0) && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="w-full text-[11.5px] font-medium text-muted-foreground sm:w-20">Only</span>
              {f.day && <Button size="xs" className="rounded-full" onClick={() => set({ day: "" })}>{day(f.day)} <X /></Button>}
              {f.symbols.map((s) => <Button key={s} size="xs" className="rounded-full" onClick={() => toggle("symbols")(s)}>{s} <X /></Button>)}
            </div>
          )}
        </CardContent>
      </Card>

      {!rows.length ? <Card><Empty title={f.days === 1 ? "No matching trade finished today" : "No finished trade matches"}>Widen the period or clear a filter.</Empty></Card> : (
        <>
          <Kpis s={summarise(rows)} />
          <Card>
            <CardHeader><CardTitle>Day by day</CardTitle><span className="text-xs text-muted-foreground">a bar is a day, the line is the running total; tap a bar to see only that day</span></CardHeader>
            <CardContent><PnlHistory rows={anyDay} onDay={pickDay} /></CardContent>
          </Card>
          <div className="grid gap-4 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
            <Card>
              <CardHeader><CardTitle>Calendar</CardTitle><span className="text-xs text-muted-foreground">by the day a trade closed</span></CardHeader>
              <CardContent><MonthCalendar month={month} days={byKey(breakdown(anyDay, (t) => t.day))} selected={f.day} today={today} onMonth={setMonth} onDay={pickDay} /></CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>Weekday and hour</CardTitle><span className="text-xs text-muted-foreground">when it closed, Indian time</span></CardHeader>
              <CardContent className="space-y-5">
                <Breakdown rows={WEEKDAYS.flatMap((w) => weekdays[w] ?? [])} />
                {hours.length > 0 ? <HourBars hours={hours} /> : <p className="text-[12.5px] text-muted-foreground">These trades have a date and no time, so there is no view by hour.</p>}
              </CardContent>
            </Card>
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader><CardTitle>By strategy</CardTitle></CardHeader>
              <CardContent><Breakdown rows={breakdown(rows, (t) => t.strategy)} labels={labels} onPick={toggle("strategies")} picked={f.strategies} /></CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>By market and side</CardTitle></CardHeader>
              <CardContent className="space-y-4">
                <Breakdown rows={breakdown(rows, (t) => t.market)} onPick={toggle("markets")} picked={f.markets} />
                <Breakdown rows={breakdown(rows, (t) => t.side)} labels={SIDES} onPick={toggle("sides")} picked={f.sides} />
              </CardContent>
            </Card>
          </div>
          <Card>
            <CardHeader>
              <CardTitle>By stock or index</CardTitle>
              {symbols.length > 2 * TOP && <Button size="xs" variant="ghost" onClick={() => setEverySymbol(!everySymbol)}>{everySymbol ? "Best and worst only" : `All ${symbols.length}`}</Button>}
            </CardHeader>
            <CardContent className="lg:columns-2 lg:gap-6">
              <Breakdown rows={everySymbol || symbols.length <= 2 * TOP ? symbols : [...symbols.slice(0, TOP), ...symbols.slice(-TOP)]} onPick={toggle("symbols")} picked={f.symbols} />
            </CardContent>
          </Card>
          <TradesTable rows={rows} />
        </>
      )}
    </>
  );
}

export default function PerformancePage() {
  const { data, error, isLoading, rows, source, tabs } = useTrades();
  const { data: b } = useBroker();
  return (
    <>
      <PageHeader title="Performance" description="Every finished trade after charges: by day, hour, strategy, market and stock." actions={tabs} />
      <PlanResults />
      <SectionLabel title="Your FYERS account" hint="everything traded there, by this app or by hand" />
      <LoadError error={error} />
      {b?.demo && <BrokerNotice b={b} />}
      {isLoading && <Loading rows={6} />}
      {data && <TradesGaps data={data} source={source} />}
      {data && (rows.length ? <Results key={source} all={rows} today={data.today} /> : <Card><NoTrades /></Card>)}
      <p className="text-xs text-muted-foreground">
        One closing order is one trade, matched against the oldest shares or contracts open. FYERS charges by the day, and each trade carries its part of that day&apos;s by its value. A trade you tagged keeps your tag as
        its strategy; the others go by how long they were held: the same day is intraday, up to 30 days swing, up to a year short term, longer long term. For tax use FYERS&apos; own report.
      </p>
    </>
  );
}
