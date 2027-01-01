"use client";

// Logging in to FYERS: once a day, on FYERS' own page. This app never sees the FYERS password; it gets a
// one-time code in the address the login ends on, and only the backend can turn that into access.

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useSWRConfig } from "swr";
import { Copy, ExternalLink, Loader2, Unplug } from "lucide-react";
import { toast } from "sonner";

import { FieldGrid, SecretField, Section, TextField, useForm } from "@/components/settings/fields";
import { Notice } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";
import { ago, dateTime } from "@/lib/format";
import { useApi } from "@/lib/live";
import type { Broker } from "@/lib/types";

const REFRESH_MS = 15_000;

/** The account, asked for again while the page is in view. The backend decides when FYERS itself is asked. */
export function useBroker() {
  return useApi<Broker>("/broker", { refreshInterval: REFRESH_MS });
}

function DemoNotice() {
  const { mutate } = useSWRConfig();
  const remove = async () => {
    try {
      await api("/broker/demo", "DELETE");
      await mutate((key) => typeof key === "string" && key.startsWith("/broker"));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    }
  };
  return (
    <Notice tone="warn" className="flex flex-wrap items-center justify-between gap-2">
      <span><b>Demo data.</b> These positions, orders and trades are made up. The first FYERS login removes them.</span>
      <span className="flex gap-2">
        <Button size="xs" variant="outline" onClick={remove}>Remove it</Button>
        <Button size="xs" asChild><Link href="/settings#fyers">Connect FYERS</Link></Button>
      </span>
    </Notice>
  );
}

/** What stands between the page and today's figures; nothing when FYERS is connected and answering. */
export function BrokerNotice({ b }: { b: Broker | undefined }) {
  if (b?.demo) return <DemoNotice />;
  if (!b || (b.connected && !b.error)) return null;
  if (b.error) return <Notice tone="warn">{b.error}{b.at ? `. Showing what it said ${ago(b.at)}.` : "."}</Notice>;
  return (
    <Notice tone={b.configured ? "warn" : "info"}>
      {b.configured ? `Today's FYERS login is not done${b.at ? `: these figures are from ${dateTime(b.at)}` : ""}. ` : "FYERS is not connected yet. "}
      <Link href="/settings#fyers" className="font-semibold underline underline-offset-2">{b.configured ? "Log in" : "Connect it"}</Link>
    </Notice>
  );
}

/** The address to register as the static IP in the FYERS app. */
function IpAddress() {
  const { data, error } = useApi<{ ip: string }>("/broker/ip", { revalidateOnFocus: false });
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(data!.ip);
      toast.success("IP address copied");
    } catch {
      toast.error("Could not copy", { description: "Select the address and copy it by hand." });
    }
  };
  return (
    <Section title="Your IP address" description="Put this in your FYERS app as the primary static IP. Only real orders need it; paper trading does not.">
      <div className="flex flex-wrap items-center gap-3">
        <code className="num select-all rounded-lg bg-secondary px-3 py-1.5 text-[15px] font-semibold">{data?.ip ?? (error ? "Not available" : "…")}</code>
        <Button size="sm" variant="outline" onClick={copy} disabled={!data}><Copy /> Copy</Button>
      </div>
      {error && <p className="text-[12px] text-loss">{error instanceof Error ? error.message : String(error)}</p>}
      <p className="text-[12px] text-muted-foreground">It belongs to the internet connection of the computer the backend runs on. Home internet often changes it, and FYERS then refuses orders: ask your provider for a static IP.</p>
    </Section>
  );
}

export function FyersTab() {
  const { stored } = useForm();
  const { data: b, mutate } = useBroker();
  const { mutate: refetch } = useSWRConfig();
  const [address, setAddress] = useState("");
  const [busy, setBusy] = useState(false);

  const finish = useCallback(async (from: string) => {
    setBusy(true);
    try {
      const now = await api<Broker>("/broker/connect", "POST", { address: from });
      setAddress("");
      await mutate(now, { revalidate: false });
      await refetch((key) => typeof key === "string" && key.startsWith("/broker/"));
      if (now.error) toast.warning("Connected, with a problem", { description: now.error });
      else toast.success("FYERS is connected", { description: "Past trades are being read in the background." });
    } catch (e) {
      toast.error("Not connected", { description: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  }, [mutate, refetch]);

  useEffect(() => {
    if (!window.location.search.includes("auth_code=")) return;
    const from = window.location.href;
    window.history.replaceState(null, "", "/settings#fyers"); // the code is used once, and not left in the address bar
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the login ends by arriving here
    void finish(from);
  }, [finish]);

  const start = async () => {
    const here = String(stored.fyers_redirect).startsWith(window.location.origin);
    // Opened before the wait: a browser blocks a window that a click did not open.
    const tab = here ? null : window.open("", "_blank");
    if (tab) tab.opener = null;
    try {
      const { url } = await api<{ url: string }>("/broker/login", "POST");
      (tab ?? window).location.href = url;
    } catch (e) {
      tab?.close();
      toast.error("Cannot start the login", { description: e instanceof Error ? e.message : String(e) });
    }
  };

  const disconnect = async () => {
    try {
      await mutate(await api<Broker>("/broker/connect", "DELETE"), { revalidate: false });
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <div className="space-y-6">
      <Section title="Your FYERS app" description={
        <>Create a <b>non-trading app</b> at <a className="text-primary hover:underline" href="https://myapi.fyers.in/dashboard" target="_blank" rel="noreferrer">myapi.fyers.in</a>. It can read your account and cannot place an order, and needs no static IP.</>
      }>
        <FieldGrid>
          <TextField name="fyers_app_id" label="App ID" placeholder="ABCD1234-100" />
          <SecretField name="fyers_secret" label="App Secret" />
          <TextField name="fyers_redirect" label="Redirect URL" hint={`Exactly as in the app. With ${window.location.origin}/settings there and here, the login finishes by itself.`} />
        </FieldGrid>
      </Section>
      <IpAddress />
      <Section title="Today's login" description="FYERS ends every login at 6:30 in the morning, so this is once a day.">
        <div className="flex flex-wrap items-center gap-3">
          {b && <Badge variant={b.connected ? "profit" : "default"}>{b.connected ? `connected until ${dateTime(b.until)}` : "not connected"}</Badge>}
          <Button size="sm" onClick={start} disabled={!b?.configured || busy}>{busy ? <Loader2 className="animate-spin" /> : <ExternalLink />} Log in to FYERS</Button>
          {b?.connected && <Button size="sm" variant="ghost" onClick={disconnect}><Unplug /> Disconnect</Button>}
        </div>
        {b && !b.configured && <p className="text-[12px] text-muted-foreground">Save the App ID and the App Secret first.</p>}
        {b?.configured && !b.connected && (
          <form className="max-w-3xl space-y-1.5" onSubmit={(e) => { e.preventDefault(); void finish(address); }}>
            <Label htmlFor="fyers-address">After the login, paste the whole address of the page it ended on</Label>
            <div className="flex gap-2">
              <Input id="fyers-address" autoComplete="off" value={address} placeholder="https://…?s=ok&code=200&auth_code=…&state=…" onChange={(e) => setAddress(e.target.value)} />
              <Button type="submit" variant="outline" disabled={!address.trim() || busy}>Connect</Button>
            </div>
          </form>
        )}
      </Section>
    </div>
  );
}
