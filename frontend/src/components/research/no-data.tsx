import Link from "next/link";

import { Empty } from "@/components/shared/states";
import { Card } from "@/components/ui/card";

/** Shown until the first download has run. */
export function NoData() {
  return (
    <Card>
      <Empty title="No market data yet">
        Start the first download from <Link href="/system" className="font-medium text-primary hover:underline">Data &amp; system</Link>: run “Download the last 400 days”.
      </Empty>
    </Card>
  );
}
