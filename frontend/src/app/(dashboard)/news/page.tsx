"use client";

// What companies told NSE, in NSE's own summary: the owner's companies first, routine notices left out.

import { useState } from "react";
import Link from "next/link";
import { ExternalLink } from "lucide-react";

import { PageHeader } from "@/components/shared/page";
import { Pager } from "@/components/shared/pager";
import { Empty, LoadError, Loading, Notice } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ago, dateTime } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { NewsPage } from "@/lib/types";

const WHOSE = { mine: "My companies", nifty500: "NIFTY 500", all: "All" };
const LEAST = { "2": "Major news only", "1": "Without routine", "0": "Everything" };
const DAYS = { "1": "Today", "3": "3 days", "7": "7 days", "30": "30 days" };

function Pick({ label, value, options, onChange }: { label: string; value: string; options: Record<string, string>; onChange: (v: string) => void }) {
  return <Select value={value} onValueChange={onChange}><SelectTrigger aria-label={label} className="w-40"><SelectValue /></SelectTrigger><SelectContent>{Object.entries(options).sort(([a], [b]) => (label === "Importance" ? Number(b) - Number(a) : Number(a) - Number(b))).map(([k, v]) => <SelectItem key={k} value={k}>{v}</SelectItem>)}</SelectContent></Select>;
}

export default function NewsPageView() {
  const [whose, setWhose] = useState("all");
  const [least, setLeast] = useState("1");
  const [days, setDays] = useState("3");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  // A changed filter starts at the newest again.
  const filter = (set: (v: string) => void) => (v: string) => { set(v); setPage(1); };
  const turn = (to: number) => { setPage(to); window.scrollTo({ top: 0 }); };
  const { data, error, isLoading } = useApi<NewsPage>(`/news?${new URLSearchParams({ whose, least, days, q, page: String(page) })}`);
  return (
    <>
      <PageHeader title="Company News" description={data?.newest ? `A summary of what companies told NSE. Latest news ${ago(data.newest)}.` : "A summary of what companies told NSE"} />
      <Tabs value={whose} onValueChange={filter(setWhose)}><TabsList>{Object.entries(WHOSE).map(([k, v]) => <TabsTrigger key={k} value={k} className="flex-none">{v}</TabsTrigger>)}</TabsList></Tabs>
      <div className="flex flex-wrap gap-2">
        <Input value={q} maxLength={60} onChange={(e) => filter(setQ)(e.target.value)} placeholder="Search companies" aria-label="Search companies" className="max-w-52" />
        <Pick label="Importance" value={least} options={LEAST} onChange={filter(setLeast)} /><Pick label="Period" value={days} options={DAYS} onChange={filter(setDays)} />
      </div>
      <LoadError error={error} />
      {isLoading && !data && <Loading rows={6} />}
      {data && !data.newest && <Notice tone="warn">News has not been read yet. On <Link href="/system" className="underline">Data & system</Link>, run “Read the companies&apos; announcements”. After that it runs every hour by itself.</Notice>}
      {data && (
        <Card><CardContent className="p-0">
          {!data.rows.length && <Empty title="No news">{whose === "mine" && !data.companies ? "News on the companies in your plans and holdings appears here." : "Try a different filter."}</Empty>}
          {data.rows.map((n) => (
            <article key={n.id} className="space-y-1 border-b border-separator px-5 py-3.5 text-[13.5px] last:border-0">
              <div className="flex flex-wrap items-center gap-2">
                <Link href={`/stocks/${encodeURIComponent(n.symbol)}`} className="font-semibold hover:text-primary">{n.symbol}</Link><Badge variant={n.weight === 2 ? "warn" : "default"}>{n.subject}</Badge>
                <span className="num ml-auto text-xs text-muted-foreground">{dateTime(n.at)}</span>
              </div>
              <p className="break-words text-muted-foreground">{n.text || n.name}</p>
              {n.url && <a href={n.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-[12.5px] text-primary hover:underline">Full document <ExternalLink className="size-3" /></a>}
            </article>
          ))}
          {data.rows.length > 0 && <Pager data={data} label="news" onPage={turn} />}
        </CardContent></Card>
      )}
      <p className="text-xs text-muted-foreground">The summaries are from NSE, not from this app. “Major news” is chosen by the subject alone. Read the full document before you trade.</p>
    </>
  );
}
