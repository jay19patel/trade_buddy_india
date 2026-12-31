"use client";

import { useState } from "react";

import { Change } from "@/components/shared/change";
import { Money } from "@/components/shared/money";
import { Pager } from "@/components/shared/pager";
import { Empty } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Card, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { dateTime, day, duration, num, price, rupees } from "@/lib/format";
import type { Trade } from "@/lib/types";

const SIZE = 25;

export function TradeRows({ rows }: { rows: Trade[] }) {
  return (
    <Table>
      <TableHeader><TableRow><TableHead>Trade</TableHead><TableHead>Closed</TableHead>{["Held", "Quantity", "In", "Out", "Charges", "P&L", "Return"].map((h) => <TableHead key={h} className="text-right">{h}</TableHead>)}</TableRow></TableHeader>
      <TableBody>
        {rows.map((t) => (
          <TableRow key={t.id}>
            <TableCell>
              <div className="flex items-center gap-1.5 font-medium">
                {t.name}
                {t.side === "short" && <Badge variant="warn">sold first</Badge>}
                {t.expired && <Badge>expired</Badge>}
              </div>
              <div className="text-[12px] text-muted-foreground">{t.strategy_label} · {t.market}</div>
            </TableCell>
            <TableCell className="num whitespace-nowrap text-muted-foreground">{t.hour === null ? day(t.day) : dateTime(t.at)}</TableCell>
            <TableCell className="num text-right text-muted-foreground">{t.held === null ? `from ${day(t.opened, false)}` : duration(t.held)}</TableCell>
            <TableCell className="num text-right">{num(t.qty)}</TableCell>
            <TableCell className="num text-right">{price(t.entry)}</TableCell>
            <TableCell className="num text-right">{price(t.exit)}</TableCell>
            <TableCell className="num text-right text-muted-foreground">{rupees(t.charges)}</TableCell>
            <TableCell className="text-right"><Money value={t.pnl} /></TableCell>
            <TableCell className="text-right"><Change value={t.ret} /></TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

/** The trades the filters above kept, newest first. */
export function TradesTable({ rows }: { rows: Trade[] }) {
  const [outcome, setOutcome] = useState("all");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const needle = q.trim().toLowerCase();
  const kept = rows.filter((t) => (outcome === "all" || (outcome === "win") === t.pnl > 0) && (!needle || `${t.name} ${t.strategy_label} ${t.market}`.toLowerCase().includes(needle)));
  const pages = Math.max(1, Math.ceil(kept.length / SIZE)), at = Math.min(page, pages);
  const shown = kept.slice((at - 1) * SIZE, at * SIZE);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Trades</CardTitle>
        <div className="flex flex-wrap items-center gap-2">
          <Tabs value={outcome} onValueChange={(v) => { setOutcome(v); setPage(1); }}>
            <TabsList><TabsTrigger value="all">All</TabsTrigger><TabsTrigger value="win">Wins</TabsTrigger><TabsTrigger value="loss">Losses</TabsTrigger></TabsList>
          </Tabs>
          <Input aria-label="Find a trade" placeholder="Find a trade" className="h-8 w-40" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
        </div>
      </CardHeader>
      {shown.length ? <><TradeRows rows={shown} /><Pager data={{ rows: shown, total: kept.length, page: at, pages, size: SIZE }} label="trades" onPage={setPage} /></> : <Empty title="No trade matches" />}
    </Card>
  );
}
