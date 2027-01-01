"use client";

import { useEffect, useRef } from "react";
import { CandlestickSeries, ColorType, createChart, CrosshairMode, HistogramSeries, LineSeries, type AutoscaleInfo } from "lightweight-charts";

import { CHART_FONT, useChartTheme } from "@/lib/theme";
import type { DailyBar } from "@/lib/types";

/** The average of the last `n` closes at each bar that has that many. */
function average(bars: DailyBar[], n: number) {
  let sum = 0;
  return bars.flatMap((b, i) => {
    sum += b.close - (i >= n ? bars[i - n].close : 0);
    return i >= n - 1 ? [{ time: b.day, value: sum / n }] : [];
  });
}

/** Daily candles, split-adjusted, with volume beneath the 50- and 200-day averages, and any price levels asked for. */
export function Candles({ bars, levels }: { bars: DailyBar[]; levels?: { price: number; title: string; tone: "entry" | "profit" | "loss" }[] }) {
  const theme = useChartTheme();
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!box.current) return;
    const chart = createChart(box.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: theme.text, fontSize: 11, fontFamily: CHART_FONT, attributionLogo: false },
      grid: { vertLines: { visible: false }, horzLines: { color: theme.grid } },
      rightPriceScale: { borderColor: theme.border },
      timeScale: { borderColor: theme.border },
      crosshair: { mode: CrosshairMode.Normal },
    });
    const candles = chart.addSeries(CandlestickSeries, {
      upColor: theme.profit, downColor: theme.loss, wickUpColor: theme.profit, wickDownColor: theme.loss, borderVisible: false,
    });
    candles.priceScale().applyOptions({ scaleMargins: { top: 0.05, bottom: 0.25 } });
    candles.setData(bars.map((b) => ({ time: b.day, open: b.open, high: b.high, low: b.low, close: b.close })));
    // A level above or below every bar is still shown.
    if (levels) candles.applyOptions({ autoscaleInfoProvider: (original: () => AutoscaleInfo | null) => {
      const info = original();
      const prices = levels.map((l) => l.price);
      return info?.priceRange ? { ...info, priceRange: { minValue: Math.min(info.priceRange.minValue, ...prices), maxValue: Math.max(info.priceRange.maxValue, ...prices) } } : info;
    } });
    for (const l of levels ?? []) candles.createPriceLine({ price: l.price, title: l.title, color: theme[l.tone], lineWidth: 1, lineStyle: 2, axisLabelVisible: true });
    const volume = chart.addSeries(HistogramSeries, { priceFormat: { type: "volume" }, priceScaleId: "volume", color: theme.border, lastValueVisible: false, priceLineVisible: false });
    volume.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
    volume.setData(bars.map((b) => ({ time: b.day, value: b.volume })));
    for (const [n, color] of [[50, theme.entry], [200, theme.text]] as const) {
      const line = chart.addSeries(LineSeries, { color, lineWidth: 2, priceLineVisible: false, crosshairMarkerVisible: false, title: `${n}-day` });
      line.setData(average(bars, n));
    }
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [bars, levels, theme]);
  return <div ref={box} className="h-[420px] w-full" />;
}
