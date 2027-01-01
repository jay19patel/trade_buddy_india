"use client";

// Every finished trade, what the owner says of it, and what the week taught.

import { useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";

import { Money } from "@/components/shared/money";
import { PageHeader } from "@/components/shared/page";
import { Empty, LoadError, Loading } from "@/components/shared/states";
import { Stat } from "@/components/shared/stat";
import { HORIZONS, MODES, useAct } from "@/components/trade/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { dateTime, day, num, pct, pnlClass, price, signedRupees } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { Journal, JournalRule, JournalTrade } from "@/lib/types";

const VERDICT: Record<JournalRule["verdict"], ["default" | "profit" | "loss", string]> = { few: ["default", "Too few trades"], works: ["profit", "In profit"], loses: ["loss", "In loss"] };
const times = (r: number | null) => (r === null ? "—" : `${r > 0 ? "+" : ""}${num(r)}R`);

function shift(d: string, by: number): string {
  const x = new Date(`${d}T00:00:00Z`);
  x.setUTCDate(x.getUTCDate() + by);
  return x.toISOString().slice(0, 10);
}

function Trade({ t, mistakes }: { t: JournalTrade; mistakes: Record<string, string> }) {
  const { act, busy } = useAct();
  const [note, setNote] = useState(t.note);
  const [mistake, setMistake] = useState(t.mistake || "none");
  const typed = mistake === "none" ? "" : mistake;
  return (
    <div className="space-y-2 border-b border-separator px-5 py-3.5 text-[13px] last:border-0">
      <div className="flex flex-wrap items-center gap-2">
        <b className="text-[14px]">{t.symbol}</b><Badge>{HORIZONS[t.horizon]}</Badge>{t.mode && <Badge variant={t.mode === "paper" ? "primary" : "warn"}>{MODES[t.mode]}</Badge>}
        <span className="text-muted-foreground">{t.label}</span>
        <span className="ml-auto flex items-baseline gap-2"><span className={`num ${pnlClass(t.r)}`}>{times(t.r)}</span><Money value={t.pnl} className="text-[15px]" /></span>
      </div>
      <p className="num text-muted-foreground">{t.bought} × ₹{price(t.entry_price)} → ₹{price(t.exit_price)} · stop ₹{price(t.stop)}, target ₹{price(t.target)} · {dateTime(t.closed_at)} · {t.reason}</p>
      <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); void act(`${t.symbol}: note saved`, `/trade/journal/${t.id}`, { note, mistake: typed }, "PATCH"); }}>
        <Select value={mistake} onValueChange={setMistake}>
          <SelectTrigger aria-label={`${t.symbol}: mistake`} className="w-full sm:w-52"><SelectValue /></SelectTrigger>
          <SelectContent><SelectItem value="none">No mistake</SelectItem>{Object.entries(mistakes).map(([k, label]) => <SelectItem key={k} value={k}>{label}</SelectItem>)}</SelectContent>
        </Select>
        <Input value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} aria-label={`${t.symbol}: note`} placeholder="What did you learn? Why this trade, and what would you do differently?" className="min-w-0 flex-1" />
        <Button type="submit" size="sm" variant="outline" disabled={busy || (note.trim() === t.note && typed === t.mistake)}>Save</Button>
      </form>
    </div>
  );
}

