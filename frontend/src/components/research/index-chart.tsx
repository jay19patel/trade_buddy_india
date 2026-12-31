"use client";

import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { day, price } from "@/lib/format";
import { useChartTheme } from "@/lib/theme";

/** An index's closes over six months: the shape, with the value and date under the pointer. */
export function IndexChart({ data }: { data: { day: string; close: number }[] }) {
  const theme = useChartTheme();
  return (
    <div className="h-16">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data} margin={{ top: 4, right: 0, bottom: 0, left: 0 }}>
          <XAxis dataKey="day" hide />
          <YAxis domain={["dataMin", "dataMax"]} hide />
          <Tooltip
            cursor={{ stroke: theme.crosshair }}
            content={({ active, payload }) =>
              active && payload?.length ? (
                <div className="num rounded-lg border bg-popover px-2.5 py-1.5 text-[12px]">
                  <span className="font-semibold">{price(payload[0].payload.close)}</span> <span className="text-muted-foreground">{day(payload[0].payload.day)}</span>
                </div>
              ) : null
            }
          />
          <Area dataKey="close" type="linear" stroke={theme.entry} strokeWidth={2} fill={theme.entry} fillOpacity={0.1} isAnimationActive={false} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
