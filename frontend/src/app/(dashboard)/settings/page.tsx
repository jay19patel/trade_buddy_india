"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useSWRConfig } from "swr";
import { Loader2, RotateCcw, Save } from "lucide-react";
import { toast } from "sonner";

import { FyersTab } from "@/components/broker/connect";
import { AiTab } from "@/components/settings/ai";
import { CalendarTab } from "@/components/settings/calendar";
import { FormContext, type FormState } from "@/components/settings/fields";
import { NotifyTab, SecurityTab } from "@/components/settings/sections";
import { TradingTab } from "@/components/settings/trading";
import { PageHeader } from "@/components/shared/page";
import { LoadError, Loading } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api } from "@/lib/api";
import { useApi } from "@/lib/live";
import type { SettingsResponse } from "@/lib/types";

const SECRETS = ["email_smtp_pass", "fyers_secret", "ai_key", "ai_key_2", "ai_key_3"];

const TABS = [
  { value: "trading", label: "Trading" },
  { value: "ai", label: "AI" },
  { value: "notifications", label: "Notifications" },
  { value: "calendar", label: "Calendar" },
  { value: "fyers", label: "FYERS" },
  { value: "security", label: "Security" },
];

function editable(values: Record<string, unknown>): Record<string, unknown> {
  return Object.fromEntries(Object.entries(values).filter(([k]) => !SECRETS.includes(k)));
}

function same(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

export default function SettingsPage() {
  const { data, error, isLoading } = useApi<SettingsResponse>("/settings");
  const { mutate } = useSWRConfig();
  const [tab, setTab] = useState("notifications");
  const [draft, setDraft] = useState<Record<string, unknown> | null>(null);
  const [secrets, setSecrets] = useState<Record<string, string>>({});
  const [invalid, setInvalidSet] = useState<Set<string>>(new Set());
  const [generation, setGeneration] = useState(0);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const fromHash = () => {
      // FYERS sends the browser back here with its code after a login.
      const hash = window.location.search.includes("auth_code=") ? "fyers" : window.location.hash.slice(1);
      if (TABS.some((t) => t.value === hash)) setTab(hash);
    };
    fromHash();
    window.addEventListener("hashchange", fromHash);
    return () => window.removeEventListener("hashchange", fromHash);
  }, []);

  const stored = useMemo(() => (data ? editable(data.values) : null), [data]);
  const current = draft ?? stored;

  const reset = useCallback((response?: SettingsResponse) => {
    setDraft(response ? editable(response.values) : null);
    setSecrets({});
    setInvalidSet(new Set());
    setGeneration((g) => g + 1);
  }, []);

  const set = useCallback(
    (name: string, value: unknown) => setDraft((d) => ({ ...(d ?? stored ?? {}), [name]: value })),
    [stored],
  );
  const setSecret = useCallback((name: string, value: string) => setSecrets((s) => ({ ...s, [name]: value })), []);
  const setInvalid = useCallback((name: string, bad: boolean) => {
    setInvalidSet((prev) => {
      if (prev.has(name) === bad) return prev;
      const next = new Set(prev);
      if (bad) next.add(name);
      else next.delete(name);
      return next;
    });
  }, []);

  const changes = useMemo(() => {
    if (!current || !stored) return {};
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(current)) if (!same(v, stored[k])) out[k] = v;
    for (const [k, v] of Object.entries(secrets)) if (v.trim()) out[k] = v.trim();
    return out;
  }, [current, stored, secrets]);
  const dirty = Object.keys(changes).length > 0;

  const save = async () => {
    setSaving(true);
    try {
      const response = await api<SettingsResponse>("/settings", "PATCH", { changes });
      await mutate("/settings", response, { revalidate: false });
      reset(response);
      toast.success("Settings saved", { description: Object.keys(changes).join(", ") });
    } catch (e) {
      toast.error("Not saved", { description: e instanceof Error ? e.message : String(e) });
    } finally {
      setSaving(false);
    }
  };

  const form: FormState | null =
    current && stored && data ? { draft: current, stored: data.values, limits: data.limits, set, secrets, setSecret, setInvalid, generation } : null;

  return (
    <>
      <PageHeader title="Settings" description="Stored in the database and applied immediately, no restart." />
      <LoadError error={error} />
      {isLoading && !data && <Loading rows={8} />}
      {form && data && (
        <FormContext.Provider value={form}>
          <Tabs
            value={tab}
            onValueChange={(v) => {
              setTab(v);
              window.history.replaceState(null, "", `#${v}`);
            }}
          >
            <div className="overflow-x-auto">
              <TabsList>
                {TABS.map((t) => (
                  <TabsTrigger key={t.value} value={t.value}>
                    {t.label}
                  </TabsTrigger>
                ))}
              </TabsList>
            </div>
            <Card>
              <CardContent className="p-5">
                <TabsContent value="trading">
                  <TradingTab />
                </TabsContent>
                <TabsContent value="ai">
                  <AiTab />
                </TabsContent>
                <TabsContent value="notifications">
                  <NotifyTab />
                </TabsContent>
                <TabsContent value="calendar">
                  <CalendarTab />
                </TabsContent>
                <TabsContent value="fyers">
                  <FyersTab />
                </TabsContent>
                <TabsContent value="security" id="security">
                  <SecurityTab />
                </TabsContent>
              </CardContent>
            </Card>
          </Tabs>
        </FormContext.Provider>
      )}

      {dirty && (
        <div className="sticky bottom-[calc(5rem+env(safe-area-inset-bottom))] z-40 flex lg:bottom-4 flex-wrap items-center justify-between gap-3 material rounded-2xl border border-separator px-4 py-3">
          <div className="min-w-0 text-[13px]">
            <span className="font-medium">Unsaved changes: </span>
            <span className="text-muted-foreground">{Object.keys(changes).join(", ")}</span>
            {invalid.size > 0 && <span className="ml-2 text-loss">Fix {[...invalid].join(", ")} first.</span>}
          </div>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" onClick={() => reset()} disabled={saving}>
              <RotateCcw /> Discard
            </Button>
            <Button size="sm" onClick={save} disabled={saving || invalid.size > 0}>
              {saving ? <Loader2 className="animate-spin" /> : <Save />} Save changes
            </Button>
          </div>
        </div>
      )}

    </>
  );
}
