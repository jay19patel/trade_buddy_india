"use client";

// What companies told NSE, in NSE's own summary: the owner's companies first, routine notices left out.

import { useState } from "react";
import Link from "next/link";
import { ExternalLink } from "lucide-react";

import { PageHeader } from "@/components/shared/page";
import { Empty, LoadError, Loading, Notice } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ago, dateTime } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { NewsPage } from "@/lib/types";

const WHOSE = { mine: "Meri companies", nifty500: "NIFTY 500", all: "Sab" };
const LEAST = { "2": "Sirf badi khabar", "1": "Routine chhod kar", "0": "Sab kuch" };
const DAYS = { "1": "Aaj", "3": "3 din", "7": "7 din", "30": "30 din" };

function Pick({ label, value, options, onChange }: { label: string; value: string; options: Record<string, string>; onChange: (v: string) => void }) {
  return <Select value={value} onValueChange={onChange}><SelectTrigger aria-label={label} className="w-40"><SelectValue /></SelectTrigger><SelectContent>{Object.entries(options).sort(([a], [b]) => (label === "Kitni" ? Number(b) - Number(a) : Number(a) - Number(b))).map(([k, v]) => <SelectItem key={k} value={k}>{v}</SelectItem>)}</SelectContent></Select>;
}

export default function NewsPageView() {
  const [whose, setWhose] = useState("mine");
  const [least, setLeast] = useState("1");
  const [days, setDays] = useState("3");
  const [q, setQ] = useState("");
  const { data, error, isLoading } = useApi<NewsPage>(`/news?${new URLSearchParams({ whose, least, days, q })}`);
  return (
    <>
      <PageHeader title="Company News" description={data?.newest ? `Companies ne NSE ko jo bataya, uska summary. Sabse nayi khabar ${ago(data.newest)}.` : "Companies ne NSE ko jo bataya, uska summary"} />
      <Tabs value={whose} onValueChange={setWhose}><TabsList>{Object.entries(WHOSE).map(([k, v]) => <TabsTrigger key={k} value={k} className="flex-none">{v}</TabsTrigger>)}</TabsList></Tabs>
      <div className="flex flex-wrap gap-2">
        <Input value={q} maxLength={60} onChange={(e) => setQ(e.target.value)} placeholder="Company dhoondo" aria-label="Company dhoondo" className="max-w-52" />
        <Pick label="Kitni" value={least} options={LEAST} onChange={setLeast} /><Pick label="Kab se" value={days} options={DAYS} onChange={setDays} />
      </div>
      <LoadError error={error} />
      {isLoading && !data && <Loading rows={6} />}
      {data && !data.newest && <Notice tone="warn">Abhi news padhi nahi gayi. <Link href="/system" className="underline">Data & system</Link> par “Read the companies&apos; announcements” chalao. Uske baad ye har ghante apne aap hota hai.</Notice>}
      {data && (
        <Card><CardContent className="p-0">
          {!data.rows.length && <Empty title="Koi news nahi">{whose === "mine" && !data.companies ? "Watchlist me stock jodo: uski, tumhare plans ki aur holdings ki news yahan aayegi." : "Filter badal kar dekho."}</Empty>}
          {data.rows.map((n) => (
            <article key={n.id} className="space-y-1 border-b border-separator px-5 py-3.5 text-[13.5px] last:border-0">
              <div className="flex flex-wrap items-center gap-2">
                <Link href={`/stocks/${encodeURIComponent(n.symbol)}`} className="font-semibold hover:text-primary">{n.symbol}</Link><Badge variant={n.weight === 2 ? "warn" : "default"}>{n.subject}</Badge>
                <span className="num ml-auto text-xs text-muted-foreground">{dateTime(n.at)}</span>
              </div>
              <p className="break-words text-muted-foreground">{n.text || n.name}</p>
              {n.url && <a href={n.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-[12.5px] text-primary hover:underline">Poora document <ExternalLink className="size-3" /></a>}
            </article>
          ))}
        </CardContent></Card>
      )}
      {data?.rows.length === 200 && <p className="text-xs text-muted-foreground">Sirf sabse nayi 200 dikh rahi hain. Filter lagao.</p>}
      <p className="text-xs text-muted-foreground">Summary NSE ka hai, is app ka nahi. “Badi khabar” sirf subject dekh kar chuni jaati hai. Trade se pehle poora document padho.</p>
    </>
  );
}
