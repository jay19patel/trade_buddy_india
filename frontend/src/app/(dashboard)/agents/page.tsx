"use client";

// The AI agents: who is running, who waits, what each said, and whether listening to them pays.

import { useState } from "react";
import Link from "next/link";
import { Settings } from "lucide-react";
import { toast } from "sonner";

import { AgentCard } from "@/components/agents/agent-card";
import { dollars, RunDialog } from "@/components/agents/run-dialog";
import { Change } from "@/components/shared/change";
import { PageHeader, SectionLabel } from "@/components/shared/page";
import { Stat } from "@/components/shared/stat";
import { Empty, LoadError, Loading, Notice } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { ago, dateTime, num } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { Agent, AgentDecision, AgentsOverview } from "@/lib/types";

const ACTION: Record<string, [string, "profit" | "loss" | "warn" | "default" | "primary"]> = {
  good: ["Good", "profit"], take: ["Take", "profit"], neutral: ["Neutral", "default"], hold: ["Hold", "default"], wait: ["Wait", "default"],
  bad: ["Avoid", "loss"], skip: ["Skip", "loss"], close: ["Close", "loss"], raise_stop: ["Raise stop", "warn"], propose: ["Proposal", "primary"],
};

function Decision({ d, label, onOpen }: { d: AgentDecision; label: string; onOpen: () => void }) {
  const [text, tone] = ACTION[d.action] ?? [d.action, "default"];
  return (
    <div className="border-b border-separator px-4 py-3 text-[13.5px] last:border-0">
      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
        <Badge variant={tone}>{text}</Badge>
        {d.symbol ? <Link href={`/stocks/${encodeURIComponent(d.symbol)}`} className="font-semibold hover:underline">{d.symbol}</Link> : <span className="font-semibold">{d.strategy.replaceAll("_", " ")}</span>}
        <span className="num text-muted-foreground">{d.confidence}% sure</span>
        <span className="ml-auto flex items-center gap-2 text-xs text-muted-foreground">
          {d.result_pct !== null ? <Change value={d.result_pct} /> : d.outcome}
          <button type="button" className="hover:underline" onClick={onOpen}>{label} · {dateTime(d.at)}</button>
        </span>
      </div>
      <p className="mt-1 leading-snug">{d.reason}</p>
      {d.risk && <p className="mt-0.5 text-[12.5px] leading-snug text-muted-foreground">Risk: {d.risk}</p>}
    </div>
  );
}

