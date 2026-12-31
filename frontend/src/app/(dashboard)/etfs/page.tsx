"use client";

import { useState } from "react";
import Link from "next/link";

import { NoData } from "@/components/research/no-data";
import { SortHead, sorted, type Sort } from "@/components/research/sort-head";
import { Change } from "@/components/shared/change";
import { PageHeader } from "@/components/shared/page";
import { Empty, LoadError, Loading, Notice } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { crore, num, pct, price } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { Etf } from "@/lib/types";

const CLASSES = [
  { value: "", label: "All" },
  { value: "EQUITY", label: "Equity" },
  { value: "COMMODITY", label: "Gold & silver" },
  { value: "DEBT", label: "Debt" },
  { value: "GLOBAL INDICES", label: "Global" },
];

export default function EtfsPage() {
  const { data, error, isLoading } = useApi<Etf[]>("/research/etfs");
  const [group, setGroup] = useState("");
  const [q, setQ] = useState("");
  const [best, setBest] = useState(true);
  const [sort, setSort] = useState<Sort>({ by: "turnover_cr", desc: true });
  const find = q.trim().toLowerCase();
  const rows = sorted(
    (data ?? []).filter((e) => (!group || e.asset_class === group) && (!best || e.most_traded) && (!find || `${e.symbol} ${e.name} ${e.underlying}`.toLowerCase().includes(find))),
    sort,
  );
  const head = (by: string, label: string, left = false) => <SortHead by={by} label={label} sort={sort} onSort={setSort} left={left} />;
  return (
    <>
      <PageHeader title="ETFs" description="Every ETF on NSE by what it follows. Two ETFs on one index are one bet: compare the most traded of each." />
      <div className="flex flex-wrap items-center gap-3">
        <Tabs value={group} onValueChange={setGroup} className="max-w-full">
          <TabsList>{CLASSES.map((c) => <TabsTrigger key={c.value} value={c.value}>{c.label}</TabsTrigger>)}</TabsList>
        </Tabs>
        <Input aria-label="Search ETFs" placeholder="Symbol or index" value={q} onChange={(e) => setQ(e.target.value)} className="w-52" />
        <span className="flex items-center gap-2"><Switch id="best" checked={best} onCheckedChange={setBest} /><Label htmlFor="best">Only the most traded of each index</Label></span>
      </div>
      <Notice>Prices are the market’s, not the fund’s NAV: in a thinly traded ETF the two can be far apart. Check the iNAV before buying one that trades little.</Notice>
      <LoadError error={error} />
      {isLoading && !data && <Loading rows={10} />}
      {data && !data.length && <NoData />}
      {data && data.length > 0 && (
        <Card className="overflow-hidden"><CardContent className="p-0">
          {!rows.length ? <Empty title="Nothing matches" /> : (
            <Table>
              <TableHeader>
                <TableRow>
                  {head("symbol", "ETF", true)}{head("underlying", "Follows", true)}{head("close", "Price")}{head("change_1d", "1D")}{head("ret_1m", "1M")}{head("ret_6m", "6M")}
                  {head("ret_1y", "1Y")}{head("vol_1y", "Volatility")}{head("max_dd", "Worst fall")}{head("beta", "Beta")}{head("turnover_cr", "Traded a day")}
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((e) => (
                  <TableRow key={e.symbol}>
                    <TableCell><Link href={`/stocks/${encodeURIComponent(e.symbol)}`} className="font-medium hover:text-primary">{e.symbol}</Link></TableCell>
                    <TableCell className="max-w-[260px] truncate" title={e.underlying}>{e.underlying} {!best && e.most_traded && <Badge variant="primary">most traded</Badge>}</TableCell>
                    <TableCell className="num text-right">{price(e.close)}</TableCell>
                    {[e.change_1d, e.ret_1m, e.ret_6m, e.ret_1y].map((v, i) => <TableCell key={i} className="text-right"><Change value={v} /></TableCell>)}
                    <TableCell className="num text-right">{pct(e.vol_1y)}</TableCell>
                    <TableCell className="num text-right">{pct(e.max_dd)}</TableCell>
                    <TableCell className="num text-right">{num(e.beta)}</TableCell>
                    <TableCell className="num text-right">{crore(e.turnover_cr)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent></Card>
      )}
    </>
  );
}
