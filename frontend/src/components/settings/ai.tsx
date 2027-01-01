"use client";

import { useState } from "react";
import { FlaskConical, Loader2, Search } from "lucide-react";
import { toast } from "sonner";

import { FieldGrid, NumberField, SecretField, Section, SwitchField, TextField, useForm } from "@/components/settings/fields";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

const CHOICES = [["", "Main model"], ["_2", "Fallback 1"], ["_3", "Fallback 2"]];

interface LocalModel { model: string; gb: number }

/** The models Ollama has on this machine; a click puts one in a box above. */
function LocalModels({ models }: { models: LocalModel[] }) {
  const { draft, set } = useForm();
  if (!models.length) return <p className="text-xs text-muted-foreground">Ollama is running but has no model that can answer. Get one first, with <code>ollama pull</code>.</p>;
  return (
    <ul className="divide-y rounded-lg border">
      {models.map(({ model, gb }) => (
        <li key={model} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
          <span className="min-w-0 text-[13px] break-all">{model.slice(model.indexOf("/") + 1)} <span className="num text-xs text-muted-foreground">{gb} GB</span></span>
          <span className="flex flex-wrap gap-1.5">
            {CHOICES.map(([n, label]) => {
              const on = draft[`ai_model${n}`] === model;
              return <Button key={n} size="sm" variant={on ? "default" : "outline"} aria-pressed={on} aria-label={`${label}: ${model}`} onClick={() => set(`ai_model${n}`, model)}>{label}</Button>;
            })}
          </span>
        </li>
      ))}
    </ul>
  );
}

export function AiTab() {
  const [local, setLocal] = useState<LocalModel[] | null>(null);
  const [finding, setFinding] = useState(false);
  const find = async () => {
    setFinding(true);
    try {
      setLocal((await api<{ models: LocalModel[] }>("/agents/local")).models);
    } catch (e) {
      setLocal(null);
      toast.error("No local LLM found", { description: e instanceof Error ? e.message : String(e) });
    } finally {
      setFinding(false);
    }
  };
  const [testing, setTesting] = useState(false);
  const test = async () => {
    setTesting(true);
    try {
      const { results } = await api<{ results: { model: string; error: string }[] }>("/agents/test", "POST");
      if (!results.length) toast.warning("No model is set", { description: "Save a model first." });
      for (const r of results) {
        if (r.error) toast.error(`${r.model}: failed`, { description: r.error, duration: 15_000 });
        else toast.success(`${r.model}: answered`);
      }
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    } finally {
      setTesting(false);
    }
  };
  return (
    <div className="space-y-6">
      <Section title="Agents">
        <FieldGrid>
          <SwitchField name="ai_enabled" label="AI agents" hint="They read the evening's ideas, the plan, open trades and the backtest, and say what they think." />
          <SwitchField name="ai_auto" label="Let them trade on paper" hint="They approve plans and manage the ones they approved, on paper only. These are never copied to FYERS, but they use the same paper position limits as your own." />
        </FieldGrid>
      </Section>
      <Section title="Models" description={<>Named as LiteLLM names them, provider/model: <code>anthropic/claude-opus-5-6</code>, <code>openai/…</code>, <code>gemini/…</code>, <code>ollama_chat/…</code>. When one fails, the next is asked. Change a model and its key together; a local model needs no key.</>}>
        {CHOICES.map(([n, label]) => (
          <FieldGrid key={n} className="xl:grid-cols-2">
            <TextField name={`ai_model${n}`} label={label} placeholder="provider/model" hint={n ? "Leave empty for none." : undefined} />
            <SecretField name={`ai_key${n}`} label={`${label}: API key`} />
          </FieldGrid>
        ))}
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" onClick={find} disabled={finding}>
            {finding ? <Loader2 className="animate-spin" /> : <Search />} Find local LLMs
          </Button>
          <Button variant="outline" size="sm" onClick={test} disabled={testing}>
            {testing ? <Loader2 className="animate-spin" /> : <FlaskConical />} Test the models
          </Button>
        </div>
        {local && <LocalModels models={local} />}
        <p className="text-[11.5px] text-muted-foreground">The test uses the saved settings: save first.</p>
      </Section>
      <Section title="Daily limits" description="When either is reached the agents stop until midnight. The trader, its stops and its targets go on.">
        <FieldGrid>
          <NumberField name="ai_day_usd" label="Most to spend a day ($)" hint="Checked before each run" />
          <NumberField name="ai_day_calls" label="Most calls a day" integer hint="Also holds a model whose price is not known" />
        </FieldGrid>
      </Section>
    </div>
  );
}
