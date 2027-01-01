"use client";

import Link from "next/link";

import { FieldGrid, NumberField, Section, SwitchField, TextField } from "@/components/settings/fields";

export function TradingTab() {
  return (
    <div className="space-y-6">
      <Section title="Capital aur risk" description="Naye ideas aur har entry par yehi limits lagti hain. Badalne ke baad Data & system page se “Make the next day's ideas…” chalao.">
        <FieldGrid>
          <NumberField name="capital" label="Trading capital (₹)" hint="Portfolio page ke paise se alag" />
          <NumberField name="trade_risk_pct" label="Ek trade ka max risk (%)" />
          <NumberField name="day_loss_pct" label="Ek din ka max loss (%)" hint="Is par naye trades band" />
          <NumberField name="max_positions" label="Max open positions" integer />
          <NumberField name="max_per_sector" label="Ek sector me max" integer />
          <NumberField name="min_turnover_cr" label="Min daily turnover (₹ crore)" />
        </FieldGrid>
      </Section>
      <Section title="Exit">
        <FieldGrid>
          <TextField name="intraday_exit" label="Intraday trades band karne ka time" placeholder="15:00" hint="FYERS khud 15:05 se F&O stocks band karta hai" />
          <SwitchField name="trail" label="Trailing stop" hint="Target 1 par stop ko entry par le jao, aur Target 2 tak ruko. Band ho to Target 1 par poora bech do." />
        </FieldGrid>
      </Section>
      <p className="text-[13px] text-muted-foreground">Mode (PAPER, SEMI-AUTO, LIVE AUTO) <Link href="/monitor" className="text-primary hover:underline">Live Monitor</Link> par badalta hai.</p>
    </div>
  );
}
