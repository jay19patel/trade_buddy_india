"use client";

import { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { Lock } from "lucide-react";

import { ALL_NAV, isActive } from "@/components/layout/nav";
import { ModeBadge } from "@/components/trade/shared";
import { HeaderTrading } from "@/components/trade/stop";
import { NotificationsBell } from "@/components/layout/notifications-bell";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { useLive } from "@/lib/live";
import { cn } from "@/lib/utils";

/** True while the page's large title (`data-large-title`) is on screen; the bar then leaves the title to it. */
function useLargeTitleInView(pathname: string): boolean {
  const [seen, setSeen] = useState<{ path: string; inView: boolean } | null>(null);
  useEffect(() => {
    let io: IntersectionObserver | undefined;
    const attach = () => {
      const el = document.querySelector("[data-large-title]");
      if (!el) return false;
      io = new IntersectionObserver(([e]) => setSeen({ path: pathname, inView: e.isIntersecting }), { rootMargin: "-90px 0px 0px 0px" });
      io.observe(el);
      return true;
    };
    // The title can render after the page's data arrives, so keep looking until it does.
    const mo = new MutationObserver(() => attach() && mo.disconnect());
    if (!attach()) mo.observe(document.body, { childList: true, subtree: true });
    return () => {
      io?.disconnect();
      mo.disconnect();
    };
  }, [pathname]);
  return seen?.path === pathname && seen.inView;
}

export function Header() {
  const pathname = usePathname();
  const router = useRouter();
  const { connected } = useLive();
  const largeTitleInView = useLargeTitleInView(pathname);

  const title = ALL_NAV.find((n) => isActive(pathname, n.href))?.label ?? "TradeBuddy";
  const lock = async () => {
    await api("/auth/logout", "POST");
    router.replace("/login");
  };

  return (
    <header className={cn("material sticky top-(--ticker-h) z-30 transition-[border-color] duration-200", largeTitleInView ? "border-b border-transparent" : "border-b border-separator")}>
      <div className="flex h-12 items-center gap-2 px-4 sm:gap-3 lg:h-14 lg:px-6">
        <div className={cn("flex min-w-0 items-center gap-2 transition-opacity duration-200", largeTitleInView ? "opacity-0" : "opacity-100")}>
          <div className="truncate text-[17px] font-semibold tracking-[-0.02em]">{title}</div>
          <span
            className={cn("size-2 shrink-0 rounded-full lg:hidden", connected ? "bg-profit" : "bg-slate-300")}
            title={connected ? "Connected" : "Connecting…"}
          />
        </div>

        <div className="flex-1" />

        <HeaderTrading />
        <ModeBadge />
        <NotificationsBell />

        <Button variant="outline" size="icon-sm" onClick={lock} title="Lock the dashboard" className="rounded-full" aria-label="Lock">
          <Lock className="size-4" />
        </Button>
      </div>
    </header>
  );
}
