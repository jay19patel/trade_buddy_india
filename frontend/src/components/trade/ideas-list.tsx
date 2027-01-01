"use client";

// What the rules found for the next trading day, by horizon. A row opens the idea: its chart, its reasons, and the button that plans it.

import { useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { SectionLabel } from "@/components/shared/page";
import { Empty, Notice } from "@/components/shared/states";
import { HORIZONS } from "@/components/trade/shared";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { day, num, pct, price, signedPct, signedRupees } from "@/lib/format";
import type { Horizon, Ideas, StrategyRecord } from "@/lib/types";

/** What the past says of a strategy, with nothing claimed that was not tested. */
function Record({ s }: { s: StrategyRecord }) {
  const h = s.held_out;
  return (
    <Notice tone={s.paused ? "loss" : s.enough ? "info" : "warn"}>
      <b>{s.label}.</b> {s.summary}{" "}
      {!s.tested ? <><b>Not validated:</b> this rule has not been backtested yet. Run the backtest from the Data & system page{s.horizon === "intraday" ? " (needs a FYERS login)" : ""}.</>
        : !s.enough ? <><b>Not enough history:</b> the held-out period has only {h.trades} past trades; 30 are needed.</>
        : <>Backtest {day(s.from)} – {day(s.to)}. Held-out period: {h.trades} trades, win rate {pct(h.win_rate)}, average {signedPct(h.net_pct)} per trade after costs. {s.paused && <b>It lost money, so no drafts are made from it.</b>}</>}
      {" "}{s.note}{s.tested && s.horizon !== "intraday" && " Past ASM/GSM lists and results dates are not part of the test."}
    </Notice>
  );
}

export function IdeasList({ data }: { data: Ideas }) {
  const router = useRouter(), path = usePathname(), asked = useSearchParams().get("ideas");
  // In the address, so that coming back from an idea finds the same list.
  const tab = (asked && asked in HORIZONS ? asked : data.ideas[0]?.horizon ?? "intraday") as Horizon;
  const [q, setQ] = useState("");
  const [sector, setSector] = useState("all");
  const mine = data.ideas.filter((i) => i.horizon === tab);
  const rows = mine.filter((i) => (sector === "all" || i.sector === sector) && `${i.symbol} ${i.name}`.toLowerCase().includes(q.toLowerCase()));
  const refused = Object.entries(data.refused);
  return (
    <>
      <SectionLabel title="Ideas" hint={data.for_day ? `for ${day(data.for_day)}, from the data of ${day(data.day)}, out of the NIFTY 500. Click one to see why.` : "setups for the next trading day"} />
      <Tabs value={tab} onValueChange={(v) => { setSector("all"); router.replace(`${path}?ideas=${v}`, { scroll: false }); }}>
        <TabsList>{Object.entries(HORIZONS).map(([k, label]) => <TabsTrigger key={k} value={k} className="flex-none">{label} ({data.ideas.filter((i) => i.horizon === k).length})</TabsTrigger>)}</TabsList>
      </Tabs>
      {data.stale && data.day && <Notice tone="loss">These ideas are from old data ({day(data.day)}). Do not trade on them.</Notice>}
      {tab === "long_term" && <Notice tone="warn"><b>Technical only.</b> The company&apos;s profit, debt and valuation were not checked, so do not treat this as a long-term investment.</Notice>}
      {data.strategies.filter((s) => s.horizon === tab).map((s) => <Record key={s.name} s={s} />)}
        <div className="flex gap-2">
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search stocks" aria-label="Search stocks" className="max-w-56" />
          <Select value={sector} onValueChange={setSector}>
            <SelectTrigger aria-label="Sector" className="w-48"><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value="all">All sectors</SelectItem>{[...new Set(mine.map((i) => i.sector).filter(Boolean))].sort().map((s) => <SelectItem key={s} value={s}>{s}</SelectItem>)}</SelectContent>
          </Select>
        </div>
        <Card className="overflow-hidden"><CardContent className="p-0">
          {!rows.length ? <Empty title={data.day ? "No setup passed" : "Data not available"}>{mine.length ? "Try a different filter." : "The rules were not met. Do not force a trade."}</Empty> : (
            <Table>
              <TableHeader><TableRow><TableHead>Stock</TableHead><TableHead className="text-right">Score</TableHead><TableHead className="text-right">Entry zone</TableHead><TableHead className="text-right">Stop loss</TableHead><TableHead className="text-right">Target 1</TableHead><TableHead className="text-right">RR</TableHead><TableHead className="text-right">Qty</TableHead><TableHead className="text-right">At target</TableHead><TableHead className="text-right">At stop</TableHead><TableHead>Win rate</TableHead></TableRow></TableHeader>
              <TableBody>
                {rows.map((i) => (
                  <TableRow key={i.id} className="cursor-pointer" onClick={() => router.push(`/plan/ideas/${i.id}`)}>
                    <TableCell><Link href={`/plan/ideas/${i.id}`} onClick={(e) => e.stopPropagation()} className="font-medium hover:text-primary">{i.symbol}</Link><div className="max-w-44 truncate text-xs text-muted-foreground">{i.sector || i.name}</div></TableCell>
                    <TableCell className="num text-right font-semibold">{num(i.score, 0)}</TableCell>
                    <TableCell className="num text-right">{price(i.low)} – {price(i.high)}</TableCell><TableCell className="num text-right">{price(i.stop)}</TableCell><TableCell className="num text-right">{price(i.target)}</TableCell>
                    <TableCell className="num text-right">1:{num((i.target - i.entry) / (i.entry - i.stop), 1)}</TableCell><TableCell className="num text-right">{i.qty}</TableCell>
                    <TableCell className="num text-right text-profit">{signedRupees(i.profit)}</TableCell><TableCell className="num text-right text-loss">{signedRupees(i.loss)}</TableCell>
                    <TableCell>{i.win_rate !== null ? <span className="num">{pct(i.win_rate)} · {i.past_trades}</span> : <Badge variant="warn">{i.tested ? "Not enough history" : "Not validated"}</Badge>}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent></Card>
      {refused.length > 0 && <p className="text-xs text-muted-foreground">Setups found but rejected: {refused.map(([why, n]) => `${why} (${n})`).join(", ")}.</p>}
    </>
  );
}
