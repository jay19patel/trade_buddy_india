"use client";

import Link from "next/link";
import { useParams } from "next/navigation";

import { Candles } from "@/components/research/candles";
import { Deals } from "@/components/research/deals";
import { Range, TONE } from "@/components/research/insights";
import { Change } from "@/components/shared/change";
import { PageHeader } from "@/components/shared/page";
import { KV } from "@/components/shared/stat";
import { Empty, LoadError, Loading } from "@/components/shared/states";
import { WatchButton } from "@/components/trade/watch-button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { compact, crore, day, num, pct, price } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { Screen, SecurityDetail } from "@/lib/types";

export default function SecurityPage() {
  const symbol = decodeURIComponent(useParams<{ symbol: string }>().symbol);
  const { data, error, isLoading } = useApi<SecurityDetail>(`/research/securities/${encodeURIComponent(symbol)}`);
  const { data: screens } = useApi<Screen[]>("/research/screens");
  const m = data?.metric;
  const f = data?.fno;
  return (
    <>
      <PageHeader
        title={symbol}
        description={m ? [m.name, m.industry || m.underlying, `close of ${day(m.day)}`].filter(Boolean).join(" · ") : undefined}
        actions={m && (
          <>
            <span className="num text-[22px] font-bold">₹{price(m.close)}</span>
            <Change value={m.change_1d} className="text-[15px]" />
            {m.surveillance && <Badge variant="warn">{m.surveillance}</Badge>}
            <WatchButton symbol={symbol} />
          </>
        )}
      />
      <LoadError error={error} />
      {isLoading && !data && <Loading rows={8} />}
      {data && (
        <>
          <Card>
            <CardHeader>
              <CardTitle>Daily price</CardTitle>
              <span className="text-xs text-muted-foreground">adjusted for splits and bonuses, not for dividends</span>
            </CardHeader>
            <CardContent><Candles bars={data.bars} /></CardContent>
          </Card>
          {m && (
            <Card>
              <CardHeader>
                <CardTitle>What the data says</CardTitle>
                <span className="text-xs text-muted-foreground">the usual reading, not a forecast; not tested on the past</span>
              </CardHeader>
              <CardContent className="grid gap-6 xl:grid-cols-2">
                <ul className="space-y-3 text-[13px]">
                  {data.insights.map((i) => (
                    <li key={i.key} className="flex items-start gap-3"><Badge variant={TONE[i.lean]}>{i.lean}</Badge><div><span className="font-medium">{i.title}.</span> {i.reading}</div></li>
                  ))}
                  {data.sectors.map((s) => (
                    <li key={s.name} className="flex items-start gap-3">
                      <Badge variant={TONE[s.lean]}>{s.lean}</Badge>
                      <div><Link href={`/stocks/sectors/${encodeURIComponent(s.name)}`} className="font-medium text-primary hover:underline">{s.name}</Link>{s.phase && `: ${s.phase}`}. {s.reading}</div>
                    </li>
                  ))}
                  {data.strategies.length > 0 && (
                    <li className="text-muted-foreground">Picked by the rules of {data.strategies.map((n, i) => <span key={n}>{i > 0 && ", "}<Link href={`/stocks/sectors/${encodeURIComponent(n)}`} className="font-medium text-primary hover:underline">{n}</Link></span>)}.</li>
                  )}
                </ul>
                {data.expected_range.length > 0 && <Range title="Usual range, either way" range={data.expected_range} source="its own last 20 sessions" digits={2} />}
              </CardContent>
            </Card>
          )}
          {m && (
            <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-4">
              <Card><CardHeader><CardTitle>Returns</CardTitle></CardHeader><CardContent className="py-3">
                <KV label="1 week" value={<Change value={m.ret_1w} />} />
                <KV label="1 month" value={<Change value={m.ret_1m} />} />
                <KV label="3 months" value={<Change value={m.ret_3m} />} />
                <KV label="6 months" value={<Change value={m.ret_6m} />} />
                <KV label="1 year" value={<Change value={m.ret_1y} />} />
              </CardContent></Card>
              <Card><CardHeader><CardTitle>Trend</CardTitle></CardHeader><CardContent className="py-3">
                <KV label="From the 52-week high" value={<Change value={m.from_high} />} />
                <KV label="20 / 50-day average" value={`${price(m.sma20)} / ${price(m.sma50)}`} />
                <KV label="200-day average" value={price(m.sma200)} />
                <KV label="RSI (14)" value={num(m.rsi, 0)} />
                <KV label="Strength against other stocks" value={m.rs === null ? "—" : `${num(m.rs, 0)} of 100`} />
              </CardContent></Card>
              <Card><CardHeader><CardTitle>Risk and trading</CardTitle></CardHeader><CardContent className="py-3">
                <KV label="Volatility a year" value={pct(m.vol_1y)} />
                <KV label="Worst fall in a year" value={pct(m.max_dd)} />
                <KV label="Beta to the Nifty 50" value={num(m.beta)} />
                <KV label="Traded a day" value={crore(m.turnover_cr)} />
                <KV label="Delivered" value={pct(m.deliv_pct)} />
                {data.pre_open && <KV label={`Pre-open, ${day(data.pre_open.day, false)}`} value={<Change value={data.pre_open.change_pct} />} />}
                {data.short_sale && <KV label={`Sold short, ${day(data.short_sale.day, false)}`} value={`${compact(data.short_sale.qty)} shares`} />}
              </CardContent></Card>
              <Card><CardHeader><CardTitle>{f ? "Futures and options" : "Size and value"}</CardTitle></CardHeader><CardContent className="py-3">
                <KV label="Market cap" value={crore(m.mcap_cr)} />
                <KV label="P/E, times its sector’s" value={m.pe === null ? "—" : `${num(m.pe, 1)}${m.pe_rel ? ` · ${num(m.pe_rel)}×` : ""}`} />
                {f && <KV label="Futures open interest" value={compact(f.fut_oi)} />}
                {f && <KV label="Put/call ratio" value={num(f.pcr)} />}
                {f && <KV label="ATM implied volatility" value={pct(f.atm_iv)} />}
              </CardContent></Card>
            </div>
          )}
          <div className="grid gap-5 lg:grid-cols-2">
            <Card>
              <CardHeader><CardTitle>Screens it passes</CardTitle></CardHeader>
              <CardContent className="py-3">
                {(screens ?? []).map((s) => <KV key={s.name} label={s.label} value={m?.[s.name] == null ? <span className="text-muted-foreground">does not pass</span> : `score ${num(m[s.name], 0)}`} />)}
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>Corporate actions and meetings</CardTitle></CardHeader>
              <CardContent className="max-h-72 overflow-y-auto py-3">
                {!data.actions.length && !data.meetings.length && <Empty title="None in the last year" />}
                {data.meetings.map((x) => <KV key={x.day + x.purpose} label={`Board meets ${day(x.day)}`} value={x.purpose} />)}
                {data.actions.map((a) => <KV key={a.ex_date + a.subject} label={day(a.ex_date)} value={a.subject} />)}
              </CardContent>
            </Card>
          </div>
          {data.deals.length > 0 && (
            <Card>
              <CardHeader><CardTitle>Bulk and block deals</CardTitle></CardHeader>
              <CardContent className="p-0"><Deals rows={data.deals} /></CardContent>
            </Card>
          )}
        </>
      )}
    </>
  );
}
