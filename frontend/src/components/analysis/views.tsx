"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import { Bar, CartesianGrid, Cell, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { history, monthGrid, shiftMonth, WEEKDAYS, type Group, type Summary } from "@/components/analysis/derive";
import { Money } from "@/components/shared/money";
import { Stat } from "@/components/shared/stat";
import { Button } from "@/components/ui/button";
import { compact, day as dayText, num, pct, pnlClass, signedRupees } from "@/lib/format";
import { useChartTheme } from "@/lib/theme";
import type { Trade } from "@/lib/types";
import { cn } from "@/lib/utils";

const count = (n: number) => `${n} trade${n === 1 ? "" : "s"}`;

/** A row of choices that can each be on; none on means all. With `single`, always exactly one. */
export function Chips({ label, options, value, onChange, single }: {
  label: string; options: { value: string; label: string }[]; value: string[]; onChange: (v: string[]) => void; single?: boolean;
}) {
  const chip = (on: boolean) => cn("rounded-full px-3 py-1 text-[12.5px] font-medium", on ? "bg-primary text-primary-foreground" : "bg-secondary hover:bg-secondary/70");
  return (
    <div role="group" aria-label={label} className="flex min-w-0 flex-wrap items-center gap-1.5">
      <span className="w-full text-[11.5px] font-medium text-muted-foreground sm:w-20 sm:shrink-0">{label}</span>
      {!single && <button type="button" aria-pressed={!value.length} onClick={() => onChange([])} className={chip(!value.length)}>All</button>}
      {options.map((o) => {
        const on = value.includes(o.value);
        return (
          <button key={o.value} type="button" aria-pressed={on} className={chip(on)}
            onClick={() => onChange(single ? [o.value] : on ? value.filter((v) => v !== o.value) : [...value, o.value])}>
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

export function Kpis({ s }: { s: Summary }) {
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
      <Stat label="Profit and loss" value={signedRupees(s.pnl)} valueClass={pnlClass(s.pnl)} hint={`${count(s.trades)}, after charges`} />
      <Stat label="Win rate" value={pct(s.winRate, 0)} hint={`${s.wins} won, ${s.trades - s.wins} lost`} />
      <Stat label="Profit factor" value={num(s.profitFactor)} valueClass={s.profitFactor !== null && s.profitFactor < 1 ? "text-loss" : undefined} hint="won ÷ lost" />
      <Stat label="Average trade" value={s.trades ? signedRupees(s.pnl / s.trades) : "—"} valueClass={pnlClass(s.pnl)} hint={`win ${signedRupees(s.avgWin)}, loss ${signedRupees(s.avgLoss)}`} />
      <Stat label="Best day" value={signedRupees(s.bestDay?.pnl)} valueClass={pnlClass(s.bestDay?.pnl)} hint={dayText(s.bestDay?.key)} />
      <Stat label="Worst day" value={signedRupees(s.worstDay?.pnl)} valueClass={pnlClass(s.worstDay?.pnl)} hint={`${dayText(s.worstDay?.key)}; ${s.greenDays} green, ${s.redDays} red days`} />
    </div>
  );
}

/** Profit from the first trading day to the last: a bar a day and the running total, on one scale. */
export function PnlHistory({ rows, onDay }: { rows: Trade[]; onDay: (day: string) => void }) {
  const theme = useChartTheme();
  const data = history(rows);
  return (
    <div className="h-64" role="img" aria-label="Profit by day and its running total; the trades are in the table below">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke={theme.grid} />
          <XAxis dataKey="day" tickFormatter={(d: string) => dayText(d, false)} tick={{ fontSize: 11, fill: theme.text }} tickLine={false} axisLine={false} minTickGap={28} />
          <YAxis width={56} tick={{ fontSize: 11, fill: theme.text }} tickLine={false} axisLine={false} tickFormatter={compact} />
          <ReferenceLine y={0} stroke={theme.crosshair} />
          <Tooltip cursor={{ fill: theme.grid }} content={({ active, payload }) => {
            const p = active && payload?.length ? (payload[0].payload as (typeof data)[number]) : null;
            return p && (
              <div className="rounded-lg border bg-popover px-2.5 py-1.5 text-[12px]">
                <div className="text-muted-foreground">{dayText(p.day)}</div>
                <div>That day <Money value={p.pnl} /></div>
                <div>Running total <Money value={p.total} /></div>
              </div>
            );
          }} />
          <Bar dataKey="pnl" maxBarSize={18} radius={3} isAnimationActive={false} className="cursor-pointer"
            onClick={(p: { payload?: (typeof data)[number] }) => p.payload && onDay(p.payload.day)}>
            {data.map((p) => <Cell key={p.day} fill={p.pnl >= 0 ? theme.profit : theme.loss} fillOpacity={0.6} />)}
          </Bar>
          <Line dataKey="total" type="linear" stroke={theme.entry} strokeWidth={2} dot={data.length === 1} isAnimationActive={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Green or red, stronger as the day was bigger, never so strong that the amount on it cannot be read. */
function heat(pnl: number, max: number): string {
  if (!pnl || !max) return "var(--muted)";
  const strength = Math.round(12 + 43 * Math.min(1, Math.abs(pnl) / max));
  return `color-mix(in srgb, ${pnl > 0 ? "var(--profit)" : "var(--loss)"} ${strength}%, transparent)`;
}

/** One month, a cell a day with what it made or lost. A tap picks the day, a second one lets it go. */
export function MonthCalendar({ month, days, selected, today, onMonth, onDay }: {
  month: string; days: Record<string, Group>; selected: string; today: string; onMonth: (month: string) => void; onDay: (day: string) => void;
}) {
  const cells = monthGrid(month);
  const traded = cells.flatMap((d) => (d && days[d] ? [days[d]] : []));
  const max = Math.max(0, ...traded.map((g) => Math.abs(g.pnl)));
  const trades = traded.reduce((a, g) => a + g.trades, 0);
  const title = new Date(`${month}-01T00:00:00Z`).toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <div className="flex items-center gap-1">
          <Button variant="outline" size="icon-sm" className="rounded-full" onClick={() => onMonth(shiftMonth(month, -1))} aria-label="Previous month"><ChevronLeft /></Button>
          <span className="w-36 text-center text-[15px] font-semibold" aria-live="polite">{title}</span>
          <Button variant="outline" size="icon-sm" className="rounded-full" onClick={() => onMonth(shiftMonth(month, 1))} disabled={month >= today.slice(0, 7)} aria-label="Next month"><ChevronRight /></Button>
        </div>
        <span className="text-[12.5px] text-muted-foreground">
          {trades ? <><Money value={traded.reduce((a, g) => a + g.pnl, 0)} /> · {count(trades)} · {traded.filter((g) => g.pnl > 0).length} green, {traded.filter((g) => g.pnl < 0).length} red days</> : "No trade closed this month"}
        </span>
      </div>
      <div className="grid grid-cols-7 gap-1 sm:gap-1.5">
        {WEEKDAYS.map((w) => <div key={w} className="pb-0.5 text-center text-[11px] font-medium text-muted-foreground">{w}</div>)}
        {cells.map((d, i) => {
          if (!d) return <div key={`pad-${i}`} />;
          const g = days[d];
          return (
            <button key={d} type="button" disabled={!g} onClick={() => onDay(d)} aria-pressed={d === selected}
              aria-label={g ? `${dayText(d)}: ${signedRupees(g.pnl)}, ${count(g.trades)}` : dayText(d)} style={{ background: g && heat(g.pnl, max) }}
              className={cn("flex min-h-14 min-w-0 flex-col justify-between rounded-lg bg-secondary/50 p-1 text-left outline-none focus-visible:ring-2 focus-visible:ring-ring sm:min-h-16 sm:p-2",
                d > today && "opacity-40", g && "hover:ring-2 hover:ring-primary/40", d === selected && "ring-2 ring-primary")}>
              <span className={cn("text-[11.5px] font-semibold", d === today && "grid size-5 place-items-center rounded-full bg-primary text-[11px] text-primary-foreground")}>{Number(d.slice(8))}</span>
              {g && (
                <span className="min-w-0 text-right">
                  {/* A phone's cell is about 45px wide: "+1.2 L" fits there, "+₹1,20,000" does not. */}
                  <span className="num block whitespace-nowrap text-[10px] font-semibold sm:hidden">{g.pnl > 0 ? "+" : ""}{compact(g.pnl)}</span>
                  <span className="num hidden whitespace-nowrap text-[12px] font-semibold sm:block">{signedRupees(g.pnl)}</span>
                  <span className="hidden text-[10.5px] text-foreground/80 sm:block">{count(g.trades)}</span>
                </span>
              )}
            </button>
          );
        })}
      </div>
    </div>
  );
}

/** Profit by the hour a trade closed in: up from the middle line, or down. */
export function HourBars({ hours }: { hours: Group[] }) {
  const max = Math.max(1e-9, ...hours.map((g) => Math.abs(g.pnl)));
  const span = (g: Group) => `${g.key.padStart(2, "0")}:00 to ${g.key.padStart(2, "0")}:59`;
  return (
    <div className="flex gap-1">
      {hours.map((g) => {
        const said = `${span(g)}: ${g.trades ? `${signedRupees(g.pnl)}, ${count(g.trades)}, ${pct((100 * g.wins) / g.trades, 0)} won` : "no trade closed"}`;
        return (
          <div key={g.key} role="img" aria-label={said} title={said} className="min-w-0 flex-1 text-center">
            <div className="relative h-32 rounded-sm hover:bg-muted/60">
              <span className="absolute inset-x-0 top-1/2 h-px bg-border" />
              {g.trades > 0 && <span className={cn("absolute inset-x-[15%] rounded-sm", g.pnl >= 0 ? "bottom-1/2 bg-profit" : "top-1/2 bg-loss")} style={{ height: `${Math.max(2, (50 * Math.abs(g.pnl)) / max)}%` }} />}
            </div>
            <div className="num mt-1 text-[11px] text-muted-foreground">{g.key}</div>
          </div>
        );
      })}
    </div>
  );
}

/** One bar a group, profit right and loss left of the middle line; with `onPick`, a tap filters to it. */
export function Breakdown({ rows, labels, onPick, picked = [] }: { rows: Group[]; labels?: Record<string, string>; onPick?: (k: string) => void; picked?: string[] }) {
  const max = Math.max(...rows.map((g) => Math.abs(g.pnl)), 1e-9);
  return (
    <div className="space-y-1">
      {rows.map((g) => (
        <button key={g.key} type="button" disabled={!onPick} aria-pressed={onPick && picked.includes(g.key)} onClick={() => onPick?.(g.key)}
          className={cn("grid w-full grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)_5.5rem] items-center gap-3 rounded-lg px-2 py-1.5 text-left enabled:hover:bg-muted/50 disabled:cursor-default", picked.includes(g.key) && "bg-accent")}>
          <span className="min-w-0">
            <span className="block truncate text-[13px] font-medium">{labels?.[g.key] ?? g.key}</span>
            <span className="block text-[11px] text-muted-foreground">{count(g.trades)}, {pct((100 * g.wins) / g.trades, 0)} won</span>
          </span>
          <span className="relative h-2.5 rounded-full bg-muted">
            <span className="absolute inset-y-0 left-1/2 w-px bg-border" />
            <span className={cn("absolute inset-y-0 rounded-full", g.pnl >= 0 ? "left-1/2 bg-profit" : "right-1/2 bg-loss")} style={{ width: `${(50 * Math.abs(g.pnl)) / max}%` }} />
          </span>
          <Money value={g.pnl} className="text-right text-[13px]" />
        </button>
      ))}
    </div>
  );
}
