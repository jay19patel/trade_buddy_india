import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { num } from "@/lib/format";
import type { ExpectedRange, Insight, PastRecord } from "@/lib/types";

export const TONE = { bullish: "profit", bearish: "loss", mixed: "default" } as const;

export function Record({ r, rose = "Nifty was higher" }: { r: PastRecord | null; rose?: string }) {
  return (
    <span className="text-xs text-muted-foreground">
      {r ? `After ${r.cases} past days like this, ${rose} ${r.sessions} sessions later ${r.up_pct}% of the time; after any day, ${r.any_pct}%.` : "Not tested on the past."}
    </span>
  );
}

/** One table's reading, above the table. */
export function InsightNote({ insights, of }: { insights: Insight[]; of: Insight["key"] }) {
  const i = insights.find((x) => x.key === of);
  return i ? (
    <div className="flex items-start gap-3 border-b border-separator px-5 py-3 text-[13px]">
      <Badge variant={TONE[i.lean]}>{i.lean}</Badge>
      <div className="min-w-0">{i.reading} <Record r={i.record} /></div>
    </div>
  ) : null;
}

/** How far it may move, never which way. */
export function Range({ title, range, source, digits = 0 }: { title: string; range: ExpectedRange[]; source: string; digits?: number }) {
  return (
    <div>
      <div className="text-[13px] font-medium">{title}</div>
      <div className="mt-2 grid gap-3 sm:grid-cols-2">
        {range.map((r) => (
          <div key={r.sessions} className="rounded-xl bg-muted px-4 py-3">
            <div className="text-xs text-muted-foreground">{r.sessions === 1 ? "Next session" : `Next ${r.sessions} sessions`}</div>
            <div className="num text-[17px] font-bold">{num(r.low, digits)} – {num(r.high, digits)}</div>
            <div className="text-xs text-muted-foreground">±{num(r.points, digits)} points{r.held_pct !== null && `; held ${r.held_pct}% of the last ${r.cases} times`}</div>
          </div>
        ))}
      </div>
      <p className="mt-2 text-xs text-muted-foreground">From {source}. It says how far, never which way.</p>
    </div>
  );
}

/** Every reading side by side, to hold one's own view against, and the move the options market expects. */
export function DataSays({ insights, range }: { insights: Insight[]; range: ExpectedRange[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>What the data says</CardTitle>
        <span className="text-xs text-muted-foreground">the usual reading of each table, not a forecast</span>
      </CardHeader>
      <CardContent className="grid gap-6 xl:grid-cols-2">
        <div className="grid content-start gap-4 sm:grid-cols-3">
          {(["bullish", "bearish", "mixed"] as const).map((lean) => {
            const rows = insights.filter((i) => i.lean === lean);
            return (
              <div key={lean}>
                <Badge variant={TONE[lean]}>{lean} · {rows.length}</Badge>
                <ul className="mt-2 space-y-2 text-[13px]">
                  {rows.map((i) => <li key={i.key}><div className="font-medium">{i.title}</div>{(i.key === "breadth" || i.key === "trend") && <div className="text-xs text-muted-foreground">{i.reading}</div>}</li>)}
                </ul>
              </div>
            );
          })}
        </div>
        {range.length > 0 && <Range title="Nifty 50: expected range, either way" range={range} source="India VIX" />}
      </CardContent>
    </Card>
  );
}
