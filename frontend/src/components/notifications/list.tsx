"use client";

import { AlertTriangle, CircleCheck, type LucideIcon } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { useSWRConfig } from "swr";

import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { api } from "@/lib/api";
import { ago, dateTime } from "@/lib/format";
import type { AppNotification } from "@/lib/types";
import { cn } from "@/lib/utils";

const KIND: Record<string, { title: string; icon: LucideIcon; tone: string }> = {
  DataReady: { title: "New market data", icon: CircleCheck, tone: "bg-profit-soft text-profit" },
  DataLate: { title: "NSE data is late", icon: AlertTriangle, tone: "bg-warn-soft text-amber-900" },
  DataDoubts: { title: "Check the day's data", icon: AlertTriangle, tone: "bg-warn-soft text-amber-900" },
  JobFailed: { title: "A job failed", icon: AlertTriangle, tone: "bg-loss-soft text-loss" },
};

function kind(n: AppNotification) {
  return KIND[n.type] ?? { title: n.type, icon: AlertTriangle, tone: "bg-secondary text-muted-foreground" };
}

/** Marks notifications read (none given: all of them) and refreshes every list and the bell. */
export function useMarkRead() {
  const { mutate } = useSWRConfig();
  return async (ids: number[] = []) => {
    try {
      await api("/notifications/read", "POST", { ids });
      await mutate((key) => typeof key === "string" && key.startsWith("/notifications"));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    }
  };
}

function Detail({ n, onClose }: { n: AppNotification; onClose: () => void }) {
  const k = kind(n);
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        <DialogHeader>
          <div className="flex items-center gap-3">
            <span className={cn("grid size-10 shrink-0 place-items-center rounded-full", k.tone)}>
              <k.icon className="size-5" />
            </span>
            <div className="min-w-0">
              <DialogTitle>{k.title}</DialogTitle>
              <div className="num text-[12px] text-muted-foreground">
                {dateTime(n.ts)} · {ago(n.ts)}
              </div>
            </div>
          </div>
        </DialogHeader>
        <DialogDescription className="whitespace-pre-wrap break-words text-[14px] text-foreground">{n.message}</DialogDescription>
      </DialogContent>
    </Dialog>
  );
}

export function NotificationList({ rows, compact }: { rows: AppNotification[]; compact?: boolean }) {
  const markRead = useMarkRead();
  const [open, setOpen] = useState<AppNotification | null>(null);
  return (
    <>
      {open && <Detail n={rows.find((r) => r.id === open.id) ?? open} onClose={() => setOpen(null)} />}
      <ul className="divide-y divide-slate-100">
        {rows.map((n) => {
          const k = kind(n);
          const unread = n.read_at === null;
          return (
            <li key={n.id}>
              <button
                type="button"
                onClick={() => {
                  setOpen(n);
                  if (unread) markRead([n.id]);
                }}
                className={cn("flex w-full gap-3 px-4 py-3 text-left transition-colors", unread ? "bg-accent/30 hover:bg-accent/50" : "hover:bg-secondary/60")}
              >
                <span className={cn("grid size-8 shrink-0 place-items-center rounded-full", k.tone)}>
                  <k.icon className="size-4" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-baseline justify-between gap-2">
                    <span className={cn("truncate text-[14px]", unread ? "font-semibold text-foreground" : "font-medium text-muted-foreground")}>{k.title}</span>
                    <span className="num shrink-0 text-[11px] text-muted-foreground" title={dateTime(n.ts)}>
                      {compact ? ago(n.ts) : dateTime(n.ts)}
                    </span>
                  </span>
                  <span className={cn("mt-0.5 block text-[12.5px] leading-snug text-muted-foreground", compact && "line-clamp-2")}>{n.message}</span>
                </span>
                {unread && <span className="mt-1.5 size-2 shrink-0 rounded-full bg-primary" aria-label="unread" />}
              </button>
            </li>
          );
        })}
      </ul>
    </>
  );
}
