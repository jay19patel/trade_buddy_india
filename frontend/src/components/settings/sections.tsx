"use client";

// One component per Settings tab. Fields are bound to the draft through `useForm`; actions that
// talk to the backend directly (connection tests, clearing keys, changing the PIN) live here too.

import { useState } from "react";
import { useSWRConfig } from "swr";
import { Loader2, Send } from "lucide-react";
import { toast } from "sonner";

import { FieldGrid, NumberField, SecretField, Section, SwitchField, TextField } from "@/components/settings/fields";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";

function message(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

// -- notifications ------------------------------------------------------------------------

export function NotifyTab() {
  const [sending, setSending] = useState(false);
  const send = async () => {
    setSending(true);
    try {
      const r = await api<{ results: Record<string, string>; note: string }>("/settings/notify/test", "POST");
      const entries = Object.entries(r.results);
      if (!entries.length) toast.warning("Nothing sent", { description: r.note || "Save an enabled channel first." });
      for (const [channel, result] of entries) {
        if (result === "ok") toast.success(`${channel}: sent`);
        else toast.error(`${channel}: failed`, { description: result });
      }
    } catch (e) {
      toast.error(message(e));
    } finally {
      setSending(false);
    }
  };
  return (
    <div className="space-y-6">
      <Section title="Email">
        <FieldGrid>
          <SwitchField name="notify_email" label="Send email" />
          <TextField name="email_to" label="To" placeholder="you@example.com, desk@example.com" />
          <TextField name="email_smtp_host" label="SMTP host" placeholder="smtp.gmail.com" />
          <NumberField name="email_smtp_port" label="SMTP port" integer hint="465 uses SSL, anything else STARTTLS." />
          <TextField name="email_smtp_user" label="SMTP user" />
          <SecretField name="email_smtp_pass" label="SMTP password" />
        </FieldGrid>
      </Section>
      <Section title="Telegram" description="Make a bot with @BotFather and send it a message once. Its token and your chat ID go in .env as TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID; restart the backend and the worker after.">
        <FieldGrid>
          <SwitchField name="notify_telegram" label="Send to Telegram" />
        </FieldGrid>
      </Section>
      <Section title="What is sent" description="One message each trading evening, once the data is in: the market, FII and DII flows, and the top of each screen. If NSE's files are still missing at 22:00, you are told that too.">
        <FieldGrid>
          <SwitchField name="daily_report" label="Daily report" />
        </FieldGrid>
        <Button variant="outline" size="sm" onClick={send} disabled={sending}>
          {sending ? <Loader2 className="animate-spin" /> : <Send />} Send test
        </Button>
        <p className="text-[11.5px] text-muted-foreground">The test uses the saved settings: save first.</p>
      </Section>
    </div>
  );
}

// -- security -----------------------------------------------------------------------------

export function SecurityTab() {
  const { mutate } = useSWRConfig();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const problem =
    next && !/^\d{6}$/.test(next) ? "the new PIN must be exactly 6 digits" : again && next !== again ? "the two new PINs differ" : "";

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api("/auth/pin", "POST", { current, new: next });
      toast.success("PIN changed");
      setCurrent("");
      setNext("");
      setAgain("");
      await mutate("/auth/session");
    } catch (err) {
      toast.error(message(err));
    } finally {
      setBusy(false);
    }
  };

  // A new PIN is 6 digits; the one being proved can be as long as the login accepts (12), e.g. a server's first PIN.
  const digits = (v: string, max = 6) => v.replace(/\D/g, "").slice(0, max);
  return (
    <Section title="Dashboard PIN" description="Stored as an Argon2 hash. Every page, API route and the live stream need it.">
      <form onSubmit={submit} className="grid max-w-3xl gap-4 sm:grid-cols-3">
        <div className="space-y-1.5">
          <Label htmlFor="pin-current">Current PIN</Label>
          <Input id="pin-current" type="password" inputMode="numeric" autoComplete="current-password" className="num" value={current} onChange={(e) => setCurrent(digits(e.target.value, 12))} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="pin-new">New PIN (6 digits)</Label>
          <Input id="pin-new" type="password" inputMode="numeric" autoComplete="new-password" className="num" value={next} onChange={(e) => setNext(digits(e.target.value))} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="pin-again">New PIN again</Label>
          <Input id="pin-again" type="password" inputMode="numeric" autoComplete="new-password" className="num" value={again} onChange={(e) => setAgain(digits(e.target.value))} />
        </div>
        <div className="flex items-center gap-3 sm:col-span-3">
          <Button type="submit" size="sm" disabled={busy || !current || !next || next !== again || !!problem}>
            {busy && <Loader2 className="animate-spin" />} Change PIN
          </Button>
          {problem && <span className="text-xs text-loss">{problem}</span>}
        </div>
      </form>
    </Section>
  );
}
