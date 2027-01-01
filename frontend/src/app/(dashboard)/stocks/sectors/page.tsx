"use client";

import { useState } from "react";
import Link from "next/link";

import { heat } from "@/components/research/heat";
import { Phase } from "@/components/research/phase";
import { NoData } from "@/components/research/no-data";
import { StocksHeader } from "@/components/research/stocks-header";
import { SortHead, sorted, type Sort } from "@/components/research/sort-head";
import { LoadError, Loading, Notice } from "@/components/shared/states";
import { Card, CardContent } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { day, num, signedPct } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { Sector } from "@/lib/types";

const MOVES = [["change_pct", "1D"], ["ret_1w", "1W"], ["ret_1m", "1M"], ["ret_3m", "3M"], ["ret_1y", "1Y"]] as const;

export default function SectorsPage() {
  const [kind, setKind] = useState("sectors");
  const { data, error, isLoading } = useApi<{ day: string | null; rows: Sector[] }>(`/research/${kind}`, { keepPreviousData: false });
  const [sort, setSort] = useState<Sort>({ by: "ret_1m", desc: true });
  const rows = (data?.rows ?? []).map((s) => ({ ...s, above: s.measured ? (100 * s.above_50d) / s.measured : null }));
  // Each column has its own scale: a year's moves would wash out a day's.
  const largest = MOVES.map(([key]) => Math.max(0, ...rows.map((s) => Math.abs(s[key] ?? 0))));
  const head = (by: string, label: string, left = false) => <SortHead key={by} by={by} label={label} sort={sort} onSort={setSort} left={left} />;
  return (
    <>
      <StocksHeader view="/stocks/sectors" description={data?.day ? `NSE’s sector and strategy indices at the close of ${day(data.day)}. Open one for its stocks.` : "NSE’s sector and strategy indices, and their stocks"} />
      <Tabs value={kind} onValueChange={setKind}>
        <TabsList><TabsTrigger value="sectors" className="flex-none">Sectors</TabsTrigger><TabsTrigger value="strategies" className="flex-none">Strategies</TabsTrigger></TabsList>
      </Tabs>
      <Notice>
        {kind === "strategies" && <><b>What style is the market paying for?</b> Momentum holds what rose most, quality strong and low-debt companies, value cheap ones, low volatility the calm ones, high beta the wild ones, alpha those that beat the market. </>}
        <b>Leading</b>: ahead of the Nifty over three months and still gaining on it. <b>Weakening</b>: ahead, but losing ground this month. <b>Improving</b>: behind, but gaining this month. <b>Lagging</b>: behind and losing. Many of these share stocks, so they are not separate bets. <b>Score</b>, 0 to 100: its rank here on a week&apos;s, a month&apos;s and three months&apos; move against the Nifty, on stocks above their 50-day average, and on volume and delivery, averaged.
      </Notice>
      <LoadError error={error} />
      {isLoading && !data && <Loading rows={10} />}
      {data && !data.rows.length && <NoData />}
      {rows.length > 0 && (
        <Card className="overflow-hidden"><CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow>
                {head("name", "Index", true)}{head("phase", "Against the Nifty", true)}{head("score", "Score")}
                {MOVES.map(([key, label]) => head(key, label))}
                {head("up", "Up / down")}{head("above", "Above 50-day average")}{head("busy", "On heavy volume")}{head("pe", "P/E")}
              </TableRow>
            </TableHeader>
            <TableBody>
              {sorted(rows, sort).map((s) => (
                <TableRow key={s.name}>
                  <TableCell><Link href={`/stocks/sectors/${encodeURIComponent(s.name)}`} className="font-medium hover:text-primary">{s.name.replace(/^nifty /i, "")}</Link></TableCell>
                  <TableCell><Phase phase={s.phase} /></TableCell>
                  <TableCell className="num text-right font-semibold">{num(s.score, 0)}</TableCell>
                  {MOVES.map(([key], i) => <TableCell key={key} className="num text-right" style={{ background: heat(s[key], largest[i]) }}>{signedPct(s[key], 1)}</TableCell>)}
                  <TableCell className="num text-right">{s.stocks ? <><span className="text-profit">{s.up}</span> / <span className="text-loss">{s.down}</span></> : "—"}</TableCell>
                  <TableCell className="num text-right">{s.measured ? `${s.above_50d} of ${s.measured}` : "—"}</TableCell>
                  <TableCell className="num text-right">{s.stocks ? s.busy : "—"}</TableCell>
                  <TableCell className="num text-right">{num(s.pe, 1)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent></Card>
      )}
    </>
  );
}
