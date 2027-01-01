"use client";

// What the worker is doing: the job running now, the ones waiting behind it, and how the latest ended.

import { ListOrdered, Loader2 } from "lucide-react";

import { LoadError, Loading, Notice } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ago, dateTime, duration, num } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { JobQueue } from "@/lib/types";

const ROW = "flex flex-wrap items-center gap-x-3 gap-y-0.5 border-b border-separator py-2.5 text-[13.5px] last:border-0";
const HEADING = "pb-1 text-[13px] font-semibold";

export const useQueue = () => useApi<JobQueue>("/system/queue", { refreshInterval: 3_000 });

export function JobQueueCard() {
  const { data: q, error, isLoading } = useQueue();
  return (
    <Card>
      <CardHeader>
        <CardTitle><ListOrdered className="size-4 text-slate-400" /> Job queue</CardTitle>
        {q && <span className="flex gap-1.5"><Badge variant={q.running.length ? "primary" : "default"}>{q.running.length} running</Badge><Badge variant={q.waiting.length ? "warn" : "default"}>{q.waiting.length} waiting</Badge></span>}
      </CardHeader>
      <CardContent className="space-y-5">
        <LoadError error={error} />
        {isLoading && !q && <Loading rows={4} />}
        {q?.error && <Notice tone="loss">{q.error}</Notice>}
        {q && (
          <>
            <section>
              <h3 className={HEADING}>Running now</h3>
              {!q.running.length && <p className="text-[13px] text-muted-foreground">Nothing is running.</p>}
              {q.running.map((r) => (
                <div key={r.id} className={ROW}>
                  <Loader2 className="size-4 shrink-0 animate-spin text-primary" />
                  <span className="min-w-0 flex-1 basis-52 font-medium">{r.label}</span>
                  <span className="num text-muted-foreground">{r.result && `${r.result} · `}started {ago(r.started_at)}</span>
                </div>
              ))}
            </section>
            {q.waiting.length > 0 && (
              <section>
                <h3 className={HEADING}>Waiting <span className="font-normal text-muted-foreground">data jobs run one at a time, in this order; up to three quick ones run beside them</span></h3>
                <ol>
                  {q.waiting.map((w, i) => (
                    <li key={i} className={ROW}><span className="num w-4 shrink-0 text-center text-muted-foreground">{i + 1}</span><span className="min-w-0 flex-1">{w.label}</span></li>
                  ))}
                </ol>
              </section>
            )}
            {q.recent.length > 0 && (
              <section>
                <h3 className={HEADING}>Finished</h3>
                <div className="max-h-80 overflow-y-auto">
                  {q.recent.map((r) => (
                    <div key={r.id} className={ROW}>
                      <Badge variant={r.error ? "loss" : "profit"} className="w-14 shrink-0 justify-center">{r.error ? "failed" : "done"}</Badge>
                      <div className="min-w-0 flex-1 basis-52">
                        <div className="font-medium">{r.label}</div>
                        <div className={r.error ? "break-words text-xs text-loss" : "break-words text-xs text-muted-foreground"}>{r.error || r.result || "—"}</div>
                      </div>
                      <span className="num text-xs text-muted-foreground">{dateTime(r.started_at)}{r.ms ? ` · ${r.ms < 60_000 ? `${num(r.ms / 1000, 0)}s` : duration(r.ms / 1000)}` : ""}</span>
                    </div>
                  ))}
                </div>
              </section>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}
