"use client";

// Today's trades as they happen, the stop-everything switch, and the mode.

import { useState } from "react";
import { OctagonX, Play } from "lucide-react";

import { Money } from "@/components/shared/money";
import { PageHeader, SectionLabel } from "@/components/shared/page";
import { Empty, LoadError, Loading, Notice } from "@/components/shared/states";
import { Stat } from "@/components/shared/stat";
import { MODES, Status, useAct, when } from "@/components/trade/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ago, dateTime, pnlClass, price, rupees, signedPct, signedRupees } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { LiveTrading, Mode, TradePlan } from "@/lib/types";

function PlanRow({ p, real }: { p: TradePlan; real?: TradePlan }) {
  const { act, busy } = useAct();
  const [sure, setSure] = useState(false);
  const goal = p.level ?? (p.last !== null && p.last < p.low ? p.low : p.high);
  return (
    <div className="border-b border-separator px-5 py-3.5 last:border-0">
      <div className="flex flex-wrap items-center gap-2">
        <b>{p.symbol}</b><Status plan={p} />{p.mode && <Badge variant={p.mode === "paper" ? "primary" : "warn"}>{MODES[p.mode]}</Badge>}
        <span className="num ml-auto text-[13px]">{p.last === null ? "—" : `₹${price(p.last)}`} <span className="text-xs text-muted-foreground">{p.last_at ? ago(p.last_at) : ""}</span></span>
      </div>
      {p.status === "OPEN" ? (
        <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px]">
          <Money value={p.pnl} className="text-[15px]" /><span>{p.held} × ₹{price(p.entry_price)}</span><span className="text-loss">Stop ₹{price(p.stop_now)}</span><span className="text-profit">Target ₹{price(p.trail ? p.target2 : p.target)}</span>
          <span className="ml-auto flex gap-2">
            <Button size="xs" variant="outline" disabled={busy || p.close_asked} onClick={() => act(`${p.symbol} is being sold`, `/trade/plans/${p.id}/close`)}>{p.close_asked ? "Selling…" : "Sell now"}</Button>
            <Button size="xs" variant="ghost" disabled={busy} onClick={() => (sure ? act(`${p.symbol}: you are managing it yourself now`, `/trade/plans/${p.id}/let_go`) : setSure(true))}>{sure ? "Sure? The app will stop watching it" : "I will manage it"}</Button>
          </span>
        </div>
      ) : (
        <p className="mt-1 text-[13px] text-muted-foreground">
          {p.status === "ARMED" || p.status === "APPROVED" ? <>{when(p)}.{p.last !== null && goal ? <b className="num"> Trigger is {signedPct((100 * (goal - p.last)) / p.last)} away.</b> : null}</> : p.reason}
          {p.pnl !== null && p.status === "CLOSED" && <> · <Money value={p.pnl} /></>}
        </p>
      )}
      {real && (
        <p className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] text-muted-foreground">
          In FYERS: <Status plan={real} />{real.status === "OPEN" ? <span className="num">{real.held} × ₹{price(real.entry_price)}</span> : <span>{real.reason}</span>}{real.pnl !== null && <Money value={real.pnl} />}
        </p>
      )}
      {p.status === "TRIGGERED" && p.mode === "semi" && !p.confirmed && (
        <div className="mt-2 flex gap-2"><Button size="sm" disabled={busy} onClick={() => act(`${p.symbol} confirmed`, `/trade/plans/${p.id}/confirm`)}>Confirm: buy {p.qty}, max ₹{price(p.high)}</Button><Button size="sm" variant="outline" disabled={busy} onClick={() => act(`${p.symbol} skipped`, `/trade/plans/${p.id}/reject`)}>No</Button></div>
      )}
    </div>
  );
}

