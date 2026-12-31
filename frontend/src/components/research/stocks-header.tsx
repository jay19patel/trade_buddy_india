import Link from "next/link";

import { PageHeader } from "@/components/shared/page";
import { cn } from "@/lib/utils";

const VIEWS = [
  { href: "/stocks", label: "List" },
  { href: "/stocks/heatmap", label: "Heatmap" },
  { href: "/stocks/sectors", label: "Indices" },
];

/** The title of the Stocks page and its views, one page to the reader. */
export function StocksHeader({ view, description }: { view: string; description: string }) {
  return (
    <PageHeader
      title="Stocks"
      description={description}
      actions={
        <nav aria-label="Stock views" className="inline-flex h-9 items-center rounded-[10px] bg-secondary p-0.5">
          {VIEWS.map((v) => (
            <Link
              key={v.href}
              href={v.href}
              aria-current={v.href === view ? "page" : undefined}
              className={cn("inline-flex h-full items-center whitespace-nowrap rounded-[8px] px-3.5 text-[13px] font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring", v.href === view && "bg-card font-semibold ring-1 ring-border")}
            >
              {v.label}
            </Link>
          ))}
        </nav>
      }
    />
  );
}
