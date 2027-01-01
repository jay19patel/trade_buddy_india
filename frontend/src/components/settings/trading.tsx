"use client";

import Link from "next/link";

import { FieldGrid, NumberField, Section, SwitchField, TextField } from "@/components/settings/fields";

export function TradingTab() {
  return (
    <div className="space-y-6">
      <Section title="Capital and risk" description="These limits apply to new ideas and to every entry. After a change, run “Make the next day's ideas…” on the Data & system page.">
        <FieldGrid>
          <NumberField name="capital" label="Trading capital (₹)" hint="Separate from the money on the Portfolio page" />
          <NumberField name="trade_risk_pct" label="Max risk per trade (%)" />
          <NumberField name="day_loss_pct" label="Max loss per day (%)" hint="New trades stop at this loss" />
          <NumberField name="max_positions" label="Max open positions" integer />
          <NumberField name="max_per_sector" label="Max per sector" integer />
          <NumberField name="min_turnover_cr" label="Min daily turnover (₹ crore)" />
        </FieldGrid>
      </Section>
      <Section title="Exit">
        <FieldGrid>
          <TextField name="intraday_exit" label="Time to close intraday trades" placeholder="15:00" hint="FYERS itself starts closing F&O stocks at 15:05" />
          <SwitchField name="trail" label="Trailing stop" hint="At Target 1, move the stop to entry and hold for Target 2. When off, sell everything at Target 1." />
        </FieldGrid>
      </Section>
      <p className="text-[13px] text-muted-foreground">Change the mode (PAPER, SEMI-AUTO, LIVE AUTO) on <Link href="/monitor" className="text-primary hover:underline">Live Monitor</Link>.</p>
    </div>
  );
}
