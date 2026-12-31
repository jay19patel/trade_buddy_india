"use client";

import { useState } from "react";
import Link from "next/link";

import { NoData } from "@/components/research/no-data";
import { SortHead, type Sort } from "@/components/research/sort-head";
import { StocksHeader } from "@/components/research/stocks-header";
import { Change } from "@/components/shared/change";
import { Pager } from "@/components/shared/pager";
import { Empty, LoadError, Loading, Notice } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { crore, num, pct, price } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { Screen, ScreenName, StockPage } from "@/lib/types";

const ANY = "any"; // a Select item cannot have an empty value

export default function StocksPage() {
  const [screen, setScreen] = useState<ScreenName | "all">("swing");
  const [q, setQ] = useState("");
  const [industry, setIndustry] = useState(ANY);
  const [sort, setSort] = useState<Sort>({ by: "swing", desc: true });
  const [page, setPage] = useState(1);
  const { data: screens } = useApi<Screen[]>("/research/screens");
  const params = new URLSearchParams({
    screen: screen === "all" ? "" : screen, q, industry: industry === ANY ? "" : industry, sort: sort.by, desc: String(sort.desc), page: String(page),
  });
  const { data, error, isLoading } = useApi<StockPage>(`/research/stocks?${params}`);
  const chosen = screens?.find((s) => s.name === screen);

  const reorder = (s: Sort) => { setSort(s); setPage(1); };
  const pick = (name: string) => {
    setScreen(name as ScreenName | "all");
    reorder({ by: name === "all" ? "mcap_cr" : name, desc: true });
  };
  const head = (by: string, label: string, left = false) => <SortHead by={by} label={label} sort={sort} onSort={reorder} left={left} />;

  return (
    <>
      <StocksHeader view="/stocks" description="Every NSE stock, and four screens by how long you would hold it." />
      <div className="flex flex-wrap items-center gap-3">
        <Tabs value={screen} onValueChange={pick} className="max-w-full">
          <TabsList>
            {(screens ?? []).map((s) => <TabsTrigger key={s.name} value={s.name}>{s.label}</TabsTrigger>)}
            <TabsTrigger value="all">All stocks</TabsTrigger>
          </TabsList>
        </Tabs>
        <Input aria-label="Search by symbol or name" placeholder="Symbol or name" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} className="w-52" />
        <Select value={industry} onValueChange={(v) => { setIndustry(v); setPage(1); }}>
          <SelectTrigger aria-label="Sector" className="w-56"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value={ANY}>Every sector</SelectItem>
            {(data?.industries ?? []).map((i) => <SelectItem key={i} value={i}>{i}</SelectItem>)}
          </SelectContent>
        </Select>
      </div>
      {chosen && (
        <Notice>
          <b>{chosen.label}, held {chosen.holding}.</b> Passed: {chosen.gates.join("; ")}. Ranked by: {chosen.factors.join(", ")}. A place to start looking, not advice: this screen has not been backtested.
        </Notice>
      )}
      <LoadError error={error} />
      {isLoading && !data && <Loading rows={10} />}
      {data && !data.total && screen === "all" && !q && industry === ANY ? <NoData /> : data && (
        <Card className="overflow-hidden">
          <CardContent className="p-0">
            {!data.rows.length ? <Empty title="Nothing matches">{chosen ? "No stock passes every rule of this screen with these filters today." : "Try another name or sector."}</Empty> : (
              <>
                <Table>
                  <TableHeader>
                    <TableRow>
                      {head("symbol", "Stock", true)}
                      {chosen && head(chosen.name, "Score")}
                      {head("close", "Price")}
                      {head("change_1d", "1D")}
                      {head("ret_1m", "1M")}
                      {head("ret_6m", "6M")}
                      {head("ret_1y", "1Y")}
                      {head("rsi", "RSI")}
                      {head("rs", "Strength")}
                      {head("volume_ratio", "Volume")}
                      {head("deliv_pct", "Delivery")}
                      {head("vol_1y", "Volatility")}
                      {head("pe", "P/E")}
                      {head("mcap_cr", "Market cap")}
                      {head("turnover_cr", "Traded a day")}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {data.rows.map((m) => (
                      <TableRow key={m.symbol}>
                        <TableCell className="max-w-[230px]">
                          <span className="flex items-center gap-1.5">
                            <Link href={`/stocks/${encodeURIComponent(m.symbol)}`} className="font-medium hover:text-primary">{m.symbol}</Link>
                            {m.fno && <Badge>F&amp;O</Badge>}
                            {m.kind === "sme" && <Badge>SME</Badge>}
                            {m.surveillance && <Badge variant="warn" title={`Exchange surveillance: ${m.surveillance}`}>{m.surveillance}</Badge>}
                          </span>
                          <div className="truncate text-xs text-muted-foreground">{m.industry || m.name}</div>
                        </TableCell>
                        {chosen && <TableCell className="num text-right font-semibold">{num(m[chosen.name], 0)}</TableCell>}
                        <TableCell className="num text-right">{price(m.close)}</TableCell>
                        {[m.change_1d, m.ret_1m, m.ret_6m, m.ret_1y].map((v, i) => <TableCell key={i} className="text-right"><Change value={v} /></TableCell>)}
                        <TableCell className="num text-right">{num(m.rsi, 0)}</TableCell>
                        <TableCell className="num text-right">{num(m.rs, 0)}</TableCell>
                        <TableCell className="num text-right">{m.volume_ratio === null ? "—" : `${num(m.volume_ratio, 1)}×`}</TableCell>
                        <TableCell className="num text-right">{pct(m.deliv_pct, 0)}</TableCell>
                        <TableCell className="num text-right">{pct(m.vol_1y, 0)}</TableCell>
                        <TableCell className="num text-right">{num(m.pe, 1)}</TableCell>
                        <TableCell className="num text-right">{crore(m.mcap_cr)}</TableCell>
                        <TableCell className="num text-right">{crore(m.turnover_cr)}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
                <Pager data={data} label="stocks" onPage={setPage} />
              </>
            )}
          </CardContent>
        </Card>
      )}
    </>
  );
}
