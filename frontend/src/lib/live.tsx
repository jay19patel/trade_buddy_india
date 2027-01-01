"use client";

// The live connection: one WebSocket to the backend for the whole app. Every event refreshes the data it
// changes (through SWR) and the important ones toast.

import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import useSWR, { useSWRConfig, type SWRConfiguration } from "swr";
import { toast } from "sonner";

import { api, backoff, fetcher } from "@/lib/api";
import type { LiveEvent } from "@/lib/types";

interface Live {
  connected: boolean;
  events: LiveEvent[];
}

const LiveContext = createContext<Live>({ connected: false, events: [] });

// The backend pings every 2s: a socket silent this long is dead even if the browser has not noticed.
const SILENT_MS = 15_000;

// Which cached reads each event makes stale.
const REFRESH: Record<string, string[]> = {
  DataReady: ["/research", "/trade", "/holdings", "/system", "/notifications", "/calendar"],
  ResearchRebuilt: ["/research", "/holdings", "/system", "/calendar"],
  DataLate: ["/system", "/notifications"],
  DataDoubts: ["/notifications"],
  CalendarChanged: ["/calendar"],
  JobFailed: ["/system", "/notifications", "/agents"],
  AgentRan: ["/agents", "/trade", "/system"],
  SettingsChanged: ["/agents", "/settings", "/reports", "/system", "/broker", "/trade"],
  PlanChanged: ["/trade", "/system"],
  TradeAlert: ["/trade", "/settings", "/notifications"],
  NewsRead: ["/news", "/system"],
  ReportReady: ["/reports", "/system"],
  BrokerConnected: ["/broker"],
  BrokerSynced: ["/broker", "/system"],
};

async function wsUrl(): Promise<string> {
  const configured = process.env.NEXT_PUBLIC_WS_URL;
  if (configured) return configured;
  // The dashboard's /api is proxied, but /ws is not, and the session cookie belongs to the
  // dashboard's host: the backend says where its socket is and hands a one-time ticket into it.
  const { url, ticket } = await api<{ url: string; ticket: string }>("/auth/ws");
  return `${url}?ticket=${encodeURIComponent(ticket)}`;
}

function announce(e: LiveEvent) {
  if (e.type === "DataReady") toast.success("New market data", { description: e.message });
  if (e.type === "DataLate") toast.warning("NSE data is late", { description: e.message, duration: 15_000 });
  if (e.type === "TradeAlert") (e.level === "info" ? toast.info : e.level === "warning" ? toast.warning : toast.error)("Trading", { description: e.message, duration: 15_000 });
  if (e.type === "ReportReady") toast.success(e.message);
  if (e.type === "JobFailed") toast.error("A job failed", { description: e.message, duration: 15_000 });
}

export function LiveProvider({ children }: { children: ReactNode }) {
  const { mutate } = useSWRConfig();
  const [connected, setConnected] = useState(false);
  const [events, setEvents] = useState<LiveEvent[]>([]);
  const attempt = useRef(0);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    let heard = 0;
    let opened = false;
    const retry = () => {
      timer = setTimeout(connect, backoff(attempt.current));
      attempt.current += 1;
    };
    const watchdog = setInterval(() => {
      if (ws?.readyState === WebSocket.OPEN && Date.now() - heard > SILENT_MS) ws.close();
    }, 5_000);

    const connect = async () => {
      try {
        const url = await wsUrl();
        if (stopped) return;
        ws = new WebSocket(url);
      } catch {
        setConnected(false);
        if (!stopped) retry();
        return;
      }
      ws.onopen = () => {
        setConnected(true);
        heard = Date.now();
        attempt.current = 0;
        // Events sent while the socket was down are gone: every cached read is refetched once.
        if (opened) void mutate(() => true);
        opened = true;
      };
      ws.onmessage = (msg) => {
        let e: LiveEvent;
        try {
          e = JSON.parse(msg.data) as LiveEvent;
        } catch {
          return;
        }
        heard = Date.now();
        if (e.type === "Hello" || e.type === "Ping") return;
        setEvents((prev) => [e, ...prev].slice(0, 100));
        const prefixes = REFRESH[e.type];
        if (prefixes) mutate((key) => typeof key === "string" && prefixes.some((p) => key.startsWith(p)));
        announce(e);
      };
      ws.onclose = () => {
        setConnected(false);
        if (!stopped) retry();
      };
      ws.onerror = () => ws?.close();
    };
    void connect();
    return () => {
      stopped = true;
      clearTimeout(timer);
      clearInterval(watchdog);
      ws?.close();
    };
  }, [mutate]);

  return <LiveContext.Provider value={{ connected, events }}>{children}</LiveContext.Provider>;
}

export function useLive(): Live {
  return useContext(LiveContext);
}

/** A backend read, cached and shared by key. Pass null to skip. */
export function useApi<T>(path: string | null, config?: SWRConfiguration<T>) {
  return useSWR<T>(path, fetcher, { revalidateOnFocus: true, keepPreviousData: true, ...config });
}
