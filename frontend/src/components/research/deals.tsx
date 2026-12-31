import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { compact, crore, day, price } from "@/lib/format";
import type { Deal } from "@/lib/types";

export function Deals({ rows, showSymbol }: { rows: Deal[]; showSymbol?: boolean }) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>{showSymbol ? "Stock" : "Date"}</TableHead>
          <TableHead>Side</TableHead>
          <TableHead>Who</TableHead>
          <TableHead className="text-right">Value</TableHead>
          <TableHead className="text-right">Quantity</TableHead>
          <TableHead className="text-right">Price</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((d) => (
          <TableRow key={`${d.day}-${d.kind}-${d.idx}`}>
            <TableCell className="font-medium">
              {showSymbol ? <Link href={`/stocks/${encodeURIComponent(d.symbol)}`} className="hover:text-primary">{d.symbol}</Link> : day(d.day)}
            </TableCell>
            <TableCell>
              <Badge variant={d.side === "buy" ? "profit" : "loss"}>{d.side}</Badge> <span className="text-xs text-muted-foreground">{d.kind}</span>
            </TableCell>
            <TableCell className="max-w-[260px] truncate" title={d.client}>{d.client}</TableCell>
            <TableCell className="num text-right">{crore((d.qty * d.price) / 1e7)}</TableCell>
            <TableCell className="num text-right">{compact(d.qty)}</TableCell>
            <TableCell className="num text-right">{price(d.price)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
