"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";

import { Change } from "@/components/shared/change";
import { price } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { TapeItem } from "@/lib/types";

/**
 * The tape across the top: each index's last close, scrolling like a news ticker. The list is drawn twice
 * and slides by half its width, so the loop has no seam. It pauses under the pointer or a finger.
 */
export function PriceTicker() {
  const { data } = useApi<TapeItem[]>("/research/tape");
  const items = data ?? [];

  // A steady reading speed whatever the content's width.
  const track = useRef<HTMLDivElement>(null);
  const [seconds, setSeconds] = useState(40);
  useEffect(() => {
    const el = track.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setSeconds(Math.max(30, el.scrollWidth / 2 / 30))); // 30px a second: readable
    ro.observe(el);
    return () => ro.disconnect();
  }, [items.length]);

  const row = (hidden: boolean) => (
    <div className="flex items-stretch" aria-hidden={hidden || undefined}>
      {items.map((i) => (
        <Link
          key={i.name}
          href="/market"
          tabIndex={-1}
          className="inline-flex shrink-0 items-center gap-2 whitespace-nowrap border-r border-separator px-5 text-[12.5px] leading-none transition-colors hover:bg-secondary/60"
        >
          <span className="font-semibold tracking-[0.01em]">{i.name}</span>
          <span className="num font-medium">{price(i.close)}</span>
          <Change value={i.change_pct} />
        </Link>
      ))}
    </div>
  );

  return (
    <div className="material fixed inset-x-0 top-0 z-40 border-b border-separator pt-safe">
      {items.length ? (
        <div className="ticker relative flex h-8 items-stretch overflow-hidden" aria-label="Index closes" role="marquee">
          <div ref={track} className="ticker-track flex items-stretch" style={{ animationDuration: `${seconds}s` }}>
            {row(false)}
            {row(true)}
          </div>
        </div>
      ) : (
        <div className="flex h-8 items-center px-5 text-[12px] text-muted-foreground">{data ? "No market data yet" : "Loading…"}</div>
      )}
    </div>
  );
}