export default function JournalPage() {
  const [week, setWeek] = useState<string | null>(null);
  const [kind, setKind] = useState<"paper" | "real">("paper");
  const { data, error, isLoading } = useApi<Journal>(`/trade/journal${week ? `?week=${week}` : ""}`);
  // The newest week is the one first shown, before any other was asked for.
  const [newest, setNewest] = useState<string | null>(null);
  if (data && !week && newest !== data.week) setNewest(data.week);
  const p = data?.[kind];
  return (
    <>
      <PageHeader
        title="Trade Journal"
        description={data ? `Week: ${day(data.week, false)} – ${day(data.until)}. Trades appear here as soon as they close.` : "A record of every trade, and a review of the week"}
        actions={data && (
          <>
            <Button size="sm" variant="outline" aria-label="Previous week" onClick={() => setWeek(shift(data.week, -7))}><ChevronLeft /></Button>
            <Button size="sm" variant="outline" aria-label="Next week" disabled={data.week === newest} onClick={() => setWeek(shift(data.week, 7))}><ChevronRight /></Button>
          </>
        )}
      />
      <Tabs value={kind} onValueChange={(v) => setKind(v as "paper" | "real")}>
        <TabsList><TabsTrigger value="paper" className="flex-none">Paper</TabsTrigger><TabsTrigger value="real" className="flex-none">Real money</TabsTrigger></TabsList>
      </Tabs>
      <LoadError error={error} />
      {isLoading && !data && <Loading rows={6} />}
      {data && p && (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Net P&L this week" value={signedRupees(p.pnl)} valueClass={pnlClass(p.pnl)} hint="after charges" />
            <Stat label="Won" value={`${p.strategies.reduce((a, s) => a + s.won, 0)} / ${p.trades}`} hint="trades" />
            <Stat label="Average R" value={times(p.avg_r)} valueClass={pnlClass(p.avg_r)} hint="1R = the amount risked" />
            <Stat label="Plans not traded" value={Object.values(data.missed).reduce((a, n) => a + n, 0)} hint={Object.entries(data.missed).map(([s, n]) => `${n} ${s}`).join(", ") || "no plan was missed"} />
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader><CardTitle>Review of the week</CardTitle></CardHeader>
              <CardContent><ul className="list-disc space-y-1.5 pl-4 text-[13.5px]">{p.lessons.map((l) => <li key={l}>{l}</li>)}</ul></CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>What mistakes cost</CardTitle></CardHeader>
              <CardContent className="text-[13.5px]">
                {!p.mistakes.length ? <p className="text-muted-foreground">No mistakes marked this week. You can choose one on each trade below.</p>
                  : p.mistakes.map((m) => <div key={m.mistake} className="flex gap-3 border-b border-separator py-2 last:border-0"><span className="flex-1">{m.label}</span><span className="text-muted-foreground">{m.trades} trades</span><Money value={m.pnl} /></div>)}
              </CardContent>
            </Card>
          </div>
          {p.rules.length > 0 && (
            <Card className="overflow-hidden">
              <CardHeader><CardTitle>Which rules are working</CardTitle><span className="text-xs text-muted-foreground">from the start to this week; judged after 30 trades</span></CardHeader>
              <CardContent className="p-0"><Table>
                <TableHeader><TableRow><TableHead>Rule</TableHead><TableHead>Result</TableHead><TableHead className="text-right">Won</TableHead><TableHead className="text-right">Net P&L</TableHead><TableHead className="text-right">Average R</TableHead><TableHead className="text-right">Backtest win rate</TableHead></TableRow></TableHeader>
                <TableBody>{p.rules.map((r) => (
                  <TableRow key={r.strategy}>
                    <TableCell className="font-medium">{r.label}</TableCell><TableCell><Badge variant={VERDICT[r.verdict][0]}>{VERDICT[r.verdict][1]}</Badge></TableCell>
                    <TableCell className="num text-right">{r.won} / {r.trades}</TableCell><TableCell className="text-right"><Money value={r.pnl} /></TableCell><TableCell className="num text-right">{times(r.avg_r)}</TableCell>
                    <TableCell className="num text-right">{r.backtest_win_rate === null ? "—" : `${pct(r.backtest_win_rate)} · ${r.backtest_trades}`}</TableCell>
                  </TableRow>
                ))}</TableBody>
              </Table></CardContent>
            </Card>
          )}
          <Card>
            <CardHeader><CardTitle>Trades</CardTitle></CardHeader>
            <CardContent className="p-0">
              {!p.rows.length ? <Empty title="No trades closed this week">{kind === "paper" ? "Approve a plan on the Trade Plan page. The trade appears here once it closes." : "Real trades are made in SEMI-AUTO or LIVE AUTO mode."}</Empty>
                : p.rows.map((t) => <Trade key={t.id} t={t} mistakes={data.mistakes} />)}
            </CardContent>
          </Card>
        </>
      )}
    </>
  );
}
