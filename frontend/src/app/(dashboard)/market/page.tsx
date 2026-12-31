"use client";

import Link from "next/link";

import { Deals } from "@/components/research/deals";
import { Breadth, CashBars, LongShare, PositionHeatmap, PositionTrend } from "@/components/research/flows";
import { heat } from "@/components/research/heat";
import { IndexChart } from "@/components/research/index-chart";
import { DataSays, InsightNote } from "@/components/research/insights";
import { NoData } from "@/components/research/no-data";
import { Change } from "@/components/shared/change";
import { PageHeader, SectionLabel } from "@/components/shared/page";
import { Stat } from "@/components/shared/stat";
import { Empty, LoadError, Loading } from "@/components/shared/states";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { crore, day, num, pct, pnlClass, price, signedPct } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { IndexRow, Market, MarketData, Mover } from "@/lib/types";
import { cn } from "@/lib/utils";

function Movers({ title, rows, hint = "₹10 cr or more traded a day" }: { title: string; rows: Mover[]; hint?: string }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <span className="text-xs text-muted-foreground">{hint}</span>
      </CardHeader>
      <CardContent className="p-0">
        {!rows.length ? (
          <Empty title="Nothing to show" />
        ) : (
          <Table>
            <TableBody>
              {rows.map((m) => (
                <TableRow key={m.symbol}>
                  <TableCell className="max-w-[220px]">
                    <Link href={`/stocks/${encodeURIComponent(m.symbol)}`} className="font-medium hover:text-primary">{m.symbol}</Link>
                    <div className="truncate text-xs text-muted-foreground">{m.name}</div>
                  </TableCell>
                  <TableCell className="num text-right">{price(m.close)}</TableCell>
                  <TableCell className="text-right"><Change value={m.change_1d} /></TableCell>
                  {m.turnover_cr === undefined
                    ? <TableCell className="num text-right text-muted-foreground" title="Volume against its 20-day average">{m.volume_ratio ? `${num(m.volume_ratio, 1)}× vol` : "—"}</TableCell>
                    : <TableCell className="num text-right text-muted-foreground" title="Matched in the auction">{crore(m.turnover_cr)}</TableCell>}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

function Body({ m }: { m: MarketData }) {
  const b = m.breadth;
  // Each column has its own scale: a year's moves would wash out a day's.
  const moves = (s: IndexRow) => [s.change_pct, s.ret_1w, s.ret_1m, s.ret_3m, s.ret_1y];
  const largest = [0, 1, 2, 3, 4].map((i) => Math.max(...m.sectors.map((s) => Math.abs(moves(s)[i] ?? 0))));
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {m.indices.map((i) => (
          <Card key={i.name} className="p-5">
            <div className="flex items-baseline justify-between gap-2">
              <span className="text-[13px] font-medium text-muted-foreground">{i.name}</span>
              <Change value={i.change_pct} />
            </div>
            <div className="num mt-0.5 text-[24px] font-bold tracking-[-0.02em]">{price(i.close)}</div>
            <IndexChart data={i.history} />
            <div className="num mt-2 flex flex-wrap gap-x-4 text-xs text-muted-foreground">
              <span>1M <Change value={i.ret_1m} /></span>
              <span>1Y <Change value={i.ret_1y} /></span>
              {i.pe && <span>P/E {num(i.pe, 1)}</span>}
            </div>
          </Card>
        ))}
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Stocks up" value={num(b.advances, 0)} valueClass="text-profit" hint={`of ${num(b.stocks, 0)} that traded`} />
        <Stat label="Stocks down" value={num(b.declines, 0)} valueClass="text-loss" />
        <Stat label="Above their 200-day average" value={pct(b.above_200d_pct, 0)} hint="more than half is a healthy market" />
        <Stat label="At a 52-week high" value={num(b.at_high, 0)} hint="within 1% of it" />
      </div>
      <Breadth b={b} />
      <DataSays insights={m.insights} range={m.expected_range} />

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
        <Movers title="Biggest gainers" rows={m.gainers} />
        <Movers title="Biggest losers" rows={m.losers} />
        <Movers title="Heavy volume, price up" rows={m.active_up} hint="1.5× its 20-day average or more" />
        <Movers title="Heavy volume, price down" rows={m.active_down} hint="1.5× its 20-day average or more" />
      </div>

      {m.pre_open && (
        <>
          <SectionLabel title="Before the open" hint={`the auction of ${day(m.pre_open.day)}: ${num(m.pre_open.up, 0)} stocks matched higher, ${num(m.pre_open.down, 0)} lower`} />
          <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
            <Movers title="Gapped up" rows={m.pre_open.gainers} hint="₹10 lakh or more matched" />
            <Movers title="Gapped down" rows={m.pre_open.losers} hint="₹10 lakh or more matched" />
          </div>
        </>
      )}

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Sectors</CardTitle>
            <span className="text-xs text-muted-foreground">strongest month first; deeper colour is a bigger move in its column</span>
          </CardHeader>
          <CardContent className="p-0">
            <InsightNote insights={m.insights} of="sectors" />
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Index</TableHead>
                  {["1D", "1W", "1M", "3M", "1Y", "P/E"].map((h) => <TableHead key={h} className="px-2 text-right">{h}</TableHead>)}
                </TableRow>
              </TableHeader>
              <TableBody>
                {m.sectors.map((s) => (
                  <TableRow key={s.name}>
                    <TableCell><Link href={`/stocks/sectors/${encodeURIComponent(s.name)}`} className="font-medium hover:text-primary">{s.name.replace("Nifty ", "")}</Link></TableCell>
                    {moves(s).map((v, i) => <TableCell key={i} className="num px-2 text-right" style={{ background: heat(v, largest[i]) }}>{signedPct(v, 1)}</TableCell>)}
                    <TableCell className="num px-2 text-right">{num(s.pe, 1)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>

        <div className="space-y-5">
          <Card>
            <CardHeader>
              <CardTitle>FII and DII in cash</CardTitle>
              <span className="text-xs text-muted-foreground">history builds from the first download</span>
            </CardHeader>
            <CardContent className="p-0">
              <InsightNote insights={m.insights} of="cash" />
              {!m.cash_flows.length ? <Empty title="Not downloaded yet" /> : (
                <>
                <CashBars flows={m.cash_flows} />
                <Table>
                  <TableHeader>
                    <TableRow><TableHead>Date</TableHead><TableHead>Who</TableHead><TableHead className="text-right">Bought</TableHead><TableHead className="text-right">Sold</TableHead><TableHead className="text-right">Net</TableHead></TableRow>
                  </TableHeader>
                  <TableBody>
                    {m.cash_flows.slice(0, 8).map((f) => (
                      <TableRow key={f.day + f.who}>
                        <TableCell>{day(f.day, false)}</TableCell>
                        <TableCell className="font-medium">{f.who}</TableCell>
                        <TableCell className="num text-right">{crore(f.buy_cr)}</TableCell>
                        <TableCell className="num text-right">{crore(f.sell_cr)}</TableCell>
                        <TableCell className={cn("num text-right font-medium", pnlClass(f.net_cr))}>{f.net_cr > 0 ? "+" : ""}{crore(f.net_cr)}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
                </>
              )}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Who holds index futures</CardTitle>
              {m.participants[0] && <span className="text-xs text-muted-foreground">contracts open on {day(m.participants[0].day)}</span>}
            </CardHeader>
            <CardContent className="p-0">
              <InsightNote insights={m.insights} of="futures" />
              <Table>
                <TableHeader>
                  <TableRow><TableHead>Who</TableHead><TableHead className="text-right">Long</TableHead><TableHead className="text-right">Short</TableHead><TableHead className="text-right">Long share</TableHead></TableRow>
                </TableHeader>
                <TableBody>
                  {m.participants.map((p) => (
                    <TableRow key={p.who}>
                      <TableCell className="font-medium">{p.who}</TableCell>
                      <TableCell className="num text-right">{num(p.fut_index_long, 0)}</TableCell>
                      <TableCell className="num text-right">{num(p.fut_index_short, 0)}</TableCell>
                      <TableCell className="num text-right"><LongShare long={p.fut_index_long} short={p.fut_index_short} /></TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </div>
      </div>

      {m.participants.length > 0 && (
        <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>Index futures: who is long, over time</CardTitle>
              <span className="text-xs text-muted-foreground">above the dashed 50% line, more long than short</span>
            </CardHeader>
            <CardContent><PositionTrend history={m.participant_history} /></CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Long share by contract</CardTitle>
              <span className="text-xs text-muted-foreground">indigo: mostly long, orange: mostly short</span>
            </CardHeader>
            <CardContent className="p-0">
              <InsightNote insights={m.insights} of="options" />
              <PositionHeatmap rows={m.participants} />
              <p className="px-5 py-4 text-xs text-muted-foreground">Long futures or calls gain when the market rises. Long puts gain when it falls, so read that column the other way round.</p>
            </CardContent>
          </Card>
        </div>
      )}

      {m.deals.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>Largest bulk and block deals</CardTitle>
            <span className="text-xs text-muted-foreground">{day(m.deals[0].day)}</span>
          </CardHeader>
          <CardContent className="p-0"><Deals rows={m.deals} showSymbol /></CardContent>
        </Card>
      )}
    </>
  );
}

export default function MarketPage() {
  const { data, error, isLoading } = useApi<Market>("/research/market");
  return (
    <>
      <PageHeader title="Market" description={data?.day ? `NSE at the close of ${day(data.day)}` : "The Indian market at the last close"} />
      <LoadError error={error} />
      {isLoading && !data && <Loading rows={8} />}
      {data && (data.day ? <Body m={data as MarketData} /> : <NoData />)}
    </>
  );
}
