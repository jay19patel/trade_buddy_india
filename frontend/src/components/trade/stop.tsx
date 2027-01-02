"use client";

// The stop-everything switch and today's P&L: in the header of every page.

import { useState } from "react";
import Link from "next/link";
import { OctagonX } from "lucide-react";

import { useAct } from "@/components/trade/shared";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { pnlClass, signedRupees } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { LiveTrading } from "@/lib/types";

/** Shown without waiting for any data: it has to be there when the rest of the page is not. */
export function StopButton() {
  const { act, busy } = useAct();
  const [asking, setAsking] = useState(false);
  const stop = async (said: string, close_all: boolean) => {
    if (await act(said, "/trade/stop", { close_all })) setAsking(false);
  };
  return (
    <>
      <Button size="sm" variant="destructive" disabled={busy} onClick={() => setAsking(true)} aria-label="Stop everything"><OctagonX /> STOP</Button>
      <Dialog open={asking} onOpenChange={setAsking}>
        <DialogContent>
          <DialogHeader><DialogTitle>Stop everything?</DialogTitle><DialogDescription>New trades stop immediately. What should happen to open positions?</DialogDescription></DialogHeader>
          <DialogFooter>
            <Button variant="outline" disabled={busy} onClick={() => stop("New trades stopped", false)}>Stop new trades only</Button>
            <Button variant="destructive" disabled={busy} onClick={() => stop("Everything stopped, positions are being sold", true)}>Stop and sell everything</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

export function HeaderTrading() {
  const { data: d, error } = useApi<LiveTrading>("/trade/live", { refreshInterval: 10_000 });
  return (
    <>
      {d && !error && <Link href="/monitor" title="Today's P&L" className={`num hidden text-[13px] font-semibold sm:inline ${pnlClass(d.pnl)}`}>{signedRupees(d.pnl)}</Link>}
      {d?.stopped ? <Link href="/monitor" className="text-[12px] font-semibold text-loss">Stopped</Link> : <StopButton />}
    </>
  );
}
