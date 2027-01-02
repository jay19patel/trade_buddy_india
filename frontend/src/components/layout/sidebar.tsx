"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { CandlestickChart, ChevronRight } from "lucide-react";

import { isActive, NAV } from "@/components/layout/nav";
import { useLive } from "@/lib/live";
import { cn } from "@/lib/utils";

const KEY = "sidebar-sections";

/** The sections the owner opened or closed by hand, kept in this browser. */
function read(): Record<string, boolean> {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? "{}");
  } catch {
    return {};
  }
}

function SidebarBody() {
  const pathname = usePathname();
  const { connected } = useLive();
  const [toggled, setToggled] = useState(read); // drawn only after the login is known, so never on the server
  const toggle = (group: string, open: boolean) => {
    const next = { ...toggled, [group]: open };
    setToggled(next);
    try {
      localStorage.setItem(KEY, JSON.stringify(next));
    } catch {
      // Storage is blocked: it holds until the page is reloaded.
    }
  };

  return (
    <div className="flex h-full flex-col">
      <div className="flex h-14 items-center gap-2.5 px-5">
        <div className="grid size-8 place-items-center rounded-[9px] bg-primary text-primary-foreground">
          <CandlestickChart className="size-[18px]" />
        </div>
        <div className="leading-tight">
          <div className="text-[15px] font-semibold tracking-[-0.01em]">TradeBuddy</div>
          <div className="text-[11px] text-muted-foreground">Indian market research</div>
        </div>
      </div>
      <nav className="flex-1 space-y-5 overflow-y-auto px-3 pt-2 pb-4 no-scrollbar">
        {NAV.map((group) => {
          const inside = group.items.some((item) => isActive(pathname, item.href));
          const open = toggled[group.group] ?? true;
          return (
            <div key={group.group}>
              <button
                type="button"
                aria-expanded={open}
                onClick={() => toggle(group.group, !open)}
                className={cn("mb-1 flex w-full items-center justify-between rounded-[9px] px-2.5 py-1 text-[12px] font-semibold outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring", inside && !open ? "text-foreground" : "text-muted-foreground")}
              >
                {group.group}
                <ChevronRight className={cn("size-3.5 transition-transform duration-150", open && "rotate-90")} />
              </button>
              {open && (
                <div className="space-y-0.5">
                  {group.items.map((item) => {
                    const active = isActive(pathname, item.href);
                    return (
                      <Link
                        key={item.href}
                        href={item.href}
                        aria-current={active ? "page" : undefined}
                        className={cn(
                          "flex h-9 items-center gap-2.5 rounded-[9px] px-2 text-[14px] font-medium transition-colors duration-100",
                          active ? "bg-secondary text-foreground" : "text-muted-foreground hover:bg-secondary hover:text-foreground",
                        )}
                      >
                        <span className={cn("grid size-6 shrink-0 place-items-center rounded-[7px] text-white", item.tint)}>
                          <item.icon className="size-[15px]" />
                        </span>
                        <span className="truncate">{item.label}</span>
                      </Link>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
      </nav>
      <div className="flex items-center gap-2 px-5 py-3.5 text-[12px] text-muted-foreground">
        <span className={cn("size-2 rounded-full", connected ? "bg-profit" : "bg-slate-300")} />
        {connected ? "Connected" : "Connecting…"}
      </div>
    </div>
  );
}

export function Sidebar() {
  return (
    <aside className="fixed top-(--ticker-h) bottom-0 left-0 z-30 hidden w-64 border-r border-separator bg-sidebar backdrop-blur-xl lg:block">
      <SidebarBody />
    </aside>
  );
}
