"use client";

// Everything that changes the portfolio: the plan, a new trade, its stop, closing it. Each dialog sends one
// request and hands the fresh portfolio it gets back to the page.

import { useState, type FormEvent, type ReactNode } from "react";
import { Loader2 } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { maxUnits } from "@/components/portfolio/size";
import { LoadError, Notice } from "@/components/shared/states";
import { api } from "@/lib/api";
import { day, num, price as money, rupees } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { BucketName, FnoRow, HoldingKind, OpenPosition, OptionChain, Portfolio } from "@/lib/types";

interface Props {
  data: Portfolio;
  onClose: () => void;
  onSaved: (p: Portfolio) => void;
}

/** Today in India, whatever the browser's timezone. */
const today = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());
const value = (s: string) => (s.trim() === "" ? null : Number(s));

export function contractName(p: Pick<OpenPosition, "kind" | "symbol" | "expiry" | "strike">): string {
  if (p.kind === "share") return p.symbol;
  return `${p.symbol} ${day(p.expiry, false)} ${p.kind === "future" ? "future" : `${num(p.strike)} ${p.kind}`}`;
}

function Shell({ title, description, submit, disabled, send, children, onClose, extra }: {
  title: string; description?: ReactNode; submit: string; disabled?: boolean; send: () => Promise<void>; children: ReactNode; onClose: () => void; extra?: ReactNode;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const run = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await send();
      onClose();
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        <form onSubmit={run} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>{title}</DialogTitle>
            <DialogDescription>{description}</DialogDescription>
          </DialogHeader>
          {children}
          <LoadError error={error} />
          <DialogFooter>
            {extra}
            <Button type="submit" disabled={busy || disabled}>{busy && <Loader2 className="animate-spin" />} {submit}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function Box({ id, label, value, onChange, hint, type = "number", ...rest }: {
  id: string; label: string; value: string; onChange: (v: string) => void; hint?: ReactNode; type?: string; required?: boolean; list?: string; max?: string; placeholder?: string;
}) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Input id={id} type={type} value={value} onChange={(e) => onChange(e.target.value)} autoComplete="off" {...(type === "number" && { step: "any", min: 0, inputMode: "decimal" as const })} {...rest} />
      {hint && <p className="text-[11.5px] leading-snug text-muted-foreground">{hint}</p>}
    </div>
  );
}

function Pick<T extends string>({ id, label, value, onChange, options }: { id: string; label: string; value: T | ""; onChange: (v: T) => void; options: [T, string][] }) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Select value={value} onValueChange={(v) => onChange(v as T)}>
        <SelectTrigger id={id} className="w-full"><SelectValue placeholder="Choose" /></SelectTrigger>
        <SelectContent>{options.map(([v, text]) => <SelectItem key={v} value={v}>{text}</SelectItem>)}</SelectContent>
      </Select>
    </div>
  );
}

/** Rupees per bucket for one amount, and what is left as cash. */
function Split({ data, amount, shares }: { data: Portfolio; amount: number; shares: (name: BucketName) => number }) {
  const rest = 100 - data.buckets.reduce((a, b) => a + shares(b.name), 0);
  return (
    <div className="grid grid-cols-2 gap-x-6 rounded-xl bg-secondary px-3.5 py-2 text-[13px] sm:grid-cols-3">
      {[...data.buckets.map((b) => [b.label, shares(b.name)] as const), ["Cash", rest] as const].map(([label, share]) => (
        <div key={label} className="flex justify-between gap-2 py-1"><span className="text-muted-foreground">{label}</span><span className="num font-medium">{rupees((amount * share) / 100)}</span></div>
      ))}
    </div>
  );
}

export function MoneyDialog({ data, onClose, onSaved }: Props) {
  const [way, setWay] = useState<"in" | "out">("in");
  const [amount, setAmount] = useState("");
  const [when, setWhen] = useState(today());
  return (
    <Shell title={way === "in" ? "Add money" : "Take money out"} description="It is split by your percentages by itself. Add as often as you like, any amount." submit={way === "in" ? "Add" : "Take out"} onClose={onClose}
      disabled={!(Number(amount) > 0)}
      send={async () => {
        onSaved(await api<Portfolio>("/holdings/deposits", "POST", { amount: (way === "in" ? 1 : -1) * Number(amount), day: when }));
        toast.success(`${rupees(Number(amount))} ${way === "in" ? "added" : "taken out"}`);
      }}>
      <div className="grid grid-cols-2 gap-3">
        <Pick id="way" label="What" value={way} onChange={setWay} options={[["in", "Add money"], ["out", "Take money out"]]} />
        <Box id="deposit-day" type="date" label="Date" value={when} onChange={setWhen} max={today()} required />
      </div>
      <Box id="amount" label="Amount (₹)" value={amount} onChange={setAmount} required hint={way === "out" ? `${rupees(Math.max(0, data.cash))} is free to take out` : undefined} />
      {Number(amount) > 0 && <Split data={data} amount={Number(amount)} shares={(n) => data.buckets.find((b) => b.name === n)!.target} />}
    </Shell>
  );
}

