"use client";

import { Briefcase, FlaskConical, Loader2, Play, Search, ShieldCheck, Zap, type LucideIcon } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ago, until } from "@/lib/format";
import type { Agent } from "@/lib/types";

const ICONS: Record<string, LucideIcon> = { researcher: Search, fund_manager: Briefcase, intraday: Zap, trade_manager: ShieldCheck, scientist: FlaskConical };
const STATE: Record<Agent["state"], [string, "default" | "primary" | "warn" | "loss" | "profit"]> = {
  running: ["Running", "primary"], queued: ["In queue", "warn"], failed: ["Failed", "loss"], idle: ["Ready", "profit"], off: ["Off", "default"],
};

export function AgentCard({ agent: a, busy, onRun, onOpen }: { agent: Agent; busy: boolean; onRun: () => void; onOpen: (run: number) => void }) {
  const Icon = ICONS[a.id] ?? Search;
  const [text, tone] = STATE[a.state];
  const going = a.state === "running" || a.state === "queued";
  const last = a.last;
  return (
    <article className="flex min-w-0 flex-col gap-3 rounded-[20px] bg-card p-4">
      <div className="flex items-start gap-3">
        <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-secondary">{a.state === "running" ? <Loader2 className="size-5 animate-spin text-primary" /> : <Icon className="size-5" />}</span>
        <div className="min-w-0 flex-1">
          <h3 className="text-[15px] font-semibold">{a.label}</h3>
          <p className="text-[12.5px] leading-snug text-muted-foreground">{a.does}</p>
        </div>
        <Badge variant={tone}>{text}{a.place ? ` #${a.place}` : ""}</Badge>
      </div>
      <div className="min-h-10 text-[13px] leading-snug">
        {a.state === "running" && last ? <p>{last.step || "Starting"}</p>
          : !last ? <p className="text-muted-foreground">Has not run yet.</p>
          : <p className={last.error ? "line-clamp-3 break-words text-loss" : "line-clamp-3 break-words"}>{last.error || last.summary}</p>}
        {a.note && <p className="mt-1 text-[12px] text-warn">{a.note}</p>}
      </div>
      <div className="mt-auto flex items-end justify-between gap-3 border-t border-separator pt-3">
        <p className="min-w-0 text-[12px] leading-snug text-muted-foreground">
          Runs {a.schedule}.{a.next_run ? ` Next ${until(a.next_run)}.` : ""}
          {last && <> Last <button type="button" className="text-primary hover:underline" onClick={() => onOpen(last.id)}>{ago(last.started_at)}</button>.</>}
        </p>
        <Button size="xs" variant="outline" aria-label={`Run ${a.label} now`} disabled={busy || going || a.state === "off"} onClick={onRun}>{busy ? <Loader2 className="animate-spin" /> : <Play />} Run</Button>
      </div>
    </article>
  );
}
