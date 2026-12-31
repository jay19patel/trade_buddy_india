import Link from "next/link";

import { Money } from "@/components/shared/money";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { num, price } from "@/lib/format";
import type { BrokerPosition } from "@/lib/types";

const PRODUCT: Record<string, string> = { CNC: "Delivery", INTRADAY: "Intraday", MARGIN: "Carry", MTF: "MTF" };

/** Today's positions. Closed ones have no quantity left, so they show what they were bought and sold at. */
export function PositionRows({ rows, closed = false }: { rows: BrokerPosition[]; closed?: boolean }) {
  const heads = closed ? ["Bought at", "Sold at", "P&L"] : ["Quantity", "Entry", "Last", "Booked", "Open", "P&L"];
  return (
    <Table>
      <TableHeader><TableRow><TableHead>Position</TableHead>{heads.map((h) => <TableHead key={h} className="text-right">{h}</TableHead>)}</TableRow></TableHeader>
      <TableBody>
        {rows.map((p) => (
          <TableRow key={`${p.symbol}-${p.product}`}>
            <TableCell>
              <div className="flex items-center gap-1.5 font-medium">
                {p.stock && p.exchange === "NSE" ? <Link href={`/stocks/${encodeURIComponent(p.stock)}`} className="hover:underline">{p.name}</Link> : p.name}
                {p.side === "short" && <Badge variant="warn">sold</Badge>}
              </div>
              <div className="text-[12px] text-muted-foreground">{PRODUCT[p.product] ?? p.product} · {p.exchange}</div>
            </TableCell>
            {closed ? (
              <>
                <TableCell className="num text-right">{price(p.bought)}</TableCell>
                <TableCell className="num text-right">{price(p.sold)}</TableCell>
              </>
            ) : (
              <>
                <TableCell className="num text-right">{num(p.qty)}</TableCell>
                <TableCell className="num text-right">{price(p.entry)}</TableCell>
                <TableCell className="num text-right">{price(p.last)}</TableCell>
                <TableCell className="text-right"><Money value={p.realised} /></TableCell>
                <TableCell className="text-right"><Money value={p.unrealised} /></TableCell>
              </>
            )}
            <TableCell className="text-right"><Money value={p.pnl} /></TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
