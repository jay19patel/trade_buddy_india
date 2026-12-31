"use client";

import { useState } from "react";

import { BrokerNotice, useBroker } from "@/components/broker/connect";
import { OrderRows } from "@/components/broker/orders";
import { PageHeader } from "@/components/shared/page";
import { Pager } from "@/components/shared/pager";
import { Empty, LoadError, Loading } from "@/components/shared/states";
import { Card } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { titleCase } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { BrokerOrderPage } from "@/lib/types";

const STATUSES = ["pending", "filled", "rejected", "cancelled", "expired"];

export default function OrdersPage() {
  const { data: b } = useBroker();
  const [status, setStatus] = useState("all");
  const [page, setPage] = useState(1);
  const { data, error, isLoading } = useApi<BrokerOrderPage>(`/broker/orders?status=${status === "all" ? "" : status}&page=${page}&size=25`, { refreshInterval: 15_000 });

  return (
    <>
      <PageHeader title="Orders" description="Every order in your FYERS account, wherever it was placed. Orders are placed and cancelled in FYERS, not here." actions={
        <Select value={status} onValueChange={(v) => { setStatus(v); setPage(1); }}>
          <SelectTrigger size="sm" className="w-36" aria-label="Status"><SelectValue /></SelectTrigger>
          <SelectContent><SelectItem value="all">All orders</SelectItem>{STATUSES.map((s) => <SelectItem key={s} value={s}>{titleCase(s)}</SelectItem>)}</SelectContent>
        </Select>
      } />
      <LoadError error={error} />
      <BrokerNotice b={b} />
      <Card>
        {isLoading && !data ? <Loading className="p-4" rows={6} /> : !data?.rows.length ? <Empty title={status === "all" ? "No orders yet" : `No ${status} order`} /> : (
          <><OrderRows rows={data.rows} /><Pager data={data} label="orders" onPage={setPage} /></>
        )}
      </Card>
    </>
  );
}
