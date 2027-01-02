"use client";

// One run from start to end: each step with its time, what was answered, and what was sent.

import { LoadError, Loading } from "@/components/shared/states";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { num } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { AgentRunDetail } from "@/lib/types";

const time = (ts: number) => new Date(ts * 1000).toLocaleTimeString("en-GB", { timeZone: "Asia/Kolkata" });
const BOX = "max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-xl bg-secondary p-3 font-mono text-[11.5px] leading-relaxed";

export const dollars = (v: number | null) => (v === null ? "price not known" : `$${v.toFixed(3)}`);

export function RunDialog({ id, onClose }: { id: number | null; onClose: () => void }) {
  const { data: shown, error } = useApi<AgentRunDetail>(id ? `/agents/runs/${id}` : null, { refreshInterval: (r) => (r?.status === "running" ? 2_000 : 0) });
  const r = shown?.id === id ? shown : undefined; // the last one is kept while the next loads
  return (
    <Dialog open={id !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[88vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader><DialogTitle>{r ? r.label : "Run"}</DialogTitle></DialogHeader>
        <LoadError error={error} />
        {!r && !error && <Loading rows={5} />}
        {r && (
          <div className="min-w-0 space-y-5 text-[13.5px]">
            <p className="num text-muted-foreground">{r.model || "no model asked"} · {num(r.tokens_in, 0)} tokens in, {num(r.tokens_out, 0)} out · {dollars(r.cost)}</p>
            {(r.error || r.summary) && <p className={r.error ? "break-words text-loss" : "font-medium"}>{r.error || r.summary}</p>}
            <section>
              <h3 className="pb-1 text-[13px] font-semibold">Steps</h3>
              <ol>
                {r.steps.map((s, i) => (
                  <li key={i} className="flex gap-3 border-b border-separator py-2 last:border-0"><span className="num shrink-0 text-muted-foreground">{time(s.at)}</span><span className="min-w-0 break-words">{s.text}</span></li>
                ))}
              </ol>
            </section>
            {r.answer !== null && <details><summary className="cursor-pointer text-[13px] font-semibold">What it answered</summary><pre className={`mt-2 ${BOX}`}>{JSON.stringify(r.answer, null, 2)}</pre></details>}
            {r.sent && <details><summary className="cursor-pointer text-[13px] font-semibold">What it was sent</summary><pre className={`mt-2 ${BOX}`}>{r.sent}</pre></details>}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
