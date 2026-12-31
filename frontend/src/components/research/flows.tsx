"use client";

import { Area, AreaChart, Bar, BarChart, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { heat, longShare } from "@/components/research/heat";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { crore, day, num, pct } from "@/lib/format";
import { useChartTheme } from "@/lib/theme";
import type { MarketData, Participant } from "@/lib/types";
import { cn } from "@/lib/utils";

const WHO = ["FII", "DII", "Pro", "Client"] as const;
// Long and short are positions, not money: green and red stay for gains and losses.
const LONG = "var(--primary)";
const SHORT = "var(--warn)";

function Tip({ value, date }: { value: string; date: string }) {
  return (
    <div className="num rounded-lg border bg-popover px-2.5 py-1.5 text-[12px]">
      <span className="font-semibold">{value}</span> <span className="text-muted-foreground">{day(date)}</span>
    </div>
  );
}

/** Parts of a whole as one thin bar; the numbers are in the words beside it. */
export function SplitBar({ parts, className }: { parts: { label: string; value: number; color: string }[]; className?: string }) {
  const label = parts.map((p) => `${p.label} ${num(p.value, 0)}`).join(", ");
  return (
    <div role="img" aria-label={label} title={label} className={cn("flex h-2 gap-0.5 overflow-hidden rounded-full", className)}>
      {parts.filter((p) => p.value > 0).map((p) => <div key={p.label} style={{ flex: `${p.value} 0 0`, background: p.color }} />)}
    </div>
  );
}

export function Breadth({ b }: { b: MarketData["breadth"] }) {
  const flat = Math.max(0, b.stocks - b.advances - b.declines);
  const above = b.above_200d_pct;
  return (
    <div className="grid gap-5 rounded-[20px] bg-card px-4 py-3.5 sm:grid-cols-2">
      <div>
        <div className="num mb-2 flex justify-between gap-2 text-[12px] text-muted-foreground">
          <span>{num(b.advances, 0)} up</span><span>{num(flat, 0)} unchanged</span><span>{num(b.declines, 0)} down</span>
        </div>
        <SplitBar parts={[
          { label: "Up", value: b.advances, color: "var(--profit)" }, { label: "Unchanged", value: flat, color: "var(--chart-ref)" },
          { label: "Down", value: b.declines, color: "var(--loss)" },
        ]} />
      </div>
      {above !== null && (
        <div>
          <div className="num mb-2 flex justify-between gap-2 text-[12px] text-muted-foreground"><span>Above their 200-day average: {pct(above, 0)}</span><span>the mark is half</span></div>
          <div className="relative">
            <SplitBar parts={[{ label: "Above %", value: above, color: LONG }, { label: "Below %", value: 100 - above, color: "var(--muted)" }]} />
            <div aria-hidden className="absolute -inset-y-1 left-1/2 w-0.5 -translate-x-1/2 bg-foreground" />
          </div>
        </div>
      )}
    </div>
  );
}

/** Net cash bought or sold a day, FII and DII each on the same scale. */
export function CashBars({ flows }: { flows: MarketData["cash_flows"] }) {
  const theme = useChartTheme();
  const top = Math.max(...flows.map((f) => Math.abs(f.net_cr)));
  return (
    <div className="grid grid-cols-2 gap-4 border-b border-separator p-5">
      {["FII", "DII"].map((who) => {
        const rows = flows.filter((f) => f.who === who).reverse();
        return (
          <div key={who} className="min-w-0">
            <div className="text-[12px] text-muted-foreground">{who} net, by day</div>
            <div className="h-24" role="img" aria-label={`${who} net cash by day; the figures are in the table below`}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={rows} margin={{ top: 6, right: 0, bottom: 0, left: 0 }}>
                  <XAxis dataKey="day" hide />
                  <YAxis domain={[-top, top]} hide />
                  <Tooltip cursor={{ fill: theme.grid }} content={({ active, payload }) => (active && payload?.length ? <Tip value={crore(payload[0].payload.net_cr)} date={payload[0].payload.day} /> : null)} />
                  <ReferenceLine y={0} stroke={theme.crosshair} />
                  <Bar dataKey="net_cr" maxBarSize={24} radius={[4, 4, 0, 0]} isAnimationActive={false}>
                    {rows.map((r) => <Cell key={r.day} fill={r.net_cr >= 0 ? theme.profit : theme.loss} />)}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function LongShare({ long, short }: { long: number; short: number }) {
  const share = longShare(long, short);
  return share === null ? "—" : (
    <div className="flex items-center justify-end gap-2">
      <SplitBar className="w-20" parts={[{ label: "Long", value: long, color: LONG }, { label: "Short", value: short, color: SHORT }]} />
      <span className="w-9">{pct(share, 0)}</span>
    </div>
  );
}

/** Each group's long share of index futures over the stored history: four panels, one scale. */
export function PositionTrend({ history }: { history: MarketData["participant_history"] }) {
  const theme = useChartTheme();
  return (
    <div className="grid gap-5 sm:grid-cols-2">
      {WHO.map((who) => (
        <div key={who} className="min-w-0">
          <div className="flex items-baseline justify-between text-[13px]">
            <span className="font-medium">{who}</span>
            <span className="num font-semibold">{pct(history.at(-1)?.[who], 0)} long</span>
          </div>
          <div className="h-28" role="img" aria-label={`${who}: long share of index futures by day`}>
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={history} margin={{ top: 6, right: 0, bottom: 0, left: 0 }}>
                <XAxis dataKey="day" tickFormatter={(d: string) => day(d, false)} tick={{ fill: theme.text, fontSize: 11 }} tickLine={false} axisLine={false} minTickGap={60} />
                <YAxis domain={[0, 100]} ticks={[0, 50, 100]} width={42} tickFormatter={(v: number) => `${v}%`} tick={{ fill: theme.text, fontSize: 11 }} tickLine={false} axisLine={false} />
                <Tooltip cursor={{ stroke: theme.crosshair }} content={({ active, payload }) => (active && payload?.length ? <Tip value={`${pct(payload[0].payload[who])} long`} date={payload[0].payload.day} /> : null)} />
                <ReferenceLine y={50} stroke={theme.text} strokeDasharray="6 4" />
                <Area dataKey={who} type="linear" stroke={theme.entry} strokeWidth={2} fill={theme.entry} fillOpacity={0.1} isAnimationActive={false} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>
      ))}
    </div>
  );
}

const HELD: [string, (p: Participant) => number | null][] = [
  ["Index futures", (p) => longShare(p.fut_index_long, p.fut_index_short)],
  ["Stock futures", (p) => longShare(p.fut_stock_long, p.fut_stock_short)],
  ["Index calls", (p) => longShare(p.call_index_long, p.call_index_short)],
  ["Index puts", (p) => longShare(p.put_index_long, p.put_index_short)],
];

export function PositionHeatmap({ rows }: { rows: Participant[] }) {
  return (
    <Table>
      <TableHeader>
        <TableRow><TableHead>Who</TableHead>{HELD.map(([label]) => <TableHead key={label} className="text-right">{label}</TableHead>)}</TableRow>
      </TableHeader>
      <TableBody>
        {WHO.flatMap((who) => rows.filter((p) => p.who === who)).map((p) => (
          <TableRow key={p.who}>
            <TableCell className="font-medium">{p.who}</TableCell>
            {HELD.map(([label, share]) => {
              const v = share(p);
              return <TableCell key={label} className="num text-right" style={{ background: heat(v === null ? null : v - 50, 50, LONG, SHORT) }}>{pct(v, 0)}</TableCell>;
            })}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
