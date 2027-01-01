"use client";

// The stocks the owner follows, and a price alert either way.

import { useState } from "react";
import Link from "next/link";
import { BellRing, Pencil, Plus, Trash2 } from "lucide-react";

import { Change } from "@/components/shared/change";
import { PageHeader } from "@/components/shared/page";
import { Empty, LoadError, Loading, Notice } from "@/components/shared/states";
import { useAct } from "@/components/trade/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ago, dateTime, num, price } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { StockPage, Watched } from "@/lib/types";

const path = (symbol: string) => `/watch/${encodeURIComponent(symbol)}`;

function Add() {
  const { act, busy } = useAct();
  const [q, setQ] = useState("");
  const { data } = useApi<StockPage>(q.trim().length > 1 ? `/research/stocks?size=8&q=${encodeURIComponent(q.trim())}` : null);
  return (
    <form className="flex gap-2" onSubmit={async (e) => { e.preventDefault(); if (await act(`${q.trim().toUpperCase()} jod diya`, "/watch", { symbol: q })) setQ(""); }}>
      <Input value={q} onChange={(e) => setQ(e.target.value)} list="watch-symbols" autoComplete="off" placeholder="NSE symbol, jaise SBIN" aria-label="Stock ka NSE symbol" className="max-w-64" />
      <datalist id="watch-symbols">{data?.rows.map((r) => <option key={r.symbol} value={r.symbol}>{r.name}</option>)}</datalist>
      <Button type="submit" disabled={busy || !q.trim()}><Plus /> Jodo</Button>
    </form>
  );
}

function Alert({ w, close }: { w: Watched; close: () => void }) {
  const { act, busy } = useAct();
  const [f, setF] = useState({ above: String(w.above ?? ""), below: String(w.below ?? ""), note: w.note });
  const level = (v: string) => (v.trim() ? Number(v) : null);
  const box = (k: "above" | "below", label: string) => (
    <div className="space-y-1.5"><Label htmlFor={`w-${k}`}>{label}</Label><Input id={`w-${k}`} type="number" step="0.01" min="0.01" inputMode="decimal" className="num" value={f[k]} placeholder="koi alert nahi" onChange={(e) => setF({ ...f, [k]: e.target.value })} /></div>
  );
  return (
    <form className="space-y-4" onSubmit={async (e) => { e.preventDefault(); if (await act(`${w.symbol} save ho gaya`, path(w.symbol), { above: level(f.above), below: level(f.below), note: f.note }, "PATCH")) close(); }}>
      <div className="grid grid-cols-2 gap-3">{box("above", "Price itna ya upar jaye (₹)")}{box("below", "Price itna ya neeche aaye (₹)")}</div>
      <div className="space-y-1.5"><Label htmlFor="w-note">Note</Label><Input id="w-note" value={f.note} maxLength={300} placeholder="Kyun dekh rahe ho?" onChange={(e) => setF({ ...f, note: e.target.value })} /></div>
      <DialogFooter><Button type="submit" disabled={busy}>Save</Button></DialogFooter>
    </form>
  );
}

export default function WatchlistPage() {
  const { data, error, isLoading } = useApi<Watched[]>("/watch", { refreshInterval: 15_000 });
  const { act, busy } = useAct();
  const [editing, setEditing] = useState<Watched | null>(null);
  return (
    <>
      <PageHeader title="Watchlist" description="Jin stocks par nazar rakhni hai. Alert ek baar aata hai, phir hat jaata hai." />
      <Add />
      <Notice>Market ke time alert ke liye FYERS login aur trader chalu hona chahiye. Login na ho to shaam ko din ke high/low se check hota hai.</Notice>
      <LoadError error={error} />
      {isLoading && !data && <Loading rows={6} />}
      {data && (
        <Card className="overflow-hidden"><CardContent className="p-0">
          {!data.length ? <Empty title="Watchlist khaali hai">Upar symbol likh kar jodo, ya kisi stock ke page par “Watchlist me jodo” dabao.</Empty> : (
            <Table>
              <TableHeader><TableRow><TableHead>Stock</TableHead><TableHead className="text-right">Price</TableHead><TableHead className="text-right">1 din</TableHead><TableHead className="text-right">1 mahina</TableHead><TableHead className="text-right">RSI</TableHead><TableHead className="text-right">Strength</TableHead><TableHead>Alert</TableHead><TableHead /></TableRow></TableHeader>
              <TableBody>
                {data.map((w) => {
                  const live = w.last !== null && w.last_at !== null && new Date(w.last_at * 1000).toDateString() === new Date().toDateString();
                  return (
                    <TableRow key={w.symbol}>
                      <TableCell className="max-w-56"><Link href={`/stocks/${encodeURIComponent(w.symbol)}`} className="font-medium hover:text-primary">{w.symbol}</Link> {w.surveillance && <Badge variant="warn">{w.surveillance}</Badge>}<div className="truncate text-xs text-muted-foreground">{w.note || w.name}</div></TableCell>
                      <TableCell className="num text-right">{price(live ? w.last : w.close)}<div className="text-xs text-muted-foreground">{live ? ago(w.last_at) : "last close"}</div></TableCell>
                      <TableCell className="text-right"><Change value={w.change_1d} /></TableCell><TableCell className="text-right"><Change value={w.ret_1m} /></TableCell>
                      <TableCell className="num text-right">{num(w.rsi, 0)}</TableCell><TableCell className="num text-right">{num(w.rs, 0)}</TableCell>
                      <TableCell className="text-[13px]">
                        {w.above !== null && <div className="num text-profit">↑ ₹{price(w.above)}</div>}{w.below !== null && <div className="num text-loss">↓ ₹{price(w.below)}</div>}
                        {w.above === null && w.below === null && !w.hit && <span className="text-muted-foreground">—</span>}
                        {w.hit && <div className="flex items-center gap-1 text-xs text-muted-foreground" title={dateTime(w.hit_at)}><BellRing className="size-3" /> {w.hit.replace(`${w.symbol} `, "")}</div>}
                      </TableCell>
                      <TableCell><span className="flex justify-end gap-1">
                        <Button size="xs" variant="outline" onClick={() => setEditing(w)}><Pencil /> Alert</Button>
                        <Button size="xs" variant="ghost" aria-label={`${w.symbol} hatao`} disabled={busy} onClick={() => act(`${w.symbol} hata diya`, path(w.symbol), undefined, "DELETE")}><Trash2 /></Button>
                      </span></TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          )}
        </CardContent></Card>
      )}
      <Dialog open={!!editing} onOpenChange={(o) => !o && setEditing(null)}>
        <DialogContent>
          <DialogHeader><DialogTitle>{editing?.symbol}: price alert</DialogTitle><DialogDescription>Alert dashboard par aata hai, aur Telegram ya email par agar Settings me chalu ho.</DialogDescription></DialogHeader>
          {editing && <Alert key={editing.symbol} w={editing} close={() => setEditing(null)} />}
        </DialogContent>
      </Dialog>
    </>
  );
}
