"use client";

// The plan for the next trading day: nothing in it is traded until the owner approves it.

import { useState } from "react";
import { Check, Pencil, X } from "lucide-react";

import { PageHeader } from "@/components/shared/page";
import { Empty, LoadError, Loading, Notice } from "@/components/shared/states";
import { KV } from "@/components/shared/stat";
import { HORIZONS, Status, useAct, when } from "@/components/trade/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { dateTime, day, price, rupees, signedRupees } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { Plans, TradePlan } from "@/lib/types";

const TRIGGERS = { time: "Time: at a set time", price: "Price: when a level is crossed", combined: "Combined: candle + volume + NIFTY" };
const NUMBERS = [["low", "Entry zone from"], ["high", "Max entry price"], ["stop", "Stop loss"], ["target", "Target 1"], ["target2", "Target 2"], ["qty", "Quantity"]] as const;

function Edit({ plan, close }: { plan: TradePlan; close: () => void }) {
  const { act, busy } = useAct();
  const [f, setF] = useState(() => Object.fromEntries(
    [...NUMBERS.map(([k]) => k), "level", "volume_x", "at", "since", "until", "exit_by"].map((k) => [k, String(plan[k as keyof TradePlan] ?? "")])));
  const [trigger, setTrigger] = useState(plan.trigger);
  const [withIndex, setWithIndex] = useState(plan.with_index);
  const [trail, setTrail] = useState(plan.trail);
  const box = (k: string, label: string, type = "text") => (
    <div key={k} className="space-y-1.5"><Label htmlFor={`p-${k}`}>{label}</Label><Input id={`p-${k}`} type={type} inputMode={type === "text" ? "decimal" : undefined} className="num" value={f[k]} required onChange={(e) => setF({ ...f, [k]: e.target.value })} /></div>
  );
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    const keys = [...NUMBERS.map(([k]) => k), ...(trigger === "time" ? [] : ["level"]), ...(trigger === "combined" ? ["volume_x"] : [])];
    const times = [...(trigger === "time" ? ["at"] : ["since", "until"]), ...(plan.exit_by ? ["exit_by"] : [])];
    const body = { trigger, with_index: withIndex, trail, ...Object.fromEntries(keys.map((k) => [k, Number(f[k])])), ...Object.fromEntries(times.map((k) => [k, f[k]])) };
    if (await act(`${plan.symbol} changed: now approve it`, `/trade/plans/${plan.id}`, body, "PATCH")) close();
  };
  return (
    <form onSubmit={save} className="space-y-4">
      <div className="space-y-1.5">
        <Label htmlFor="p-trigger">Trigger</Label>
        <Select value={trigger} onValueChange={(v) => setTrigger(v as TradePlan["trigger"])}><SelectTrigger id="p-trigger" className="w-full"><SelectValue /></SelectTrigger><SelectContent>{Object.entries(TRIGGERS).map(([k, label]) => <SelectItem key={k} value={k}>{label}</SelectItem>)}</SelectContent></Select>
      </div>
      <div className="grid grid-cols-2 gap-3">
        {trigger === "time" ? box("at", "Time", "time") : <>{box("level", "Above price")}{box("since", "From", "time")}{box("until", "Until (expiry)", "time")}</>}
        {trigger === "combined" && box("volume_x", "Volume multiple")}
        {NUMBERS.map(([k, label]) => box(k, label))}
        {plan.exit_by && box("exit_by", "Intraday exit time", "time")}
      </div>
      {trigger === "combined" && <div className="flex items-center justify-between text-[13px]"><Label htmlFor="p-index">NIFTY future is above VWAP</Label><Switch id="p-index" checked={withIndex} onCheckedChange={setWithIndex} /></div>}
      <div className="flex items-center justify-between text-[13px]"><Label htmlFor="p-trail">Trailing: move the stop to entry at T1</Label><Switch id="p-trail" checked={trail} onCheckedChange={setTrail} /></div>
      <DialogFooter><Button type="submit" disabled={busy}>Save</Button></DialogFooter>
    </form>
  );
}

