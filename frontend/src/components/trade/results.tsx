"use client";

// What the trade plans made: paper and real money apart, and each plan against what came of it.

import { useState } from "react";
import { Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { Money } from "@/components/shared/money";
import { SectionLabel } from "@/components/shared/page";
import { Empty, LoadError, Loading } from "@/components/shared/states";
import { Stat } from "@/components/shared/stat";
import { Status } from "@/components/trade/shared";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { compact, dateTime, day, pct, pnlClass, price, rupees, signedRupees } from "@/lib/format";
import { useApi } from "@/lib/live";
import { useChartTheme } from "@/lib/theme";
import type { TradeResults } from "@/lib/types";

export function PlanResults() {
  const { data, error, isLoading } = useApi<TradeResults>("/trade/results");
  const [kind, setKind] = useState<"paper" | "real">("paper");
  const theme = useChartTheme();
  const r = data?.[kind];
  const plans = (data?.plans ?? []).filter((p) => (kind === "paper" ? p.mode === "paper" || p.mode === "" : p.mode === "semi" || p.mode === "live"));
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <SectionLabel title="Trade plan ke results" hint="charges kaat kar" />
        <Tabs value={kind} onValueChange={(v) => setKind(v as "paper" | "real")}>
          <TabsList><TabsTrigger value="paper" className="flex-none">Paper</TabsTrigger><TabsTrigger value="real" className="flex-none">Real money</TabsTrigger></TabsList>
        </Tabs>
      </div>
      <LoadError error={error} />
      {isLoading && !data && <Loading rows={3} />}
      {r && (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Stat label="Net P&L" value={signedRupees(r.pnl)} valueClass={pnlClass(r.pnl)} />
          <Stat label="Win rate" value={pct(r.win_rate)} hint={`${r.trades} trades`} />
          <Stat label="Max drawdown" value={rupees(r.max_drawdown)} hint="sabse badi giravat" />
          <Stat label="Expected (backtest)" value={r.strategies.length && r.strategies.every((s) => s.expected !== null) ? signedRupees(r.strategies.reduce((a, s) => a + (s.expected ?? 0), 0)) : "—"} hint="jitna plan ne socha tha" />
        </div>
      )}
      {r && r.curve.length > 1 && (
        <Card>
          <CardHeader><CardTitle>Running total</CardTitle></CardHeader>
          <CardContent>
            <div className="h-48" role="img" aria-label="Running total of finished trades; the trades are in the table below">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={r.curve} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
                  <XAxis dataKey="at" hide />
                  <YAxis width={56} tick={{ fontSize: 11, fill: theme.text }} tickLine={false} axisLine={false} tickFormatter={compact} />
                  <ReferenceLine y={0} stroke={theme.crosshair} />
                  <Tooltip content={({ active, payload }) => active && payload?.length ? <div className="rounded-lg border bg-popover px-2.5 py-1.5 text-[12px]">{dateTime(payload[0].payload.at)} <Money value={payload[0].payload.total} /></div> : null} />
                  <Line dataKey="total" type="linear" stroke={theme.entry} strokeWidth={2} dot={false} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>
      )}
      {data && (
        <Card>
          <CardHeader><CardTitle>Plan vs actual</CardTitle><span className="text-xs text-muted-foreground">pichhle 60 din</span></CardHeader>
          <CardContent className="p-0">
            {!plans.length ? <Empty title="Abhi koi plan poora nahi hua">Plan approve karo. Trade band hone par uska hisaab yahan aayega.</Empty> : (
              <Table>
                <TableHeader><TableRow><TableHead>Din</TableHead><TableHead>Stock</TableHead><TableHead>Status</TableHead><TableHead className="text-right">Plan entry</TableHead><TableHead className="text-right">Actual entry</TableHead><TableHead className="text-right">Plan target</TableHead><TableHead className="text-right">Actual exit</TableHead><TableHead className="text-right">Net P&L</TableHead><TableHead>Kyun</TableHead></TableRow></TableHeader>
                <TableBody>
                  {plans.map((p) => (
                    <TableRow key={p.id}>
                      <TableCell className="num text-muted-foreground">{day(p.day, false)}</TableCell><TableCell className="font-medium">{p.symbol}</TableCell><TableCell><Status plan={p} /></TableCell>
                      <TableCell className="num text-right">{price(p.level ?? (p.low + p.high) / 2)}</TableCell><TableCell className="num text-right">{price(p.entry_price)}</TableCell>
                      <TableCell className="num text-right">{price(p.target)}</TableCell><TableCell className="num text-right">{price(p.exit_price)}</TableCell>
                      <TableCell className="text-right"><Money value={p.pnl} /></TableCell><TableCell className="min-w-[220px] whitespace-normal text-xs text-muted-foreground">{p.reason}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>
      )}
    </>
  );
}