export function SplitDialog({ data, onClose, onSaved }: Props) {
  const [shares, setShares] = useState<Record<string, string>>(Object.fromEntries(data.buckets.map((b) => [b.name, String(b.target)])));
  const [past, setPast] = useState(false);
  const sum = Object.values(shares).reduce((a, v) => a + Number(v), 0);
  return (
    <Shell title="Change the split" description="How much of each deposit every kind of holding gets." submit="Save" onClose={onClose} disabled={sum > 100}
      send={async () => onSaved(await api<Portfolio>("/holdings", "PATCH", { past, shares: Object.fromEntries(Object.entries(shares).map(([k, v]) => [k, Number(v)])) }))}>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        {data.buckets.map((b) => <Box key={b.name} id={`share-${b.name}`} label={`${b.label} %`} value={shares[b.name]} onChange={(v) => setShares({ ...shares, [b.name]: v })} />)}
      </div>
      <Notice tone={sum > 100 ? "loss" : "info"}>{sum > 100 ? `These add up to ${num(sum)}%. Take ${num(sum - 100)}% off.` : `${num(100 - sum)}% stays in cash.`}</Notice>
      {data.deposits.length > 0 && (
        <div className="flex items-center justify-between gap-3">
          <Label htmlFor="past" className="leading-snug">Split the {rupees(data.deposited)} already added this way too</Label>
          <Switch id="past" checked={past} onCheckedChange={setPast} />
        </div>
      )}
    </Shell>
  );
}

const SHARE_BUCKET_KINDS: [HoldingKind, string][] = [["share", "Stock or ETF"]];
const FNO_KINDS: [HoldingKind, string][] = [["call", "Call option"], ["put", "Put option"], ["future", "Future"]];