export default function AgentsPage() {
  const { data: d, error, isLoading, mutate } = useApi<AgentsOverview>("/agents", { refreshInterval: 3_000 });
  const [open, setOpen] = useState<number | null>(null);
  const [asked, setAsked] = useState("");
  const [whose, setWhose] = useState("all");
  const label = Object.fromEntries(d?.agents.map((a) => [a.id, a.label]) ?? []);
  const said = d?.decisions.filter((x) => whose === "all" || x.agent === whose) ?? [];
  const count = (state: Agent["state"]) => d?.agents.filter((a) => a.state === state).length ?? 0;

  const run = async (a: Agent) => {
    setAsked(a.id);
    try {
      await api(`/agents/${a.id}/run`, "POST");
      toast.success(`In the queue: ${a.label}`);
      await mutate();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    } finally {
      setAsked("");
    }
  };

  return (
    <>
      <PageHeader
        title="AI agents" description="They judge what the code found. Entries, stops, sizes and limits stay with the code."
        actions={<Button asChild size="sm" variant="outline"><Link href="/settings#ai"><Settings /> Models and limits</Link></Button>}
      />
      <LoadError error={error} />
      {isLoading && !d && <Loading rows={8} />}
      {d && (
        <>
          {!d.on && <Notice tone="warn">{d.enabled ? "No model is set. Choose one" : "The agents are off. Add a model and its API key, and switch them on"} under <Link href="/settings#ai" className="font-semibold underline">Settings, AI</Link>.</Notice>}
          {d.queue_error && <Notice tone="loss">{d.queue_error}</Notice>}
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Running now" value={count("running")} hint={`${count("queued")} in the queue`} />
            <Stat label="Spent today" value={`$${d.today.cost.toFixed(2)}`} hint={`of $${num(d.today.most_cost)} a day`} valueClass={d.today.cost >= d.today.most_cost ? "text-loss" : undefined} />
            <Stat label="Calls today" value={d.today.calls} hint={`of ${d.today.most_calls}`} valueClass={d.today.calls >= d.today.most_calls ? "text-loss" : undefined} />
            <Stat label="What they may do" value={d.auto ? "Paper trades" : "Advise only"} hint={d.models.length ? <span className="break-all">{d.models.join(", then ")}</span> : "no model"} />
          </div>
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {d.agents.map((a) => <AgentCard key={a.id} agent={a} busy={asked === a.id} onRun={() => run(a)} onOpen={setOpen} />)}
          </div>
          {d.scan && <p className="px-1 text-[12.5px] text-muted-foreground">Last intraday scan {ago(d.scan.at)}: {d.scan.text}.</p>}

          <SectionLabel title="Does listening to them pay?" hint="every trade they judged, taken or not, after costs" />
          <Card>
            <CardContent className="p-0">
              <Table>
                <TableHeader><TableRow><TableHead>Agent</TableHead><TableHead className="text-right">Code alone</TableHead><TableHead className="text-right">Only its yes</TableHead><TableHead>What it means</TableHead></TableRow></TableHeader>
                <TableBody>
                  {d.record.map((r) => {
                    const a = r.all.average_pct, y = r.yes.average_pct;
                    return (
                      <TableRow key={r.agent}>
                        <TableCell className="font-medium">{label[r.agent]}</TableCell>
                        <TableCell className="text-right"><Change value={a} /><div className="num text-[11.5px] text-muted-foreground">{r.all.trades} trades</div></TableCell>
                        <TableCell className="text-right"><Change value={y} /><div className="num text-[11.5px] text-muted-foreground">{r.yes.trades} trades</div></TableCell>
                        <TableCell className="min-w-[190px] whitespace-normal text-[13px] text-muted-foreground">
                          {a === null || y === null ? `Not enough history: needs ${r.needed} finished trades in each` : y <= a ? "It does not choose better than the code" : y <= 0 ? "It chooses better, but still loses" : "It chooses better, and makes money so far"}
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </CardContent>
          </Card>

          <div className="grid items-start gap-3 xl:grid-cols-5">
            <Card className="xl:col-span-3">
              <CardHeader>
                <CardTitle>What they said</CardTitle>
                <Select value={whose} onValueChange={setWhose}>
                  <SelectTrigger size="sm" className="w-44" aria-label="Agent"><SelectValue /></SelectTrigger>
                  <SelectContent><SelectItem value="all">All agents</SelectItem>{d.agents.map((a) => <SelectItem key={a.id} value={a.id}>{a.label}</SelectItem>)}</SelectContent>
                </Select>
              </CardHeader>
              <CardContent className="max-h-[640px] overflow-y-auto p-0">
                {!said.length ? <Empty title="Nothing said yet">Opinions appear here after a run.</Empty> : said.map((x) => <Decision key={x.id} d={x} label={label[x.agent] ?? x.agent} onOpen={() => setOpen(x.run_id)} />)}
              </CardContent>
            </Card>
            <Card className="xl:col-span-2">
              <CardHeader><CardTitle>Log</CardTitle><span className="text-xs text-muted-foreground">open a run to see its steps</span></CardHeader>
              <CardContent className="max-h-[640px] overflow-y-auto p-0">
                {!d.runs.length ? <Empty title="No run yet" /> : d.runs.map((r) => (
                  <button key={r.id} type="button" onClick={() => setOpen(r.id)} className="block w-full border-b border-separator px-4 py-2.5 text-left text-[13px] last:border-0 hover:bg-secondary">
                    <span className="flex items-center gap-2">
                      <Badge variant={r.status === "failed" ? "loss" : r.status === "running" ? "primary" : "profit"}>{r.status}</Badge>
                      <span className="font-medium">{r.label}</span>
                      <span className="num ml-auto text-xs text-muted-foreground">{dateTime(r.started_at)}</span>
                    </span>
                    <span className={`mt-1 line-clamp-2 break-words ${r.error ? "text-loss" : "text-muted-foreground"}`}>{r.error || r.summary || r.step}</span>
                    <span className="num text-xs text-muted-foreground">{r.ms !== null ? `${num(r.ms / 1000, 0)}s · ` : ""}{r.calls} calls · {dollars(r.cost)}</span>
                  </button>
                ))}
              </CardContent>
            </Card>
          </div>
          <RunDialog id={open} onClose={() => setOpen(null)} />
        </>
      )}
    </>
  );
}
