"use client";

// The trading calendar: NSE's holidays, what the owner changed, and the hours of an ordinary day. The
// hours are settings, saved with the page; a day is saved on its own.

import { useState } from "react";
import { Loader2, Pencil, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { FieldGrid, Section, TextField } from "@/components/settings/fields";
import { Empty, LoadError, Loading } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { day as date } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { Calendar, CalendarDay } from "@/lib/types";

const KINDS: Record<CalendarDay["kind"], string> = { closed: "Market closed", special: "Special session", full: "Full trading day" };
const BLANK = { day: "", name: "", kind: "closed" as CalendarDay["kind"], opens: "", closes: "" };

export function CalendarTab() {
  const { data, error, isLoading, mutate } = useApi<Calendar>("/calendar");
  const [form, setForm] = useState(BLANK);
  const [busy, setBusy] = useState(false);
  const put = (changes: Partial<typeof BLANK>) => setForm((f) => ({ ...f, ...changes }));

  const send = async (said: string, request: Promise<Calendar>) => {
    setBusy(true);
    try {
      await mutate(await request, { revalidate: false });
      setForm(BLANK);
      toast.success(said);
    } catch (e) {
      toast.error("Not saved", { description: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <Section title="An ordinary day" description="Indian time, 24-hour. Stocks traded in F&O stop earlier than the rest, for a closing auction.">
        <FieldGrid>
          <TextField name="market_opens" label="Market opens" placeholder="09:15" />
          <TextField name="fno_closes" label="F&O stocks: trading ends" placeholder="15:15" />
          <TextField name="auction_ends" label="F&O stocks: auction ends" placeholder="15:35" />
          <TextField name="market_closes" label="Other stocks: trading ends" placeholder="15:30" />
        </FieldGrid>
      </Section>
      <Section
        title="Holidays and special sessions"
        description={data ? `The next trading day is ${date(data.next_trading_day)}. NSE's list is read every day; what you change here stays.` : "NSE's list is read every day; what you change here stays."}
      >
        <form
          className="grid max-w-4xl items-end gap-3 sm:grid-cols-2 lg:grid-cols-3"
          onSubmit={(e) => {
            e.preventDefault();
            void send(`${date(form.day)} saved`, api<Calendar>("/calendar", "POST", { ...form, opens: form.opens || null, closes: form.closes || null }));
          }}
        >
          <div className="space-y-1.5">
            <Label htmlFor="cal-day">Day</Label>
            <Input id="cal-day" type="date" required value={form.day} onChange={(e) => put({ day: e.target.value })} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="cal-name">Name</Label>
            <Input id="cal-name" required maxLength={100} value={form.name} placeholder="Budget session" onChange={(e) => put({ name: e.target.value })} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="cal-kind">What happens</Label>
            <Select value={form.kind} onValueChange={(v) => put({ kind: v as CalendarDay["kind"] })}>
              <SelectTrigger id="cal-kind" className="w-full"><SelectValue /></SelectTrigger>
              <SelectContent>{Object.entries(KINDS).map(([k, label]) => <SelectItem key={k} value={k}>{label}</SelectItem>)}</SelectContent>
            </Select>
          </div>
          {form.kind === "special" && (
            <>
              <div className="space-y-1.5">
                <Label htmlFor="cal-opens">Opens</Label>
                <Input id="cal-opens" type="time" value={form.opens} onChange={(e) => put({ opens: e.target.value })} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="cal-closes">Closes</Label>
                <Input id="cal-closes" type="time" value={form.closes} onChange={(e) => put({ closes: e.target.value })} />
              </div>
            </>
          )}
          <div><Button type="submit" size="sm" disabled={busy || !form.day || !form.name.trim()}>{busy && <Loader2 className="animate-spin" />} Save day</Button></div>
        </form>
        <LoadError error={error} />
        {isLoading && !data && <Loading rows={4} />}
        {data && !data.days.length && <Empty title="No holidays ahead are stored">They come with the next download from NSE.</Empty>}
        {data && data.days.length > 0 && (
          <Table>
            <TableHeader><TableRow><TableHead>Day</TableHead><TableHead>Name</TableHead><TableHead>What happens</TableHead><TableHead>From</TableHead><TableHead /></TableRow></TableHeader>
            <TableBody>
              {data.days.map((d) => (
                <TableRow key={d.day}>
                  <TableCell className="num font-medium">{new Date(`${d.day}T00:00:00Z`).toLocaleDateString("en-GB", { weekday: "short", timeZone: "UTC" })}, {date(d.day)}</TableCell>
                  <TableCell>{d.name}</TableCell>
                  <TableCell>
                    <Badge variant={d.kind === "closed" ? "default" : d.kind === "full" ? "profit" : "warn"}>{KINDS[d.kind]}</Badge>
                    {d.kind === "special" && <span className="num ml-2 text-xs text-muted-foreground">{d.opens ? `${d.opens} to ${d.closes}` : "times not entered"}</span>}
                  </TableCell>
                  <TableCell className="text-muted-foreground">{d.by_hand ? "you" : "NSE"}</TableCell>
                  <TableCell className="text-right">
                    <Button size="xs" variant="ghost" aria-label={`Change ${d.name}`} onClick={() => setForm({ day: d.day, name: d.name, kind: d.kind, opens: d.opens ?? "", closes: d.closes ?? "" })}><Pencil /></Button>
                    {!d.nse && <Button size="xs" variant="ghost" aria-label={`Remove ${d.name}`} disabled={busy} onClick={() => void send(`${date(d.day)} removed`, api<Calendar>(`/calendar/${d.day}`, "DELETE"))}><Trash2 /></Button>}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Section>
    </div>
  );
}