export function TradeDialog({ data, onClose, onSaved, start }: Props & { start: BucketName }) {
  const [bucketName, setBucketName] = useState<BucketName>(start);
  const [kind, setKind] = useState<HoldingKind>(start === "options" ? "call" : "share");
  const [side, setSide] = useState<"buy" | "sell">("buy");
  const [f, setF] = useState({ symbol: "", expiry: "", strike: "", qty: "", price: "", day: today(), stop: "", target: "", margin: "", exit: "", charges: "" });
  const set = (k: keyof typeof f) => (v: string) => setF((old) => ({ ...old, [k]: v }));

  const bucket = data.buckets.find((b) => b.name === bucketName)!;
  const fno = kind !== "share";
  const kinds = bucketName === "options" ? FNO_KINDS : bucketName === "intraday" ? [...SHARE_BUCKET_KINDS, ...FNO_KINDS] : SHARE_BUCKET_KINDS;
  const symbol = f.symbol.trim().toUpperCase();
  const { data: listed } = useApi<{ rows: FnoRow[] }>(fno ? "/research/fno" : null);
  const known = fno && listed?.rows.some((r) => r.symbol === symbol);
  // Only a whole symbol is looked up, so typing does not ask for every prefix.
  const { data: chain } = useApi<OptionChain>(known ? `/research/fno/${encodeURIComponent(symbol)}${f.expiry && kind !== "future" ? `?expiry=${f.expiry}` : ""}` : null, { keepPreviousData: false });
  const lot = fno ? (chain?.lot ?? 0) : 1;
  const expiries = kind === "future" ? chain?.futures.map((x) => x.expiry) : chain?.expiries;
  const strikes = chain?.strikes.filter((x) => kind !== "future" && x[kind as "call" | "put"]) ?? [];
  const lastClose = kind === "future" ? chain?.futures.find((x) => x.expiry === f.expiry)?.close : kind === "share" ? undefined : strikes.find((x) => String(x.strike) === f.strike)?.[kind]?.close;

  const holdsMargin = kind === "future" || (fno && side === "sell");
  const entry = Number(f.price), units = Number(f.qty) * lot, stop = value(f.stop);
  const most = holdsMargin ? null : maxUnits({ price: entry, stop, risk: bucket.trade_risk, room: bucket.room, lot: lot || 1 });
  const wanted = holdsMargin ? Number(f.margin) : units * entry;
  const atRisk = stop !== null ? Math.abs(entry - stop) * units : fno && !holdsMargin ? wanted : null;
  const tooBig = wanted > bucket.room + 0.5 || (bucket.trade_risk !== null && atRisk !== null && atRisk > bucket.trade_risk * 1.05);

  const changeBucket = (b: BucketName) => {
    setBucketName(b);
    if (b === "options" && kind === "share") setKind("call");
    if (b !== "options" && b !== "intraday") {
      setKind("share");
      setSide("buy");
    }
  };

  return (
    <Shell title="Add a trade" description={`Room in ${bucket.label}: ${rupees(bucket.room)}${bucket.trade_risk !== null ? `. One trade may lose up to ${rupees(bucket.trade_risk)}` : ""}.`} submit="Add" onClose={onClose}
      disabled={!symbol || !(units > 0) || !(entry > 0) || (fno && (!f.expiry || (kind !== "future" && !f.strike))) || (holdsMargin && !(Number(f.margin) > 0))}
      send={async () => {
        onSaved(await api<Portfolio>("/holdings", "POST", {
          bucket: bucketName, kind, symbol, side, qty: units, price: entry, day: f.day, stop, target: value(f.target),
          expiry: fno ? f.expiry : null, strike: fno && kind !== "future" ? Number(f.strike) : null, margin: holdsMargin ? value(f.margin) : null,
          exit_price: bucketName === "intraday" ? value(f.exit) : null, charges: bucketName === "intraday" && f.exit ? Number(f.charges) : 0,
        }));
        toast.success(`${symbol} added`);
      }}>
      <div className="grid grid-cols-2 gap-3">
        <Pick id="bucket" label="For" value={bucketName} onChange={changeBucket} options={data.buckets.map((b) => [b.name, b.label])} />
        <Pick id="kind" label="What" value={kind} onChange={(k) => { setKind(k); setF((old) => ({ ...old, expiry: "", strike: "" })); }} options={kinds} />
        <Box id="symbol" type="text" label={fno ? "Index or stock" : "Symbol"} value={f.symbol} onChange={(v) => setF((old) => ({ ...old, symbol: v, expiry: "", strike: "" }))} required
          list={fno ? "fno-symbols" : undefined} placeholder={fno ? "NIFTY" : bucketName === "etf" ? "NIFTYBEES" : "TCS"} hint={fno && symbol && listed && !known ? "Not in futures and options" : undefined} />
        {(fno || bucketName === "intraday") && <Pick id="side" label="Side" value={side} onChange={setSide} options={[["buy", "Buy"], ["sell", "Sell first"]]} />}
        {fno && <Pick id="expiry" label="Expiry" value={f.expiry} onChange={(v) => setF((old) => ({ ...old, expiry: v, strike: "" }))} options={(expiries ?? []).map((e) => [e, day(e)])} />}
        {fno && kind !== "future" && <Pick id="strike" label="Strike" value={f.strike} onChange={set("strike")} options={(f.expiry ? strikes : []).map((s) => [String(s.strike), num(s.strike)])} />}
        <Box id="price" label={side === "sell" ? "Sold at" : "Bought at"} value={f.price} onChange={set("price")} required hint={lastClose !== undefined ? `Last close ${money(lastClose)}` : undefined} />
        <Box id="qty" label={fno ? "Lots" : "Shares"} value={f.qty} onChange={set("qty")} required hint={fno && lot ? `One lot is ${num(lot)}` : undefined} />
        <Box id="stop" label="Stop" value={f.stop} onChange={set("stop")} hint={bucket.trade_risk === null ? "Not needed here" : undefined} />
        <Box id="target" label="Target (optional)" value={f.target} onChange={set("target")} />
        {holdsMargin && <Box id="margin" label="Margin held (₹)" value={f.margin} onChange={set("margin")} required hint="Your broker shows it on the order" />}
        <Box id="day" type="date" label="Date" value={f.day} onChange={set("day")} max={today()} required />
        {bucketName === "intraday" && <Box id="exit" label="Closed at" value={f.exit} onChange={set("exit")} hint="Leave empty while it is open" />}
        {bucketName === "intraday" && f.exit && <Box id="charges" label="Charges (₹)" value={f.charges} onChange={set("charges")} />}
      </div>
      <datalist id="fno-symbols">{listed?.rows.map((r) => <option key={r.symbol} value={r.symbol} />)}</datalist>
      {entry > 0 && (!fno || lot > 0) && (
        <Notice tone={tooBig || most === 0 ? "warn" : "info"}>
          {most === 0 ? `Not even one ${fno ? "lot" : "share"} fits the ${bucket.label.toLowerCase()} limits at this price${stop === null && bucket.trade_risk !== null && !fno ? " without a stop" : ""}.`
            : most !== null ? `Your limits allow ${num(most / (lot || 1), 0)} ${fno ? "lot" : "share"}${most === (lot || 1) ? "" : "s"}.` : "A future or a sold option can lose more than its margin. Use a stop."}
          {units > 0 && ` This takes ${rupees(wanted)}${atRisk !== null ? ` and can lose ${rupees(atRisk)}` : ""}.`}
          {side === "sell" && kind === "call" && " A sold call has no limit to its loss without a stop."}
        </Notice>
      )}
    </Shell>
  );
}

