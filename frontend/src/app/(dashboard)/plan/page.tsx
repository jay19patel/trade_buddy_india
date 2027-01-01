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

const TRIGGERS = { time: "Time: tay samay par", price: "Price: level cross hone par", combined: "Combined: candle + volume + NIFTY" };
const NUMBERS = [["low", "Entry zone se"], ["high", "Max entry price"], ["stop", "Stop loss"], ["target", "Target 1"], ["target2", "Target 2"], ["qty", "Quantity"]] as const;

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
    if (await act(`${plan.symbol} badal diya: ab approve karo`, `/trade/plans/${plan.id}`, body, "PATCH")) close();
  };
  return (
    <form onSubmit={save} className="space-y-4">
      <div className="space-y-1.5">
        <Label htmlFor="p-trigger">Trigger</Label>
        <Select value={trigger} onValueChange={(v) => setTrigger(v as TradePlan["trigger"])}><SelectTrigger id="p-trigger" className="w-full"><SelectValue /></SelectTrigger><SelectContent>{Object.entries(TRIGGERS).map(([k, label]) => <SelectItem key={k} value={k}>{label}</SelectItem>)}</SelectContent></Select>
      </div>
      <div className="grid grid-cols-2 gap-3">
        {trigger === "time" ? box("at", "Kitne baje", "time") : <>{box("level", "Kis price ke upar")}{box("since", "Kab se", "time")}{box("until", "Kab tak (expiry)", "time")}</>}
        {trigger === "combined" && box("volume_x", "Volume kitna guna")}
        {NUMBERS.map(([k, label]) => box(k, label))}
        {plan.exit_by && box("exit_by", "Intraday exit time", "time")}
      </div>
      {trigger === "combined" && <div className="flex items-center justify-between text-[13px]"><Label htmlFor="p-index">NIFTY future VWAP ke upar ho</Label><Switch id="p-index" checked={withIndex} onCheckedChange={setWithIndex} /></div>}
      <div className="flex items-center justify-between text-[13px]"><Label htmlFor="p-trail">Trailing: T1 par stop ko entry par lao</Label><Switch id="p-trail" checked={trail} onCheckedChange={setTrail} /></div>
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
        {p.news && <Notice tone="warn"><b>Nayi company news:</b> {p.news}. Approve karne se pehle padho.</Notice>}
        <div>
          <KV label="Kab kharidna hai" value={<span className="whitespace-normal font-sans text-[13px]">{when(p)}</span>} />
          <KV label="Max entry price" value={`₹${price(p.high)}`} />
          <KV label="Stop loss" value={<span className="text-loss">₹{price(p.stop)}</span>} />
          <KV label="Target 1 / 2" value={<span className="text-profit">₹{price(p.target)} / ₹{price(p.target2)}</span>} />
          <KV label="Quantity" value={`${p.qty} · ${rupees(p.qty * p.high)}`} />
          <KV label="Risk / reward" value={`${rupees(p.risk_rupees)} / ${rupees(p.reward_rupees)} (charges se pehle)`} />
          <KV label="Expected P&L" value={p.expected === null ? "Abhi proven record nahi hai" : `${signedRupees(p.expected)} average`} />
          <KV label="Exit" value={p.exit_by ? `target, stop ya ${p.exit_by}` : `target, stop ya ${p.hold} trading days`} />
          <KV label="Gap rule" value="max entry ke upar ya stop ke neeche khule to SKIP" />
        </div>
        {open && (
          <div className="flex flex-wrap gap-2">
            {p.status === "DRAFT" && <Button size="sm" disabled={busy} onClick={() => act(`${p.symbol} approve ho gaya`, `/trade/plans/${p.id}/approve`)}><Check /> Approve</Button>}
            <Button size="sm" variant="outline" disabled={busy} onClick={onEdit}><Pencil /> Edit</Button>
            <Button size="sm" variant="outline" disabled={busy} onClick={() => act(`${p.symbol} hata diya`, `/trade/plans/${p.id}/reject`)}><X /> Reject</Button>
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
      <PageHeader title="Kal Ka Trade Plan" description={data ? `Trading day: ${day(data.day)}. Jo approve karoge wahi chalega.` : "Agle trading day ka plan"} />
      <LoadError error={error} />
      {isLoading && !data && <Loading rows={6} />}
      {data && !data.plans.length && <Card><Empty title="No trade">Is din ke liye koi plan nahi hai: ya to market weak hai, ya koi setup pass nahi hua. Ideas page se khud bhi jod sakte ho.</Empty></Card>}
      <div className="grid gap-4 xl:grid-cols-2">{data?.plans.map((p) => <PlanCard key={p.id} p={p} onEdit={() => setEditing(p)} />)}</div>
      <Dialog open={!!editing} onOpenChange={(o) => !o && setEditing(null)}>
        <DialogContent>
          <DialogHeader><DialogTitle>{editing?.symbol} badlo</DialogTitle><DialogDescription>Risk aur 1:1.5 ki limit yahan bhi lagti hai. Badalne par dobara approve karna hoga.</DialogDescription></DialogHeader>
          {editing && <Edit key={editing.id} plan={editing} close={() => setEditing(null)} />}
        </DialogContent>
      </Dialog>
    </>
  );
}
