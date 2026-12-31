"use client";

import { useState } from "react";

import { NoData } from "@/components/research/no-data";
import { SortHead, sorted, type Sort } from "@/components/research/sort-head";
import { Change } from "@/components/shared/change";
import { PageHeader } from "@/components/shared/page";
import { Stat } from "@/components/shared/stat";
import { Empty, LoadError, Loading } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { compact, day, num, pct, price } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { FnoRow, OptionChain, OptionSide } from "@/lib/types";
import { cn } from "@/lib/utils";

const STRIKES_EACH_SIDE = 12;
const TONE: Record<string, "profit" | "loss" | "default"> = { "long buildup": "profit", "short covering": "profit", "short buildup": "loss", "long unwinding": "loss" };

function Chain({ symbol }: { symbol: string }) {
  const [expiry, setExpiry] = useState("");
  const { data: c, error } = useApi<OptionChain>(`/research/fno/${encodeURIComponent(symbol)}${expiry ? `?expiry=${expiry}` : ""}`);
  if (error) return <LoadError error={error} />;
  if (!c || c.symbol !== symbol) return <Loading rows={8} />;
  const nearest = c.strikes.reduce((best, s, i) => (Math.abs(s.strike - c.spot) < Math.abs(c.strikes[best].strike - c.spot) ? i : best), 0);
  const rows = c.strikes.slice(Math.max(0, nearest - STRIKES_EACH_SIDE), nearest + STRIKES_EACH_SIDE + 1);
  const most = Math.max(1, ...rows.flatMap((r) => [r.call?.oi ?? 0, r.put?.oi ?? 0]));
  // Open interest as a bar behind its number, both sides on one scale, growing away from the strike.
  const oi = (s: OptionSide | undefined, from: "left" | "right") => (
    <TableCell className="num relative w-40 text-right">
      <span aria-hidden className={cn("absolute inset-y-1 rounded bg-accent", from === "left" ? "left-0" : "right-0")} style={{ width: `${(100 * (s?.oi ?? 0)) / most}%` }} />
      <span className="relative">{s ? compact(s.oi) : "—"}</span>
    </TableCell>
  );
  return (
    <Card className="overflow-hidden">
      <CardHeader>
        <CardTitle>{symbol} option chain</CardTitle>
        <Select value={c.expiry} onValueChange={setExpiry}>
          <SelectTrigger size="sm" aria-label="Expiry"><SelectValue /></SelectTrigger>
          <SelectContent>{c.expiries.map((e) => <SelectItem key={e} value={e}>{day(e)}</SelectItem>)}</SelectContent>
        </Select>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
          <Stat label="Spot" value={price(c.spot)} className="bg-secondary" />
          <Stat label="ATM implied volatility" value={pct(c.atm_iv)} className="bg-secondary" />
          <Stat label="Put/call open interest" value={num(c.pcr)} className="bg-secondary" />
          <Stat label="Max pain" value={num(c.max_pain)} className="bg-secondary" />
          <Stat label="Lot size" value={num(c.lot, 0)} className="bg-secondary" />
        </div>
        <Table sticky={false}>
          <TableHeader>
            <TableRow>
              {["Call OI", "Change", "Call price"].map((h) => <TableHead key={h} className="text-right">{h}</TableHead>)}
              <TableHead className="text-center">Strike</TableHead>
              {["Put price", "Change", "Put OI"].map((h) => <TableHead key={h} className="text-right">{h}</TableHead>)}
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((r) => (
              <TableRow key={r.strike} className={cn(r.strike === c.strikes[nearest].strike && "bg-secondary/70")}>
                {oi(r.call, "right")}
                <TableCell className="num text-right text-muted-foreground">{compact(r.call?.oi_change)}</TableCell>
                <TableCell className="num text-right">{price(r.call?.close)}</TableCell>
                <TableCell className="num text-center font-semibold">{num(r.strike)}</TableCell>
                <TableCell className="num text-right">{price(r.put?.close)}</TableCell>
                <TableCell className="num text-right text-muted-foreground">{compact(r.put?.oi_change)}</TableCell>
                {oi(r.put, "left")}
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <p className="text-xs text-muted-foreground">Closing prices of {day(c.day)}; open interest in shares. The {STRIKES_EACH_SIDE} strikes each side of the spot.</p>
      </CardContent>
    </Card>
  );
}

export default function OptionsPage() {
  const { data, error, isLoading } = useApi<{ day: string | null; rows: FnoRow[] }>("/research/fno");
  const [symbol, setSymbol] = useState("NIFTY");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<Sort>({ by: "", desc: true });
  const found = (data?.rows ?? []).filter((r) => r.symbol.includes(q.trim().toUpperCase()));
  const rows = sort.by ? sorted(found, sort) : found;
  const head = (by: string, label: string, left = false) => <SortHead by={by} label={label} sort={sort} onSort={setSort} left={left} />;
  const open = (s: string) => {
    setSymbol(s);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };
  return (
    <>
      <PageHeader title="Options" description={data?.day ? `Futures and options at the close of ${day(data.day)}. Pick an underlying below for its chain.` : "Futures and options at the last close"} />
      <LoadError error={error} />
      {isLoading && !data && <Loading rows={10} />}
      {data && !data.day && <NoData />}
      {data?.day && (
        <>
          <Chain key={symbol} symbol={symbol} />
          <Card className="overflow-hidden">
            <CardHeader>
              <CardTitle>Every underlying</CardTitle>
              <Input aria-label="Search underlyings" placeholder="Symbol" value={q} onChange={(e) => setQ(e.target.value)} className="w-44" />
            </CardHeader>
            <CardContent className="p-0">
              {!rows.length ? <Empty title="Nothing matches" /> : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      {head("symbol", "Underlying", true)}{head("spot", "Spot")}{head("fut_change_pct", "Future")}{head("fut_oi_change_pct", "OI change")}{head("buildup", "Positions", true)}
                      {head("pcr", "Put/call")}{head("max_pain", "Max pain")}{head("atm_iv", "IV")}{head("iv_percentile", "IV rank")}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {rows.map((r) => (
                      <TableRow key={r.symbol}>
                        <TableCell><button type="button" className="font-medium hover:text-primary" onClick={() => open(r.symbol)}>{r.symbol}</button></TableCell>
                        <TableCell className="num text-right">{price(r.spot)}</TableCell>
                        <TableCell className="text-right"><Change value={r.fut_change_pct} /></TableCell>
                        <TableCell className="text-right"><Change value={r.fut_oi_change_pct} /></TableCell>
                        <TableCell>{r.buildup ? <Badge variant={TONE[r.buildup]}>{r.buildup}</Badge> : "—"}</TableCell>
                        <TableCell className="num text-right">{num(r.pcr)}</TableCell>
                        <TableCell className="num text-right">{num(r.max_pain)}</TableCell>
                        <TableCell className="num text-right">{pct(r.atm_iv)}</TableCell>
                        <TableCell className="num text-right" title="Share of the past year’s days with a lower IV">{r.iv_percentile === null ? "—" : pct(r.iv_percentile, 0)}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </>
      )}
    </>
  );
}