export function CloseDialog({ position: p, onClose, onSaved }: Omit<Props, "data"> & { position: OpenPosition }) {
  const [at, setAt] = useState(p.last === null ? "" : String(p.last));
  const [qty, setQty] = useState(String(p.qty));
  const [when, setWhen] = useState(today());
  const [charges, setCharges] = useState("");
  const result = (p.side === "buy" ? 1 : -1) * (Number(at) - p.price) * Number(qty) - Number(charges);
  return (
    <Shell title={`Close ${contractName(p)}`} description={`${p.side === "buy" ? "Bought" : "Sold"} at ${money(p.price)} on ${day(p.day)}.`} submit="Close it" onClose={onClose} disabled={at === "" || !(Number(qty) > 0)}
      send={async () => {
        onSaved(await api<Portfolio>(`/holdings/${p.id}/close`, "POST", { price: Number(at), day: when, charges: Number(charges), qty: Number(qty) === p.qty ? null : Number(qty) }));
        toast.success(`${p.symbol} closed`);
      }}
      extra={
        <Button type="button" variant="destructive-outline" onClick={async () => {
          if (!window.confirm(`Delete ${contractName(p)} as if it was never entered? To record a sale, use “Close it”.`)) return;
          try {
            onSaved(await api<Portfolio>(`/holdings/${p.id}`, "DELETE"));
            onClose();
          } catch (e) {
            toast.error(e instanceof Error ? e.message : String(e));
          }
        }}>Entered by mistake</Button>
      }>
      <div className="grid grid-cols-2 gap-3">
        <Box id="at" label={p.side === "buy" ? "Sold at" : "Bought back at"} value={at} onChange={setAt} required />
        <Box id="close-qty" label="How many" value={qty} onChange={setQty} required hint={`${num(p.qty)} held`} />
        <Box id="when" type="date" label="Date" value={when} onChange={setWhen} max={today()} required />
        <Box id="close-charges" label="Charges (₹)" value={charges} onChange={setCharges} hint="From the contract note" />
      </div>
      <Notice>{result >= 0 ? "Profit" : "Loss"} of {rupees(Math.abs(result))}, before tax.</Notice>
    </Shell>
  );
}

export function LevelsDialog({ position: p, onClose, onSaved }: Omit<Props, "data"> & { position: OpenPosition }) {
  const [stop, setStop] = useState(p.stop === null ? "" : String(p.stop));
  const [target, setTarget] = useState(p.target === null ? "" : String(p.target));
  return (
    <Shell title={`Stop and target, ${contractName(p)}`} description={`Entry ${money(p.price)}, last close ${money(p.last)}. This is a note to yourself: place the order with your broker too.`} submit="Save" onClose={onClose}
      send={async () => onSaved(await api<Portfolio>(`/holdings/${p.id}`, "PATCH", { stop: value(stop), target: value(target) }))}>
      <div className="grid grid-cols-2 gap-3">
        <Box id="new-stop" label="Stop" value={stop} onChange={setStop} />
        <Box id="new-target" label="Target" value={target} onChange={setTarget} />
      </div>
    </Shell>
  );
}
