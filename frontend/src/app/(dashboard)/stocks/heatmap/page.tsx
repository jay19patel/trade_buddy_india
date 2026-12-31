"use client";

import { useState } from "react";
import Link from "next/link";

import { groupMove, heat } from "@/components/research/heat";
import { NoData } from "@/components/research/no-data";
import { StocksHeader } from "@/components/research/stocks-header";
import { Change } from "@/components/shared/change";
import { LoadError, Loading } from "@/components/shared/states";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { price, signedPct } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { HeatStock } from "@/lib/types";

// `full` is the move, in percent, that gets the deepest colour.
const PERIODS = {
  change_1d: { label: "1D", full: 4 }, ret_1w: { label: "1W", full: 8 }, ret_1m: { label: "1M", full: 15 }, ret_3m: { label: "3M", full: 30 }, ret_1y: { label: "1Y", full: 60 },
} as const;
type Period = keyof typeof PERIODS;
const FIRST = 15;

function SectorCard({ name, stocks, move, period, list }: { name: string; stocks: HeatStock[]; move: number | null; period: Period; list: boolean }) {
  const [all, setAll] = useState(false);
  const shown = all ? stocks : stocks.slice(0, FIRST);
  const up = stocks.filter((s) => (s[period] ?? 0) > 0).length, down = stocks.filter((s) => (s[period] ?? 0) < 0).length;
  const href = (s: HeatStock) => `/stocks/${encodeURIComponent(s.symbol)}`;
  return (
    <Card>
      <CardHeader>
        <CardTitle>{name} <Change value={move} /></CardTitle>
        <span className="num text-xs"><span className="text-profit">{up} up</span> · <span className="text-loss">{down} down</span></span>
      </CardHeader>
      <CardContent className={list ? "p-0" : "p-3"}>
        {list ? (
          <Table>
            <TableBody>
              {shown.map((s) => (
                <TableRow key={s.symbol}>
                  <TableCell className="max-w-[200px]">
                    <Link href={href(s)} className="font-medium hover:text-primary">{s.symbol}</Link>
                    <div className="truncate text-xs text-muted-foreground">{s.name}</div>
                  </TableCell>
                  <TableCell className="num text-right">{price(s.close)}</TableCell>
                  <TableCell className="text-right"><Change value={s[period]} /></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        ) : (
          <div className="grid grid-cols-[repeat(auto-fill,minmax(92px,1fr))] gap-1">
            {shown.map((s) => (
              <Link key={s.symbol} href={href(s)} title={`${s.name}, ₹${price(s.close)}`} style={{ background: heat(s[period], PERIODS[period].full) }} className="min-w-0 rounded-md bg-muted px-2 py-1.5 outline-none hover:ring-1 hover:ring-ring focus-visible:ring-2 focus-visible:ring-ring">
                <div className="truncate text-[12px] font-semibold">{s.symbol}</div>
                <div className="num text-[12px]">{signedPct(s[period], 1)}</div>
              </Link>
            ))}
          </div>
        )}
        {stocks.length > FIRST && (
          <button type="button" onClick={() => setAll(!all)} className="w-full pb-1 pt-3 text-[13px] font-medium text-primary hover:underline">
            {all ? `Show the largest ${FIRST}` : `Show all ${stocks.length}`}
          </button>
        )}
      </CardContent>
    </Card>
  );
}

export default function HeatmapPage() {
  const { data, error, isLoading } = useApi<HeatStock[]>("/research/heatmap");
  const [period, setPeriod] = useState<Period>("change_1d");
  const [as, setAs] = useState("heat");
  const groups = new Map<string, HeatStock[]>();
  for (const s of data ?? []) groups.set(s.industry, [...(groups.get(s.industry) ?? []), s]);
  const sectors = [...groups]
    .map(([name, stocks]) => ({ name, stocks, move: groupMove(stocks.map((s) => ({ mcap: s.mcap_cr, move: s[period] }))) }))
    .sort((a, b) => (b.move ?? -Infinity) - (a.move ?? -Infinity));
  return (
    <>
      <StocksHeader view="/stocks/heatmap" description="The 750 largest stocks, each in its one sector. The strongest sector first, and in it the largest company first." />
      <div className="flex flex-wrap items-center gap-3">
        <Tabs value={period} onValueChange={(v) => setPeriod(v as Period)}>
          <TabsList aria-label="Period">{Object.entries(PERIODS).map(([k, p]) => <TabsTrigger key={k} value={k}>{p.label}</TabsTrigger>)}</TabsList>
        </Tabs>
        <Tabs value={as} onValueChange={setAs}>
          <TabsList aria-label="Show as"><TabsTrigger value="heat">Heat</TabsTrigger><TabsTrigger value="list">List</TabsTrigger></TabsList>
        </Tabs>
        <span className="text-xs text-muted-foreground">Deepest colour at ±{PERIODS[period].full}%. A sector’s own move is weighted by market cap.</span>
      </div>
      <LoadError error={error} />
      {isLoading && !data && <Loading rows={10} />}
      {data && !data.length && <NoData />}
      <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-2">
        {sectors.map((s) => <SectorCard key={s.name} {...s} period={period} list={as === "list"} />)}
      </div>
    </>
  );
}
