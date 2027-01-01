"use client";

import { useState } from "react";
import { Cpu, Database, Loader2, Play } from "lucide-react";
import { toast } from "sonner";

import { PageHeader } from "@/components/shared/page";
import { LoadError, Loading, Notice } from "@/components/shared/states";
import { EventLog } from "@/components/system/event-log";
import { JobQueueCard, useQueue } from "@/components/system/job-queue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { ago, day, hours, num, until } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { DatasetStatus, JobStatus, SystemStatus } from "@/lib/types";

const TONE: Record<DatasetStatus["status"], "profit" | "loss" | "warn" | "default"> = { ok: "profit", error: "loss", waiting: "warn", closed: "default", "": "default" };
const SAYS: Record<DatasetStatus["status"], string> = { ok: "in", error: "failed", waiting: "not published yet", closed: "market closed", "": "never asked for" };

export default function SystemPage() {
  const { data, error, isLoading, mutate } = useApi<SystemStatus>("/system/status", { refreshInterval: 10_000 });
  const { data: queue, mutate: readQueue } = useQueue();
  const waiting = new Set(queue?.waiting.map((w) => w.job));
  const [queued, setQueued] = useState<string | null>(null);

  const run = async (job: JobStatus) => {
    setQueued(job.id);
    try {
      await api(`/system/jobs/${job.id}/run`, "POST");
      toast.success(`Queued: ${job.label}`);
      await Promise.all([mutate(), readQueue()]);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    } finally {
      setQueued(null);
    }
  };

  return (
    <>
      <PageHeader title="Data & system" description={data ? `Backend up ${hours(data.uptime_seconds / 3600)} · ${data.dashboards} dashboard(s) connected · notifications ${data.notifications.join(", ") || "off"}` : "What is stored, the jobs and the event log"} />
      <LoadError error={error} />
      {isLoading && !data && <Loading rows={8} />}
      {data && (
        <>
          {!data.worker.up && <Notice tone="loss">A Celery worker is not answering, so its jobs wait. {data.worker.error}</Notice>}
          {!data.trader.up && <Notice tone="warn">The trader is not running{data.trader.at ? `: last seen ${ago(data.trader.at)}` : ""}. No plan is entered or sold until you start it with make dev-trader.</Notice>}
          {data.trader.up && data.trader.trouble && <Notice tone="loss">The trader has a problem: {data.trader.trouble}</Notice>}
          <JobQueueCard />
          <Card>
            <CardHeader>
              <CardTitle><Cpu className="size-4 text-slate-400" /> All jobs</CardTitle>
              <span className="flex gap-1.5">
                <Badge variant={data.worker.up ? "profit" : "loss"}>{data.worker.up ? "workers up" : "worker down"}</Badge>
                <Badge variant={data.trader.up ? "profit" : "warn"}>{data.trader.up ? "trader up" : "trader down"}</Badge>
              </span>
            </CardHeader>
            <CardContent className="p-0">
              <Table>
                <TableHeader><TableRow><TableHead>Job</TableHead><TableHead>When (IST)</TableHead><TableHead>Last run</TableHead><TableHead>Result</TableHead><TableHead>Next</TableHead><TableHead /></TableRow></TableHeader>
                <TableBody>
                  {data.jobs.map((j) => (
                    <TableRow key={j.id}>
                      <TableCell className="font-medium">{j.label}</TableCell>
                      <TableCell className="min-w-[140px] whitespace-normal text-muted-foreground">{j.schedule}</TableCell>
                      <TableCell className="text-muted-foreground">{ago(j.last_run)}{j.last_ms ? ` · ${num(j.last_ms / 1000, 0)}s` : ""}</TableCell>
                      <TableCell className="min-w-[200px] max-w-[380px] whitespace-normal text-xs">
                        {j.last_error ? <span className="text-loss">{j.last_error}</span> : <span className="text-muted-foreground">{j.running ? `running${j.last_result ? `: ${j.last_result}` : ""}` : j.last_result || "—"}</span>}
                      </TableCell>
                      <TableCell className="text-muted-foreground">{until(j.next_run)}</TableCell>
                      <TableCell className="text-right">
                        <Button size="xs" variant="outline" onClick={() => run(j)} disabled={j.running || waiting.has(j.id) || queued === j.id || !data.worker.up}>
                          {j.running || queued === j.id ? <Loader2 className="animate-spin" /> : <Play />} {j.running ? "Running" : waiting.has(j.id) ? "Waiting" : "Run"}
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle><Database className="size-4 text-slate-400" /> Data from NSE</CardTitle>
              <span className="text-xs text-muted-foreground">every file is also kept as NSE served it</span>
            </CardHeader>
            <CardContent className="p-0">
              <Table>
                <TableHeader><TableRow><TableHead>Dataset</TableHead><TableHead className="text-right">Days</TableHead><TableHead className="text-right">Rows</TableHead><TableHead>From</TableHead><TableHead>To</TableHead><TableHead>Last attempt</TableHead></TableRow></TableHeader>
                <TableBody>
                  {data.datasets.map((d) => (
                    <TableRow key={d.name}>
                      <TableCell className="font-medium">{d.label}</TableCell>
                      <TableCell className="num text-right">{d.history ? num(d.days, 0) : <span className="text-muted-foreground">latest</span>}</TableCell>
                      <TableCell className="num text-right">{num(d.rows, 0)}</TableCell>
                      <TableCell className="text-muted-foreground">{day(d.first)}</TableCell>
                      <TableCell className="text-muted-foreground">{day(d.last)}</TableCell>
                      <TableCell><Badge variant={TONE[d.status]} title={d.error || undefined}>{SAYS[d.status]}</Badge> <span className="text-xs text-muted-foreground">{ago(d.at)}</span></TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </>
      )}
      <EventLog />
    </>
  );
}
