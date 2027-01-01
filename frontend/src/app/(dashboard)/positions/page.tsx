"use client";

import Link from "next/link";

import { BrokerNotice, useBroker } from "@/components/broker/connect";
import { PositionRows } from "@/components/broker/positions";
import { Change } from "@/components/shared/change";
import { Money } from "@/components/shared/money";
import { PageHeader } from "@/components/shared/page";
import { Stat } from "@/components/shared/stat";
import { Empty, LoadError, Loading } from "@/components/shared/states";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ago, num, pnlClass, price, rupees, signedRupees } from "@/lib/format";
import { cn } from "@/lib/utils";

const sum = (v: number[]) => v.reduce((a, x) => a + x, 0);

export default function PositionsPage() {
  const { data: b, error, isLoading } = useBroker();
  const open = b?.positions.filter((p) => p.side !== "closed") ?? [], closed = b?.positions.filter((p) => p.side === "closed") ?? [];
  const today = sum((b?.positions ?? []).map((p) => p.pnl)), held = b?.holdings ?? [];
  const value = sum(held.map((h) => h.value)), gain = sum(held.map((h) => h.pnl));

  return (
    <>
      <PageHeader title="Positions" description={b?.at ? `What FYERS says you hold, as of ${ago(b.at)}.` : "What FYERS says you hold, open and closed today."} />
      <LoadError error={error} />
      <BrokerNotice b={b} />
      {isLoading && <Loading rows={6} />}
      {b && !b.at && (
        <Card><Empty title="Nothing from FYERS yet">Trades you entered by hand are on the <Link href="/portfolio" className="text-primary hover:underline">Portfolio</Link> page.</Empty></Card>
      )}
      {b && b.at !== null && (
        <>
          <div className={cn("grid grid-cols-2 gap-3", b.funds ? "lg:grid-cols-5" : "lg:grid-cols-4")}>
            {b.funds && <Stat label="Available in FYERS" value={rupees(b.funds.available)} hint={`${rupees(b.funds.used)} in use of ${rupees(b.funds.total)}`} />}
            <Stat label="Positions, profit and loss" value={signedRupees(today)} valueClass={pnlClass(today)} hint="before charges" />
            <Stat label="Booked today" value={signedRupees(sum(b.positions.map((p) => p.realised)))} hint={`${closed.length} closed`} />
            <Stat label="Still open" value={signedRupees(sum(open.map((p) => p.unrealised)))} hint={`${open.length} open`} />
            <Stat label="Shares held" value={rupees(value)} hint={<>{signedRupees(gain)} since bought</>} />
          </div>
          <Card>
            <CardHeader><CardTitle>Open positions</CardTitle></CardHeader>
            <CardContent className="p-0">{open.length ? <PositionRows rows={open} /> : <Empty title="No open position" />}</CardContent>
          </Card>
          {closed.length > 0 && (
            <Card>
              <CardHeader><CardTitle>Closed that day</CardTitle></CardHeader>
              <CardContent className="p-0"><PositionRows rows={closed} closed /></CardContent>
            </Card>
          )}
          <Card>
            <CardHeader><CardTitle>Shares in your demat account</CardTitle></CardHeader>
            <CardContent className="p-0">
              {!held.length ? <Empty title="No shares held" /> : (
                <Table>
                  <TableHeader><TableRow><TableHead>Share</TableHead>{["Quantity", "Cost", "Last", "Value", "P&L", "Return"].map((h) => <TableHead key={h} className="text-right">{h}</TableHead>)}</TableRow></TableHeader>
                  <TableBody>
                    {held.map((h) => (
                      <TableRow key={h.symbol}>
                        <TableCell className="font-medium">{h.exchange === "NSE" ? <Link href={`/stocks/${encodeURIComponent(h.name)}`} className="hover:underline">{h.name}</Link> : h.name}</TableCell>
                        <TableCell className="num text-right">{num(h.qty)}</TableCell>
                        <TableCell className="num text-right">{price(h.cost)}</TableCell>
                        <TableCell className="num text-right">{price(h.last)}</TableCell>
                        <TableCell className="num text-right">{rupees(h.value)}</TableCell>
                        <TableCell className="text-right"><Money value={h.pnl} /></TableCell>
                        <TableCell className="text-right"><Change value={h.invested ? (100 * h.pnl) / h.invested : null} /></TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </>
      )}
    </>
  );
}
