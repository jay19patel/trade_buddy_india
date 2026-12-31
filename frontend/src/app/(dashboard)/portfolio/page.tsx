"use client";

import { useState } from "react";
import Link from "next/link";
import { IndianRupee, Plus, SlidersHorizontal, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { CloseDialog, contractName, LevelsDialog, MoneyDialog, SplitDialog, TradeDialog } from "@/components/portfolio/dialogs";
import { Change } from "@/components/shared/change";
import { PageHeader } from "@/components/shared/page";
import { Stat } from "@/components/shared/stat";
import { Empty, LoadError, Loading, Notice } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { day, num, pct, pnlClass, price, rupees } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { Bucket, BucketName, OpenPosition, Portfolio } from "@/lib/types";
import { cn } from "@/lib/utils";

const WHEN = [["today", "Today"], ["week", "This week"], ["month", "This month"]] as const;

// Where to look for each kind of holding.
const FIND: Record<BucketName, string> = { etf: "/etfs", long_term: "/stocks", short_term: "/stocks", swing: "/stocks", intraday: "/stocks", options: "/options" };

const ROUTINE = [
  { when: "Every evening, after 7", what: "Swing and options: did a stop, a target or an expiry come up? Enter the day's intraday trades.", time: "5 min" },
  { when: "Before an intraday day", what: "Pick two or three names from the intraday screen and write down entry, stop and size. All closed by 3:15.", time: "10 min" },
  { when: "Every weekend", what: "New swing and short-term ideas from the screens; drop the weak ones; raise stops behind the winners.", time: "30 min" },
  { when: "Every month", what: "Buy the month's ETFs. Compare each bucket with its share.", time: "20 min" },
  { when: "Every quarter", what: "Long-term companies: read the results, and ask whether you would still buy.", time: "1–2 h" },
];

type Open = { what: "money" | "split" } | { what: "trade"; bucket: BucketName } | { what: "close" | "levels"; position: OpenPosition } | null;

function Money({ value }: { value: number | null }) {
  return <span className={cn("num font-medium", pnlClass(value))}>{value !== null && value > 0 ? "+" : ""}{rupees(value)}</span>;
}

function BucketCard({ b, onAdd }: { b: Bucket; onAdd: () => void }) {
  const over = b.value > b.budget + 0.5;
  return (
    <Card className="flex flex-col gap-3 p-5">
      <div className="flex items-baseline justify-between gap-2">
        <div className="text-[15px] font-semibold">{b.label}</div>
        <div className="num text-[12.5px] text-muted-foreground">{pct(b.actual)} of {num(b.target)}%</div>
      </div>
      <div>
        <div className="num text-[24px] font-bold leading-tight tracking-[-0.02em]">{rupees(b.room)}</div>
        <div className="text-[12px] text-muted-foreground">available now</div>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-secondary" role="img" aria-label={`${rupees(b.value)} of ${rupees(b.budget)} used`}>
        <div className={cn("h-full rounded-full", over ? "bg-warn" : "bg-primary")} style={{ width: `${b.budget ? Math.min(100, (100 * b.value) / b.budget) : b.value ? 100 : 0}%` }} />
      </div>
      <div className="grid grid-cols-3 gap-2 text-[12px] text-muted-foreground">
        <div><div className="num text-[13.5px] font-medium text-foreground">{rupees(b.deposited)}</div>added</div>
        <div><div className="num text-[13.5px] font-medium text-foreground">{rupees(b.value)}</div>in {b.positions} trade{b.positions === 1 ? "" : "s"}</div>
        <div><div className="text-[13.5px]"><Money value={b.pnl} /></div>profit</div>
      </div>
      <div className="text-[12px] leading-snug text-muted-foreground">
        Look: {b.review}.{b.trade_risk !== null && ` Risk at most ${rupees(b.trade_risk)} a trade.`}
      </div>
      <div className="mt-auto flex gap-2">
        <Button size="xs" variant="outline" onClick={onAdd}><Plus /> Add</Button>
        <Button size="xs" variant="ghost" asChild><Link href={FIND[b.name]}>Find</Link></Button>
      </div>
    </Card>
  );
}

/** Every deposit and what each bucket got of it. */
function Deposits({ data, onSaved }: { data: Portfolio; onSaved: (p: Portfolio) => void }) {
  const remove = async (d: Portfolio["deposits"][number]) => {
    if (!window.confirm(`Delete the entry of ${rupees(d.amount)} on ${day(d.day)}?`)) return;
    try {
      onSaved(await api<Portfolio>(`/holdings/deposits/${d.id}`, "DELETE"));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    }
  };
  const cash = (amount: number, parts: number[]) => amount - parts.reduce((a, v) => a + v, 0);
  return (
    <Card>
      <CardHeader><CardTitle>Money added</CardTitle><span className="text-xs text-muted-foreground">and where each amount went</span></CardHeader>
      <CardContent className="p-0">
        <Table>
          <TableHeader><TableRow><TableHead>Date</TableHead>{["Amount", ...data.buckets.map((b) => b.label), "Cash"].map((h) => <TableHead key={h} className="text-right">{h}</TableHead>)}<TableHead /></TableRow></TableHeader>
          <TableBody>
            {data.deposits.map((d) => {
              const parts = data.buckets.map((b) => d.split[b.name] ?? 0);
              return (
                <TableRow key={d.id}>
                  <TableCell>{day(d.day)}{d.amount < 0 && <Badge variant="warn" className="ml-1.5">taken out</Badge>}</TableCell>
                  <TableCell className="num text-right font-medium">{rupees(d.amount)}</TableCell>
                  {parts.map((v, i) => <TableCell key={data.buckets[i].name} className="num text-right text-muted-foreground">{rupees(v)}</TableCell>)}
                  <TableCell className="num text-right text-muted-foreground">{rupees(cash(d.amount, parts))}</TableCell>
                  <TableCell className="text-right"><Button size="icon-sm" variant="ghost" aria-label={`Delete the entry of ${rupees(d.amount)}`} onClick={() => remove(d)}><Trash2 /></Button></TableCell>
                </TableRow>
              );
            })}
            <TableRow className="font-semibold">
              <TableCell>Total</TableCell>
              <TableCell className="num text-right">{rupees(data.deposited)}</TableCell>
              {data.buckets.map((b) => <TableCell key={b.name} className="num text-right">{rupees(b.deposited)}</TableCell>)}
              <TableCell className="num text-right">{rupees(cash(data.deposited, data.buckets.map((b) => b.deposited)))}</TableCell>
              <TableCell />
            </TableRow>
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}

function Body({ data, open, onSaved }: { data: Portfolio; open: (o: Open) => void; onSaved: (p: Portfolio) => void }) {
  const label = Object.fromEntries(data.buckets.map((b) => [b.name, b.label]));
  const result = data.realised + data.unrealised;
  return (
    <>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="All your money" value={rupees(data.total)} hint={`${rupees(data.deposited)} added${data.unpriced ? `; ${data.unpriced} not priced until tonight` : ""}`} />
        <Stat label="Available balance" value={rupees(data.cash)} hint={`${pct((100 * data.cash) / data.total)}; keep at least ${num(data.cash_target)}%`} valueClass={data.cash < 0 ? "text-loss" : undefined} />
        <Stat label="In the market" value={rupees(data.invested)} hint={`${data.positions.length} position${data.positions.length === 1 ? "" : "s"}, at cost`} />
        <Stat label="Profit and loss" value={rupees(result)} hint={`${rupees(data.realised)} booked, ${rupees(data.unrealised)} open; before tax`} valueClass={pnlClass(result)} />
      </div>
      {data.cash < 0 && <Notice tone="loss">You hold more than the money you entered. Add the missing money, or check the trades.</Notice>}

      <Card>
        <CardHeader><CardTitle>What to do</CardTitle><span className="text-xs text-muted-foreground">from the close of {day(data.day)}</span></CardHeader>
        <CardContent className="space-y-4">
          {!data.todo.length && <p className="text-[13.5px] text-muted-foreground">Nothing today. Leaving it alone is the right move.</p>}
          {WHEN.map(([when, title]) => {
            const items = data.todo.filter((t) => t.when === when);
            return items.length > 0 && (
              <div key={when} className="space-y-2">
                <div className="text-[13px] font-semibold">{title}</div>
                {items.map((t) => <Notice key={t.text} tone={t.tone}>{t.text}</Notice>)}
              </div>
            );
          })}
        </CardContent>
      </Card>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {data.buckets.map((b) => <BucketCard key={b.name} b={b} onAdd={() => open({ what: "trade", bucket: b.name })} />)}
      </div>

      <Deposits data={data} onSaved={onSaved} />

      <Card>
        <CardHeader><CardTitle>Holdings</CardTitle></CardHeader>
        <CardContent className="p-0">
          {!data.positions.length ? <Empty title="No trades yet">Add what you already hold, or your first trade.</Empty> : (
            <Table>
              <TableHeader><TableRow><TableHead>Holding</TableHead>{["Quantity", "Entry", "Last", "1D", "P&L", "Return", "Stop", "Target", "Money used"].map((h) => <TableHead key={h} className="text-right">{h}</TableHead>)}<TableHead /></TableRow></TableHeader>
              <TableBody>
                {data.positions.map((p) => (
                  <TableRow key={p.id}>
                    <TableCell>
                      <div className="flex items-center gap-1.5 font-medium">
                        {p.kind === "share" ? <Link href={`/stocks/${encodeURIComponent(p.symbol)}`} className="hover:underline">{p.symbol}</Link> : contractName(p)}
                        {p.side === "sell" && <Badge variant="warn">sold</Badge>}
                      </div>
                      <div className="text-[12px] text-muted-foreground">{label[p.bucket]} · {day(p.day)}</div>
                    </TableCell>
                    <TableCell className="num text-right">{num(p.qty)}</TableCell>
                    <TableCell className="num text-right">{price(p.price)}</TableCell>
                    <TableCell className="num text-right">{price(p.last)}</TableCell>
                    <TableCell className="text-right"><Change value={p.change_1d} /></TableCell>
                    <TableCell className="text-right"><Money value={p.pnl} /></TableCell>
                    <TableCell className="text-right"><Change value={p.pnl_pct} /></TableCell>
                    <TableCell className="num text-right">{price(p.stop)}</TableCell>
                    <TableCell className="num text-right">{price(p.target)}</TableCell>
                    <TableCell className="num text-right">{rupees(p.used)}</TableCell>
                    <TableCell className="text-right">
                      <div className="flex justify-end gap-1.5">
                        <Button size="xs" variant="outline" onClick={() => open({ what: "levels", position: p })}>Stop</Button>
                        <Button size="xs" variant="outline" onClick={() => open({ what: "close", position: p })}>Close</Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {data.closed.length > 0 && (
        <Card>
          <CardHeader><CardTitle>Closed</CardTitle><span className="text-xs text-muted-foreground">the latest 50, after charges</span></CardHeader>
          <CardContent className="p-0">
            <Table>
              <TableHeader><TableRow><TableHead>Holding</TableHead>{["Quantity", "Entry", "Exit", "P&L", "Return", "Closed"].map((h) => <TableHead key={h} className="text-right">{h}</TableHead>)}</TableRow></TableHeader>
              <TableBody>
                {data.closed.map((p) => (
                  <TableRow key={p.id}>
                    <TableCell><div className="font-medium">{contractName(p)}</div><div className="text-[12px] text-muted-foreground">{label[p.bucket]}</div></TableCell>
                    <TableCell className="num text-right">{num(p.qty)}</TableCell>
                    <TableCell className="num text-right">{price(p.price)}</TableCell>
                    <TableCell className="num text-right">{price(p.exit_price)}</TableCell>
                    <TableCell className="text-right"><Money value={p.pnl} /></TableCell>
                    <TableCell className="text-right"><Change value={p.pnl_pct} /></TableCell>
                    <TableCell className="num text-right text-muted-foreground">{day(p.exit_day)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </>
  );
}

export default function PortfolioPage() {
  const { data, error, isLoading, mutate } = useApi<Portfolio>("/holdings");
  const [open, setOpen] = useState<Open>(null);
  const close = () => setOpen(null);
  const saved = (p: Portfolio) => void mutate(p, { revalidate: false });

  return (
    <>
      <PageHeader title="Portfolio" description="Your balance, how it is split between ETFs, stocks, intraday and options, and what needs doing."
        actions={data && data.deposits.length > 0 && (
          <>
            <Button variant="outline" onClick={() => setOpen({ what: "split" })}><SlidersHorizontal /> Split</Button>
            <Button variant="outline" onClick={() => setOpen({ what: "money" })}><IndianRupee /> Add money</Button>
            <Button onClick={() => setOpen({ what: "trade", bucket: "etf" })}><Plus /> Add a trade</Button>
          </>
        )} />
      <LoadError error={error} />
      {isLoading && <Loading rows={6} />}
      {data && (data.deposits.length > 0 ? <Body data={data} open={setOpen} onSaved={saved} /> : (
        <Card>
          <Empty title="Add your first money">
            Each amount you add is split between ETFs, long term, short term, swing, intraday and options by itself. You can add more any time and change the split.
            <div className="mt-4"><Button onClick={() => setOpen({ what: "money" })}>Add money</Button></div>
          </Empty>
        </Card>
      ))}
      <Card>
        <CardHeader><CardTitle>The routine</CardTitle><span className="text-xs text-muted-foreground">most of the work is weekly</span></CardHeader>
        <CardContent className="py-2">
          {ROUTINE.map((r) => (
            <div key={r.when} className="grid gap-x-4 gap-y-0.5 border-b border-separator py-2.5 text-[13.5px] last:border-0 sm:grid-cols-[180px_1fr_auto]">
              <span className="font-medium">{r.when}</span>
              <span className="text-muted-foreground">{r.what}</span>
              <span className="num text-muted-foreground">{r.time}</span>
            </div>
          ))}
        </CardContent>
      </Card>
      <p className="text-xs text-muted-foreground">You enter the trades: no broker is connected. Prices are NSE&apos;s last close, not live. The split and the limits are rules of thumb, not advice, and the screens are not backtested.</p>
      {data && open?.what === "money" && <MoneyDialog data={data} onClose={close} onSaved={saved} />}
      {data && open?.what === "split" && <SplitDialog data={data} onClose={close} onSaved={saved} />}
      {data && open?.what === "trade" && <TradeDialog data={data} start={open.bucket} onClose={close} onSaved={saved} />}
      {open?.what === "close" && <CloseDialog position={open.position} onClose={close} onSaved={saved} />}
      {open?.what === "levels" && <LevelsDialog position={open.position} onClose={close} onSaved={saved} />}
    </>
  );
}
