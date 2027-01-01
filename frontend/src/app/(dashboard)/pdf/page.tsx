"use client";

// Every PDF report in one list: open it, keep it, or send it by email.

import { useState } from "react";
import Link from "next/link";
import { Download, FileText, Loader2, Mail } from "lucide-react";

import { PageHeader } from "@/components/shared/page";
import { Empty, LoadError, Loading, Notice } from "@/components/shared/states";
import { useAct } from "@/components/trade/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { dateTime } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { PdfReports } from "@/lib/types";

const KINDS = { all: "All", daily: "Daily", weekly: "Weekly" };

export default function PdfPage() {
  const { data, error, isLoading } = useApi<PdfReports>("/reports");
  const { act, busy } = useAct();
  const [kind, setKind] = useState("all");
  const [sending, setSending] = useState("");
  const rows = (data?.rows ?? []).filter((r) => kind === "all" || r.kind === kind);
  const to = data?.to.join(", ") ?? "";
  return (
    <>
      <PageHeader
        title="PDF Reports"
        description="The daily report is made every trading day in the evening, the weekly review on Saturday morning. Both are automatic."
        actions={<>
          <Button size="sm" variant="outline" disabled={busy} onClick={() => act("The daily report is being made", "/system/jobs/report.daily/run")}>Make daily now</Button>
          <Button size="sm" variant="outline" disabled={busy} onClick={() => act("The weekly review is being made", "/system/jobs/report.weekly/run")}>Make weekly now</Button>
        </>}
      />
      <Tabs value={kind} onValueChange={setKind}><TabsList>{Object.entries(KINDS).map(([k, v]) => <TabsTrigger key={k} value={k} className="flex-none">{v}</TabsTrigger>)}</TabsList></Tabs>
      <LoadError error={error} />
      {isLoading && !data && <Loading rows={6} />}
      {data && (to ? <p className="text-[13px] text-muted-foreground">Emails go to: <b>{to}</b>. <Link href="/settings" className="text-primary hover:underline">Change</Link></p>
        : <Notice tone="warn">Email is not set up yet. <Link href="/settings" className="underline">Settings → Notifications</Link>: fill in To and SMTP, then you can send reports from here.</Notice>)}
      {data && (
        <Card><CardContent className="p-0">
          {!rows.length && <Empty title="No PDFs yet">Press “Make daily now” above, or wait for the data this evening.</Empty>}
          {rows.map((r) => {
            const path = `/reports/${r.kind}/${r.day}`, file = `/api${path}.pdf`;
            return (
              <div key={path} className="flex flex-wrap items-center gap-x-4 gap-y-2.5 border-b border-separator px-5 py-3.5 last:border-0">
                <FileText className="size-5 shrink-0 text-loss" />
                <div className="min-w-0 flex-1 basis-52 text-[13.5px]">
                  <a href={file} target="_blank" rel="noopener" className="font-medium hover:text-primary">{r.title}</a> <Badge variant={r.kind === "daily" ? "primary" : "default"}>{KINDS[r.kind]}</Badge>
                  <p className="text-xs text-muted-foreground">Made {dateTime(r.made_at)}{r.mailed_at ? ` · emailed ${dateTime(r.mailed_at)}, ${r.mailed_to}` : ""}</p>
                </div>
                <div className="flex gap-2">
                  <Button asChild size="sm" variant="outline"><a href={file} target="_blank" rel="noopener">View</a></Button>
                  <Button asChild size="sm" variant="outline"><a href={file} download aria-label={`Download ${r.title}`}><Download /></a></Button>
                  <Button size="sm" disabled={busy || !to} onClick={async () => { setSending(path); await act(`Email sent: ${to}`, `${path}/email`); setSending(""); }}>{sending === path ? <Loader2 className="animate-spin" /> : <Mail />} Send email</Button>
                </div>
              </div>
            );
          })}
        </CardContent></Card>
      )}
    </>
  );
}