function PlanCard({ p, onEdit }: { p: TradePlan; onEdit: () => void }) {
  const { act, busy } = useAct();
  const open = p.status === "DRAFT" || p.status === "APPROVED";
  return (
    <Card>
      <CardHeader><CardTitle>{p.symbol} <Badge>{HORIZONS[p.horizon]}</Badge></CardTitle><Status plan={p} /></CardHeader>
      <CardContent className="space-y-3">
        {p.news && <Notice tone="warn"><b>New company news:</b> {p.news}. Read it before you approve.</Notice>}
        <div>
          <KV label="When to buy" value={<span className="whitespace-normal font-sans text-[13px]">{when(p)}</span>} />
          <KV label="Max entry price" value={`₹${price(p.high)}`} />
          <KV label="Stop loss" value={<span className="text-loss">₹{price(p.stop)}</span>} />
          <KV label="Target 1 / 2" value={<span className="text-profit">₹{price(p.target)} / ₹{price(p.target2)}</span>} />
          <KV label="Quantity" value={`${p.qty} · ${rupees(p.qty * p.high)}`} />
          <KV label="Risk / reward" value={`${rupees(p.risk_rupees)} / ${rupees(p.reward_rupees)} (before charges)`} />
          <KV label="Expected P&L" value={p.expected === null ? "No proven record yet" : `${signedRupees(p.expected)} average`} />
          <KV label="Exit" value={p.exit_by ? `target, stop or ${p.exit_by}` : `target, stop or ${p.hold} trading days`} />
          <KV label="Gap rule" value="SKIP if it opens above max entry or below the stop" />
        </div>
        {open && (
          <div className="flex flex-wrap gap-2">
            {p.status === "DRAFT" && <Button size="sm" disabled={busy} onClick={() => act(`${p.symbol} approved`, `/trade/plans/${p.id}/approve`)}><Check /> Approve</Button>}
            <Button size="sm" variant="outline" disabled={busy} onClick={onEdit}><Pencil /> Edit</Button>
            <Button size="sm" variant="outline" disabled={busy} onClick={() => act(`${p.symbol} rejected`, `/trade/plans/${p.id}/reject`)}><X /> Reject</Button>
          </div>
        )}
        <details className="text-xs text-muted-foreground"><summary className="cursor-pointer">History</summary><ul className="mt-1.5 space-y-1">{p.events.map((e) => <li key={e.id}>{dateTime(e.at)} · {e.status} · {e.reason}</li>)}</ul></details>
      </CardContent>
    </Card>
  );
}

export default function PlanPage() {
  const { data, error, isLoading } = useApi<Plans>("/trade/plans");
  const [editing, setEditing] = useState<TradePlan | null>(null);
  return (
    <>
      <PageHeader title="Trade Plan" description={data ? `Trading day: ${day(data.day)}. Only what you approve is traded.` : "The plan for the next trading day"} />
      <LoadError error={error} />
      {isLoading && !data && <Loading rows={6} />}
      {data && !data.plans.length && <Card><Empty title="No trade">There is no plan for this day: either the market is weak or no setup passed. You can also add one from the Ideas page.</Empty></Card>}
      <div className="grid gap-4 xl:grid-cols-2">{data?.plans.map((p) => <PlanCard key={p.id} p={p} onEdit={() => setEditing(p)} />)}</div>
      <Dialog open={!!editing} onOpenChange={(o) => !o && setEditing(null)}>
        <DialogContent>
          <DialogHeader><DialogTitle>Edit {editing?.symbol}</DialogTitle><DialogDescription>The risk and 1:1.5 limits apply here too. After a change you must approve the plan again.</DialogDescription></DialogHeader>
          {editing && <Edit key={editing.id} plan={editing} close={() => setEditing(null)} />}
        </DialogContent>
      </Dialog>
    </>
  );
}