function ModeCard({ d }: { d: LiveTrading }) {
  const { act, busy } = useAct();
  const [asked, setAsked] = useState<"semi" | "live" | null>(null);
  const [typed, setTyped] = useState("");
  const about: Record<Mode, string> = {
    paper: "Pretend money, live prices. No order is sent to the broker.",
    semi: "The paper trade runs, and you get an alert at entry. Press Confirm to place the same trade in FYERS too. Stops and exits are automatic.",
    live: "Every paper trade is also placed in FYERS automatically, in the same quantity. Only after 30 days of paper results.",
  };
  return (
    <Card>
      <CardHeader><CardTitle>Mode</CardTitle><span className="text-xs text-muted-foreground">paper results: {d.paper_days} / {d.paper_days_needed} days</span></CardHeader>
      <CardContent className="grid gap-3 md:grid-cols-3">
        {(Object.keys(MODES) as Mode[]).map((m) => {
          const why = m === "paper" ? "" : d.not_allowed[m];
          return (
            <div key={m} className="flex flex-col gap-2 rounded-xl bg-secondary p-3.5 text-[13px]">
              <b>{MODES[m]}</b><span className="flex-1 text-muted-foreground">{about[m]}{why && <span className="mt-1 block text-warn">Not available yet: {why}.</span>}</span>
              <Button size="sm" variant={d.mode === m ? "default" : "outline"} disabled={busy || d.mode === m || !!why} onClick={() => (m === "paper" ? act("Mode: PAPER", "/trade/mode", { mode: m }) : (setTyped(""), setAsked(m)))}>{d.mode === m ? "Active" : "Turn on"}</Button>
            </div>
          );
        })}
      </CardContent>
      <Dialog open={!!asked} onOpenChange={(o) => !o && setAsked(null)}>
        <DialogContent>
          <DialogHeader><DialogTitle>Real money: {asked && MODES[asked]}</DialogTitle><DialogDescription>Real orders will now go to FYERS, and real losses are possible. To continue, type {asked && <b>{d.typed[asked]}</b>}.</DialogDescription></DialogHeader>
          <div className="space-y-1.5"><Label htmlFor="typed">Type it here</Label><Input id="typed" value={typed} autoComplete="off" onChange={(e) => setTyped(e.target.value)} /></div>
          <DialogFooter><Button variant="destructive" disabled={busy || !asked || typed !== d.typed[asked]} onClick={async () => { if (asked && (await act(`Mode: ${MODES[asked]}`, "/trade/mode", { mode: asked, typed }))) setAsked(null); }}>Turn on</Button></DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  );
}

