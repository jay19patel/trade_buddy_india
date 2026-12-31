import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { dateTime, num, price } from "@/lib/format";
import type { BrokerOrder } from "@/lib/types";

const TONE: Record<string, "profit" | "loss" | "warn" | "default"> = { filled: "profit", rejected: "loss", pending: "warn", transit: "warn" };

export function OrderRows({ rows }: { rows: BrokerOrder[] }) {
  return (
    <Table>
      <TableHeader><TableRow><TableHead>Time</TableHead><TableHead>Order</TableHead><TableHead className="text-right">Quantity</TableHead><TableHead className="text-right">Asked</TableHead><TableHead className="text-right">Got</TableHead><TableHead>Status</TableHead></TableRow></TableHeader>
      <TableBody>
        {rows.map((o) => (
          <TableRow key={o.id}>
            <TableCell className="num whitespace-nowrap text-muted-foreground">{dateTime(o.at)}</TableCell>
            <TableCell>
              <div className="font-medium"><span className="mr-1.5 capitalize text-muted-foreground">{o.side}</span>{o.name}</div>
              <div className="text-[12px] text-muted-foreground">{[o.type, o.product.toLowerCase(), o.exchange, o.tag].filter(Boolean).join(" · ")}</div>
            </TableCell>
            <TableCell className="num text-right">{o.filled === o.qty ? num(o.qty) : `${num(o.filled)} of ${num(o.qty)}`}</TableCell>
            <TableCell className="num text-right">
              {price(o.limit_price)}
              {o.stop_price !== null && <div className="text-[12px] text-muted-foreground">trigger {price(o.stop_price)}</div>}
            </TableCell>
            <TableCell className="num text-right">{price(o.price)}</TableCell>
            <TableCell>
              <Badge variant={TONE[o.status] ?? "default"}>{o.status}</Badge>
              {o.message && <div className="mt-1 min-w-56 max-w-72 whitespace-normal text-[12px] text-muted-foreground">{o.message}</div>}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
