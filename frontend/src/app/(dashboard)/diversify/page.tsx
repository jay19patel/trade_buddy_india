"use client";

import { useState, type FormEvent } from "react";
import { Loader2 } from "lucide-react";

import { Change } from "@/components/shared/change";
import { PageHeader } from "@/components/shared/page";
import { Stat } from "@/components/shared/stat";
import { LoadError, Notice } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { day, pct } from "@/lib/format";
import type { Diversification } from "@/lib/types";

const START = "NIFTYBEES, GOLDBEES, BANKBEES, HDFCBANK, TCS";

export default function DiversifyPage() {
  const [text, setText] = useState(START);
  const [data, setData] = useState<Diversification | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const symbols = [...new Set(text.toUpperCase().split(/[\s,]+/).filter(Boolean))];

  const run = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setData(await api<Diversification>("/research/portfolio", "POST", { symbols }));
    } catch (err) {
      setData(null);
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <PageHeader title="Diversify" description="Whether a set of stocks and ETFs really spreads your risk, or is one bet under several names." />
      <Card>
        <CardContent>
          <form onSubmit={run} className="flex flex-wrap items-end gap-3">
            <div className="min-w-64 flex-1 space-y-1.5">
              <Label htmlFor="symbols">Stocks and ETFs, 2 to 25</Label>
              <Input id="symbols" value={text} onChange={(e) => setText(e.target.value)} />
            </div>
            <Button type="submit" disabled={busy || symbols.length < 2 || symbols.length > 25}>{busy && <Loader2 className="animate-spin" />} Compare</Button>
          </form>
        </CardContent>
      </Card>
      <LoadError error={error} />
      {data && (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Average volatility on their own" value={pct(data.average_volatility)} hint="a year" />
            <Stat label="Volatility held equally" value={pct(data.equal.volatility)} hint={`returned ${pct(data.equal.return)}, worst fall ${pct(data.equal.max_dd)}`} />
            <Stat label="Volatility at equal risk" value={pct(data.risk_weighted.volatility)} hint={`returned ${pct(data.risk_weighted.return)}, worst fall ${pct(data.risk_weighted.max_dd)}`} />
            <Stat label="Compared over" value={`${data.sessions} sessions`} hint={`${day(data.from)} to ${day(data.to)}`} />
          </div>
          {data.too_similar.length > 0 && (
            <Notice tone="warn">
              Nearly the same bet: {data.too_similar.map((p) => `${p.a} and ${p.b} (${p.correlation.toFixed(2)})`).join(", ")}. Holding both spreads little risk.
            </Notice>
          )}
          <Card>
            <CardHeader>
              <CardTitle>How they move together</CardTitle>
              <span className="text-xs text-muted-foreground">1 is in step, 0 is unrelated, below 0 is opposite; darker is closer</span>
            </CardHeader>
            <CardContent className="p-0">
              <Table>
                <TableHeader><TableRow><TableHead />{data.holdings.map((h) => <TableHead key={h.symbol} className="text-center">{h.symbol}</TableHead>)}</TableRow></TableHeader>
                <TableBody>
                  {data.holdings.map((h, i) => (
                    <TableRow key={h.symbol}>
                      <TableCell className="font-medium">{h.symbol}</TableCell>
                      {data.correlation[i].map((v, j) => (
                        <TableCell key={j} className="num text-center" title={`${h.symbol} and ${data.holdings[j].symbol}: ${v.toFixed(2)}`}
                          style={i === j ? undefined : { backgroundColor: `rgb(139 144 240 / ${Math.max(0, v) * 0.5})` }}>
                          {i === j ? <span className="text-muted-foreground">—</span> : v.toFixed(2)}
                        </TableCell>
                      ))}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Each holding</CardTitle>
              <span className="text-xs text-muted-foreground">equal risk gives the calmer ones more money</span>
            </CardHeader>
            <CardContent className="p-0">
              <Table>
                <TableHeader><TableRow><TableHead>Holding</TableHead><TableHead>Group</TableHead>{["Return", "Volatility", "Equal weight", "Equal-risk weight"].map((x) => <TableHead key={x} className="text-right">{x}</TableHead>)}</TableRow></TableHeader>
                <TableBody>
                  {data.holdings.map((h) => (
                    <TableRow key={h.symbol}>
                      <TableCell className="font-medium">{h.symbol}</TableCell>
                      <TableCell className="text-muted-foreground">{h.group || "—"}</TableCell>
                      <TableCell className="text-right"><Change value={h.return} /></TableCell>
                      <TableCell className="num text-right">{pct(h.volatility)}</TableCell>
                      <TableCell className="num text-right">{pct(h.equal_weight)}</TableCell>
                      <TableCell className="num text-right font-medium">{pct(h.risk_weight)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
          <p className="text-xs text-muted-foreground">Past prices without dividends, brought back to the weights daily, before costs. Correlations rise in a crash: expect less protection then than this shows.</p>
        </>
      )}
    </>
  );
}