export default function MonitorPage() {
  const { data: d, error, isLoading } = useApi<LiveTrading>("/trade/live", { refreshInterval: 3_000 });
  const { act, busy } = useAct();
  const [stopping, setStopping] = useState(false);
  const group = (...s: TradePlan["status"][]) => d?.plans.filter((p) => s.includes(p.status)) ?? [];
  const groups: [string, TradePlan[]][] = [["Open", group("OPEN")], ["Triggered", group("TRIGGERED", "ORDER_PLACED")], ["Waiting", group("APPROVED", "ARMED")], ["Finished today", group("CLOSED", "SKIPPED", "EXPIRED", "FAILED", "CANCELLED")]];
  return (
    <>
      <PageHeader
        title="Live Monitor"
        description="Today's plans, live prices and P&L. Updates every 3 seconds."
        actions={d && (d.stopped
          ? <Button size="sm" variant="outline" disabled={busy} onClick={() => act("New trades resumed", "/trade/resume")}><Play /> Resume trading</Button>
          : <Button size="sm" variant="destructive" disabled={busy} onClick={() => setStopping(true)}><OctagonX /> STOP EVERYTHING</Button>)}
      />
      <LoadError error={error} />
      {isLoading && !d && <Loading rows={6} />}
      {d && (
        <>
          {d.stopped && <Notice tone="loss"><b>Everything is stopped.</b> No new trade will be made until you resume. Stops on open positions stay in place.</Notice>}
          {d.limit_hit && <Notice tone="loss"><b>The daily loss limit has been reached.</b> No more trades today.</Notice>}
          {!d.trader.up && <Notice tone="warn"><b>The trader is not running</b>{d.trader.at ? ` (last seen ${ago(d.trader.at)})` : ""}. Until it runs, there will be no triggers or exits. Start it with: make dev-trader.</Notice>}
          {d.trader.up && d.trader.trouble && <Notice tone="loss"><b>Problem:</b> {d.trader.trouble}. Check your open positions in FYERS yourself.</Notice>}
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Today's P&L" value={signedRupees(d.pnl)} valueClass={pnlClass(d.pnl)} hint={MODES[d.mode]} /><Stat label="Daily loss limit" value={rupees(d.limit)} hint={d.pnl < 0 ? `${Math.round((100 * -d.pnl) / d.limit)}% used` : "0% used"} />
            <Stat label="Open positions" value={`${d.open} / ${d.most}`} /><Stat label="Trader" value={d.trader.up ? "Running" : "Stopped"} valueClass={d.trader.up ? "text-profit" : "text-loss"} />
          </div>
          {!d.plans.length && <Card><Empty title="No plans today">Plans you approve on the Trade Plan page appear here.</Empty></Card>}
          {groups.filter(([, rows]) => rows.length).map(([title, rows]) => <div key={title} className="space-y-2"><SectionLabel title={title} live={title === "Open"} /><Card><CardContent className="p-0">{rows.map((p) => <PlanRow key={p.id} p={p} real={d.plans.find((x) => x.paper_id === p.id)} />)}</CardContent></Card></div>)}
          <ModeCard d={d} />
          {d.orders.length > 0 && (
            <Card><CardHeader><CardTitle>Orders, last 24 hours</CardTitle></CardHeader><CardContent className="p-0"><Table>
              <TableHeader><TableRow><TableHead>Time</TableHead><TableHead>Order</TableHead><TableHead>Mode</TableHead><TableHead>Action</TableHead><TableHead className="text-right">Qty</TableHead><TableHead className="text-right">Limit / stop</TableHead><TableHead className="text-right">Fill</TableHead><TableHead>Status</TableHead></TableRow></TableHeader>
              <TableBody>{d.orders.map((o) => <TableRow key={o.key}><TableCell className="num text-muted-foreground">{dateTime(o.at)}</TableCell><TableCell className="num">{o.key}</TableCell><TableCell>{MODES[o.mode]}</TableCell><TableCell>{o.leg} {o.side}</TableCell><TableCell className="num text-right">{o.filled} / {o.qty}</TableCell><TableCell className="num text-right">{price(o.trigger ?? o.limit)}</TableCell><TableCell className="num text-right">{price(o.price)}</TableCell><TableCell>{o.status}</TableCell></TableRow>)}</TableBody>
            </Table></CardContent></Card>
          )}
          <Card><CardHeader><CardTitle>Audit log</CardTitle><span className="text-xs text-muted-foreground">last 7 days</span></CardHeader><CardContent>
            {!d.log.length ? <p className="text-[13px] text-muted-foreground">Nothing has happened yet.</p> : <ul className="max-h-80 space-y-1 overflow-y-auto text-xs">{d.log.map((e) => <li key={e.id}><span className="num text-muted-foreground">{dateTime(e.at)}</span> · <b>{e.status}</b>{e.plan_id ? ` #${e.plan_id}` : ""} · {e.reason}</li>)}</ul>}
          </CardContent></Card>
        </>
      )}
      <Dialog open={stopping} onOpenChange={setStopping}>
        <DialogContent>
          <DialogHeader><DialogTitle>Stop everything?</DialogTitle><DialogDescription>New trades stop immediately. What should happen to open positions?</DialogDescription></DialogHeader>
          <DialogFooter>
            <Button variant="outline" disabled={busy} onClick={async () => { if (await act("New trades stopped", "/trade/stop", { close_all: false })) setStopping(false); }}>Stop new trades only</Button>
            <Button variant="destructive" disabled={busy} onClick={async () => { if (await act("Everything stopped, positions are being sold", "/trade/stop", { close_all: true })) setStopping(false); }}>Stop and sell everything</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
