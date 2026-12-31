"use client";

import { useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";

import { IndexChart } from "@/components/research/index-chart";
import { Range, Record, TONE } from "@/components/research/insights";
import { Phase } from "@/components/research/phase";
import { SortHead, sorted, type Sort } from "@/components/research/sort-head";
import { Change } from "@/components/shared/change";
import { PageHeader } from "@/components/shared/page";
import { Stat } from "@/components/shared/stat";
import { Empty, LoadError, Loading } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { day, num, pct, price } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { Screen, SectorDetail } from "@/lib/types";

const TREND = { uptrend: "profit", pullback: "warn", recovering: "primary", downtrend: "loss" } as const;

export default function SectorPage() {
  const name = decodeURIComponent(useParams<{ name: string }>().name);
  const { data: s, error, isLoading } = useApi<SectorDetail>(`/research/sectors/${encodeURIComponent(name)}`);
  const { data: screens } = useApi<Screen[]>("/research/screens");
  const [sort, setSort] = useState<Sort>({ by: "vs_sector", desc: true });
  const head = (by: string, label: string, left = false) => <SortHead by={by} label={label} sort={sort} onSort={setSort} left={left} />;
  return (
    <>
      <PageHeader
        title={name}
        description={s && `At the close of ${day(s.day)}`}
        actions={s && <><span className="num text-[22px] font-bold">{price(s.close)}</span><Change value={s.change_pct} className="text-[15px]" /><Phase phase={s.phase} /></>}
      />
      <LoadError error={error} />
      {isLoading && !s && <Loading rows={8} />}
      {s && (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="One month" value={<Change value={s.ret_1m} />} />
            <Stat label="Three months" value={<Change value={s.ret_3m} />} />
            <Stat label="Stocks above their 50-day average" value={s.measured ? `${s.above_50d} of ${s.measured}` : "—"} />
            <Stat label="On heavy volume in the last session" value={s.stocks ? `${s.busy} of ${s.stocks}` : "—"} hint="1.5× their 20-day average or more" />
          </div>
          <Card>
            <CardHeader>
              <CardTitle>What the data says</CardTitle>
              <span className="text-xs text-muted-foreground">the usual reading, not a forecast</span>
            </CardHeader>
            <CardContent className="grid gap-6 xl:grid-cols-2">
              <div>
                <div className="flex items-start gap-3 text-[13px]">
                  <Badge variant={TONE[s.lean]}>{s.lean}</Badge>
                  <div>{s.reading} {s.stocks > 0 && `${s.up} of its stocks rose and ${s.down} fell in the last session. `}<Record r={s.record} rose="it had beaten the Nifty" /></div>
                </div>
                <p className="mt-2 text-xs text-muted-foreground">Bullish or bearish only when the index and most of its stocks agree. The past here is about one year of overlapping days: a hint, not proof.</p>
                <div className="mt-3"><IndexChart data={s.history} /></div>
              </div>
              {s.expected_range.length > 0 && <Range title="Usual range, either way" range={s.expected_range} source="its own last 20 sessions" />}
            </CardContent>
          </Card>
          <Card className="overflow-hidden">
            <CardHeader>
              <CardTitle>Its stocks</CardTitle>
              <span className="text-xs text-muted-foreground">“Per 1%” is how much the stock has moved for each 1% of the index, over a year</span>
            </CardHeader>
            <CardContent className="p-0">
              {!s.listed ? <Empty title="Its stocks are not known">NSE publishes this index, but no list of its stocks that could be trusted was found.</Empty> : !s.members.length ? <Empty title="The list of stocks is not downloaded yet">Run “Download the day’s NSE data” on <Link href="/system" className="font-medium text-primary hover:underline">Data &amp; system</Link>, or wait for tonight’s.</Empty> : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      {head("symbol", "Stock", true)}{head("trend", "Trend", true)}{head("close", "Price")}{head("change_1d", "1D")}{head("ret_1m", "1M")}{head("vs_sector", "1M over index")}
                      {head("sector_beta", "Per 1%")}{head("rs", "Strength")}{head("volume_ratio", "Volume")}{head("deliv_pct", "Delivery")}<TableHead>Passes</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {sorted(s.members, sort).map((m) => (
                      <TableRow key={m.symbol}>
                        <TableCell className="max-w-[200px]">
                          <Link href={`/stocks/${encodeURIComponent(m.symbol)}`} className="font-medium hover:text-primary">{m.symbol}</Link>
                          <div className="truncate text-xs text-muted-foreground">{m.name}</div>
                        </TableCell>
                        <TableCell>{m.trend ? <Badge variant={TREND[m.trend]}>{m.trend}</Badge> : "—"}</TableCell>
                        <TableCell className="num text-right">{price(m.close)}</TableCell>
                        {[m.change_1d, m.ret_1m, m.vs_sector].map((v, i) => <TableCell key={i} className="text-right"><Change value={v} /></TableCell>)}
                        <TableCell className="num text-right">{m.sector_beta === null ? "—" : `${num(m.sector_beta)}%`}</TableCell>
                        <TableCell className="num text-right">{num(m.rs, 0)}</TableCell>
                        <TableCell className="num text-right">{m.volume_ratio === null ? "—" : `${num(m.volume_ratio, 1)}×`}</TableCell>
                        <TableCell className="num text-right">{pct(m.deliv_pct, 0)}</TableCell>
                        <TableCell><span className="flex gap-1">{(screens ?? []).filter((x) => m[x.name] !== null).map((x) => <Badge key={x.name}>{x.label}</Badge>)}</span></TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
              <p className="px-5 py-4 text-xs text-muted-foreground">The screens under “Passes” have not been backtested: a place to start looking, not advice.</p>
            </CardContent>
          </Card>
        </>
      )}
    </>
  );
}
