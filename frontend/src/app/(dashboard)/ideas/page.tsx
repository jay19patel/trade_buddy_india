"use client";

import { useState } from "react";
import Link from "next/link";

import { PageHeader } from "@/components/shared/page";
import { Empty, LoadError, Loading, Notice } from "@/components/shared/states";
import { HORIZONS } from "@/components/trade/shared";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { day, num, pct, price, signedPct, signedRupees } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { Horizon, Ideas, StrategyRecord } from "@/lib/types";

/** What the past says of a strategy, with nothing claimed that was not tested. */
function Record({ s }: { s: StrategyRecord }) {
  const h = s.held_out;
  return (
    <Notice tone={s.paused ? "loss" : s.enough ? "info" : "warn"}>
      <b>{s.label}.</b> {s.summary}{" "}
      {!s.tested ? <><b>Not validated:</b> ye rule abhi backtest nahi hua. Data & system page se backtest chalao{s.horizon === "intraday" ? " (FYERS login ke saath)" : ""}.</>
        : !s.enough ? <><b>Not enough history:</b> alag rakhe period me sirf {h.trades} past trades hain, 30 chahiye.</>
        : <>Backtest {day(s.from)} – {day(s.to)}. Alag rakhe period me {h.trades} trades, win rate {pct(h.win_rate)}, costs ke baad average {signedPct(h.net_pct)} per trade. {s.paused && <b>Ye loss me hai, isliye isse koi draft nahi banta.</b>}</>}
      {" "}{s.note}{s.tested && s.horizon !== "intraday" && " Purani ASM/GSM list aur results ki dates test me nahi hain."}
    </Notice>
  );
}

export default function IdeasPage() {
  const { data, error, isLoading } = useApi<Ideas>("/trade/ideas");
  const [tab, setTab] = useState<Horizon>("intraday");
  const [q, setQ] = useState("");
  const [sector, setSector] = useState("all");
  const mine = (data?.ideas ?? []).filter((i) => i.horizon === tab);
  const rows = mine.filter((i) => (sector === "all" || i.sector === sector) && `${i.symbol} ${i.name}`.toLowerCase().includes(q.toLowerCase()));
  const refused = Object.entries(data?.refused ?? {});
  return (
    <>
      <PageHeader title="Ideas" description={data?.for_day ? `${day(data.for_day)} ke liye, ${day(data.day)} ke data se. NIFTY 500 me se.` : "Agle trading day ke setups"} />
      <Tabs value={tab} onValueChange={(v) => { setTab(v as Horizon); setSector("all"); }}>
        <TabsList>{Object.entries(HORIZONS).map(([k, label]) => <TabsTrigger key={k} value={k} className="flex-none">{label} {data ? `(${data.ideas.filter((i) => i.horizon === k).length})` : ""}</TabsTrigger>)}</TabsList>
      </Tabs>
      <LoadError error={error} />
      {isLoading && !data && <Loading rows={8} />}
      {data?.stale && data.day && <Notice tone="loss">Ye ideas purane data ({day(data.day)}) se hain. Inse trade mat karo.</Notice>}
      {tab === "long_term" && <Notice tone="warn"><b>Technical only.</b> Company ka profit, debt aur valuation check nahi hua, isliye ise long-term investment mat samjho.</Notice>}
      {data?.strategies.filter((s) => s.horizon === tab).map((s) => <Record key={s.name} s={s} />)}
      {data && (
        <div className="flex gap-2">
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Stock dhoondo" aria-label="Stock dhoondo" className="max-w-56" />
          <Select value={sector} onValueChange={setSector}>
            <SelectTrigger aria-label="Sector" className="w-48"><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value="all">Sab sectors</SelectItem>{[...new Set(mine.map((i) => i.sector).filter(Boolean))].sort().map((s) => <SelectItem key={s} value={s}>{s}</SelectItem>)}</SelectContent>
          </Select>
        </div>
      )}
      {data && (
        <Card className="overflow-hidden"><CardContent className="p-0">
          {!rows.length ? <Empty title={data.day ? "Koi setup pass nahi hua" : "Data not available"}>{mine.length ? "Filter badal kar dekho." : "Rules poore nahi hue. Zabardasti trade mat karo."}</Empty> : (
            <Table>
              <TableHeader><TableRow><TableHead>Stock</TableHead><TableHead className="text-right">Score</TableHead><TableHead className="text-right">Entry zone</TableHead><TableHead className="text-right">Stop loss</TableHead><TableHead className="text-right">Target 1</TableHead><TableHead className="text-right">RR</TableHead><TableHead className="text-right">Qty</TableHead><TableHead className="text-right">Target par</TableHead><TableHead className="text-right">Stop par</TableHead><TableHead>Win rate</TableHead></TableRow></TableHeader>
              <TableBody>
                {rows.map((i) => (
                  <TableRow key={i.id}>
                    <TableCell><Link href={`/ideas/${i.id}`} className="font-medium hover:text-primary">{i.symbol}</Link><div className="max-w-44 truncate text-xs text-muted-foreground">{i.sector || i.name}</div></TableCell>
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
      )}
      {refused.length > 0 && <p className="text-xs text-muted-foreground">Setup bana par reject hua: {refused.map(([why, n]) => `${why} (${n})`).join(", ")}.</p>}
    </>
  );
}
